from __future__ import annotations

import asyncio
import datetime as dt
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from astraea.camara.client import CamaraClient
from astraea.camara.normalizers import (
    chamber_proposition_url,
    deputy_camara_id,
    deputy_legislature_id,
    deputy_name,
    deputy_party,
    deputy_payload,
    deputy_uf,
    infer_legislature_id,
    normalize_vote_value,
    parse_date,
    pick_voting_end,
    pick_voting_result,
    pick_voting_start,
)
from astraea.db.models import (
    ETLRun,
    ETLRunStatus,
    Legislator,
    LegislatorOrgao,
    LegislatorTerm,
    Proposition,
    Vote,
    VoteValue,
    VotingSession,
)

ModelT = TypeVar("ModelT")


@dataclass
class ETLResult:
    propositions_count: int = 0
    voting_sessions_count: int = 0
    votes_count: int = 0
    errors: list[dict[str, Any]] = field(default_factory=list)


class CamaraETL:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        client: CamaraClient,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.client = client
        self._deputies_by_legislature: dict[int, list[dict[str, Any]]] = {}
        self._deputies_lock = asyncio.Lock()

    async def run(
        self,
        start_date: dt.date,
        end_date: dt.date,
        max_propositions: int | None = None,
    ) -> ETLResult:
        async with self.sessionmaker() as session:
            run = ETLRun(status=ETLRunStatus.RUNNING, start_date=start_date, end_date=end_date)
            session.add(run)
            await session.commit()
            await session.refresh(run)

        result = ETLResult()
        try:
            await self._sync_current_deputies()
            sem = asyncio.Semaphore(10)

            seen_propositions: set[int] = set()

            async def process_with_semaphore(voting_summary: dict[str, Any]) -> None:
                async with sem:
                    try:
                        voting_id = str(voting_summary["id"])
                        voting_payload = await self.client.get_voting_session(voting_id)
                        afetadas = voting_payload.get("proposicoesAfetadas", [])
                        for prop in afetadas:
                            prop_id = prop.get("id")
                            if prop_id and prop_id not in seen_propositions:
                                seen_propositions.add(prop_id)
                                await self._process_proposition(
                                    prop,
                                    start_date,
                                    end_date,
                                    result,
                                )
                    except Exception as exc:  # noqa: BLE001
                        result.errors.append(
                            {
                                "entity": "discovery",
                                "id": voting_summary.get("id"),
                                "error": str(exc),
                            }
                        )

            # The Camara API limits /votacoes date ranges to 90 days.
            ranges = []
            current_start = start_date
            while current_start <= end_date:
                current_end = min(current_start + dt.timedelta(days=89), end_date)
                ranges.append((current_start, current_end))
                current_start = current_end + dt.timedelta(days=1)

            # Process newest ranges first
            for chunk_start, chunk_end in reversed(ranges):
                params = {
                    "dataInicio": chunk_start.isoformat(),
                    "dataFim": chunk_end.isoformat(),
                    "ordem": "DESC",
                    "ordenarPor": "dataHoraRegistro"
                }
                tasks = []
                async for voting_summary in self.client.iter_votacoes(params):
                    if max_propositions is not None and result.propositions_count >= max_propositions:
                        break
                    
                    tasks.append(asyncio.create_task(process_with_semaphore(voting_summary)))
                    
                    if len(tasks) >= 50:
                        await asyncio.gather(*tasks)
                        tasks = []
                        if max_propositions is not None and result.propositions_count >= max_propositions:
                            break

                if tasks:
                    await asyncio.gather(*tasks)

                if max_propositions is not None and result.propositions_count >= max_propositions:
                    break

            async with self.sessionmaker() as session:
                db_run = await session.get(ETLRun, run.id)
                if db_run is not None:
                    db_run.status = ETLRunStatus.SUCCESS
                    db_run.finished_at = dt.datetime.now(dt.UTC)
                    db_run.propositions_count = result.propositions_count
                    db_run.voting_sessions_count = result.voting_sessions_count
                    db_run.votes_count = result.votes_count
                    db_run.errors = result.errors or None
                await session.commit()
            return result
        except Exception as exc:
            async with self.sessionmaker() as session:
                db_run = await session.get(ETLRun, run.id)
                if db_run is not None:
                    db_run.status = ETLRunStatus.FAILED
                    db_run.finished_at = dt.datetime.now(dt.UTC)
                    db_run.errors = [*result.errors, {"entity": "run", "error": str(exc)}]
                    db_run.message = str(exc)
                await session.commit()
            raise

    async def _process_proposition(
        self,
        proposition_summary: dict[str, Any],
        start_date: dt.date,
        end_date: dt.date,
        result: ETLResult,
    ) -> None:
        proposition_id = int(proposition_summary["id"])
        votings = [item async for item in self.client.iter_proposition_votings(proposition_id)]
        if not votings:
            return

        try:
            proposition_payload = await self.client.get_proposition(proposition_id)
        except Exception:  # noqa: BLE001
            proposition_payload = proposition_summary
        else:
            autores_task = self._best_effort_collection(f"/proposicoes/{proposition_id}/autores")
            tramitacoes_task = self._best_effort_collection(f"/proposicoes/{proposition_id}/tramitacoes")
            autores, tramitacoes = await asyncio.gather(autores_task, tramitacoes_task)
            
            proposition_payload = {
                **proposition_payload,
                "autores": autores,
                "tramitacoes": tramitacoes,
            }

        async with self.sessionmaker() as session:
            proposition = await self._upsert_proposition(session, proposition_payload)
            await session.commit()

        result.propositions_count += 1

        voting_tasks = []
        for voting_summary in votings:
            voting_start = pick_voting_start(voting_summary)
            if voting_start is not None and not (start_date <= voting_start.date() <= end_date):
                continue
            voting_tasks.append(asyncio.create_task(self._process_voting(proposition.id, voting_summary, result)))
            
        if voting_tasks:
            await asyncio.gather(*voting_tasks)

    async def _process_voting(
        self,
        proposition_db_id: int,
        voting_summary: dict[str, Any],
        result: ETLResult,
    ) -> None:
        voting_id = str(voting_summary["id"])
        try:
            voting_payload = await self.client.get_voting_session(voting_id)
        except Exception:  # noqa: BLE001
            voting_payload = voting_summary

        start_at = pick_voting_start(voting_payload) or pick_voting_start(voting_summary)
        start_at = comparable_datetime(start_at)
        legislature_id = (
            voting_payload.get("idLegislatura")
            or voting_summary.get("idLegislatura")
            or infer_legislature_id(start_at)
        )
        if legislature_id is not None:
            legislature_id = int(legislature_id)

        raw_votes = [item async for item in self.client.iter_voting_votes(voting_id)]
        if not raw_votes:
            return

        active_deputies = await self._active_deputies(legislature_id)
        active_by_id = {
            deputy_camara_id(item): item
            for item in active_deputies
            if deputy_camara_id(item) is not None
        }

        async with self.sessionmaker() as session:
            voting_session = await self._upsert_voting_session(
                session,
                proposition_db_id,
                voting_id,
                {**voting_summary, **voting_payload},
            )

            actual_ids: set[int] = set()
            actual_non_absent = 0
            for raw_vote in raw_votes:
                vote_value = normalize_vote_value(
                    raw_vote.get("tipoVoto") or raw_vote.get("voto") or raw_vote.get("siglaVoto")
                )
                legislator = await self._upsert_legislator(session, raw_vote)
                actual_ids.add(legislator.camara_id)
                if vote_value != VoteValue.AUSENCIA:
                    actual_non_absent += 1
                await self._upsert_vote(
                    session=session,
                    voting_session=voting_session,
                    legislator=legislator,
                    value=vote_value,
                    source_payload=raw_vote,
                    legislature_id=legislature_id or deputy_legislature_id(raw_vote),
                )

            for camara_id, deputy in active_by_id.items():
                if camara_id in actual_ids:
                    continue
                legislator = await self._upsert_legislator(session, deputy)
                await self._upsert_vote(
                    session=session,
                    voting_session=voting_session,
                    legislator=legislator,
                    value=VoteValue.AUSENCIA,
                    source_payload={"computed": True, "source": "active_roster"},
                    legislature_id=legislature_id or deputy_legislature_id(deputy),
                )

            denominator = len(active_by_id) if active_by_id else len(actual_ids)
            voting_session.participation_rate = (
                actual_non_absent / denominator if denominator else 0.0
            )
            await session.flush()

            proposition = await session.get(Proposition, proposition_db_id)
            if proposition is not None and start_at is not None:
                last_vote_at = comparable_datetime(proposition.last_vote_at)
                if last_vote_at is None or start_at > last_vote_at:
                    proposition.last_vote_at = start_at

            await session.commit()

        result.voting_sessions_count += 1
        result.votes_count += len(active_by_id) if active_by_id else len(actual_ids)

    async def _sync_current_deputies(self) -> None:
        current_date = dt.datetime.now(dt.UTC)
        legislature_id = infer_legislature_id(current_date)
        if not legislature_id:
            return

        deputies = await self._active_deputies(legislature_id)

        # Phase 1: fetch all detail payloads concurrently (network I/O only).
        sem = asyncio.Semaphore(5)
        enriched: list[tuple[dict[str, Any], dict[str, Any]]] = []

        async def fetch_detail(deputy: dict[str, Any]) -> None:
            async with sem:
                camara_id = deputy_camara_id(deputy)
                if camara_id is None:
                    return
                try:
                    detail = await self.client.get_deputy(camara_id)
                except Exception:  # noqa: BLE001
                    detail = deputy
                enriched.append((deputy, detail))

        await asyncio.gather(
            *[asyncio.create_task(fetch_detail(d)) for d in deputies]
        )

        # Phase 2: apply all DB writes in a single session (SQLite-safe).
        async with self.sessionmaker() as session:
            for deputy, detail in enriched:
                merged = {**deputy, **detail}
                legislator = await self._upsert_legislator(session, merged)
                await self._enrich_legislator_detail(
                    session, legislator, detail
                )
            await session.commit()

        # Phase 3: sync committee memberships (each opens its own session,
        # but these are serialized to avoid SQLite contention).
        for deputy, _detail in enriched:
            camara_id = deputy_camara_id(deputy)
            if camara_id is not None:
                try:
                    await self._sync_legislator_orgaos(camara_id)
                except Exception:  # noqa: BLE001
                    pass

    async def _active_deputies(self, legislature_id: int | None) -> list[dict[str, Any]]:
        if legislature_id is None:
            return []
        async with self._deputies_lock:
            if legislature_id not in self._deputies_by_legislature:
                self._deputies_by_legislature[legislature_id] = [
                    item
                    async for item in self.client.iter_deputies(
                        {
                            "idLegislatura": legislature_id,
                            "itens": 100,
                            "ordem": "ASC",
                            "ordenarPor": "nome",
                        }
                    )
                ]
        return self._deputies_by_legislature[legislature_id]

    async def _upsert_proposition(
        self,
        session: AsyncSession,
        payload: dict[str, Any],
    ) -> Proposition:
        camara_id = int(payload["id"])
        row = (
            await session.execute(select(Proposition).where(Proposition.camara_id == camara_id))
        ).scalar_one_or_none()
        values = {
            "uri": payload.get("uri"),
            "type_acronym": payload.get("siglaTipo") or payload.get("tipo") or "",
            "type_code": payload.get("codTipo"),
            "number": int(payload.get("numero") or 0),
            "year": int(payload.get("ano") or 0),
            "ementa": payload.get("ementa") or "",
            "chamber_url": chamber_proposition_url(camara_id),
            "raw_payload": payload,
        }
        if row is None:
            row = Proposition(camara_id=camara_id, **values)
            session.add(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
        await session.flush()
        return row

    async def _best_effort_collection(self, path: str) -> list[dict[str, Any]]:
        try:
            response = await self.client.get_json(path)
        except Exception:  # noqa: BLE001
            return []

        data = response.get("dados", [])
        if not isinstance(data, list):
            return []
        return [item for item in data if isinstance(item, dict)]

    async def _upsert_voting_session(
        self,
        session: AsyncSession,
        proposition_db_id: int,
        voting_id: str,
        payload: dict[str, Any],
    ) -> VotingSession:
        row = (
            await session.execute(select(VotingSession).where(VotingSession.camara_id == voting_id))
        ).scalar_one_or_none()
        values = {
            "uri": payload.get("uri"),
            "proposition_id": proposition_db_id,
            "start_at": pick_voting_start(payload),
            "end_at": pick_voting_end(payload),
            "description": payload.get("descricao"),
            "result": pick_voting_result(payload),
            "raw_payload": payload,
        }
        if row is None:
            row = VotingSession(camara_id=voting_id, participation_rate=0.0, **values)
            session.add(row)
        else:
            for key, value in values.items():
                setattr(row, key, value)
        await session.flush()
        return row

    async def _upsert_legislator(
        self,
        session: AsyncSession,
        payload: dict[str, Any],
    ) -> Legislator:
        camara_id = deputy_camara_id(payload)
        if camara_id is None:
            raise ValueError(f"Could not identify deputy in payload: {payload}")

        deputy = deputy_payload(payload)
        row = (
            await session.execute(select(Legislator).where(Legislator.camara_id == camara_id))
        ).scalar_one_or_none()
        party = deputy_party(payload)
        uf = deputy_uf(payload)
        legislature_id = deputy_legislature_id(payload)
        values = {
            "uri": deputy.get("uri") or payload.get("uri"),
            "name": deputy_name(payload) or f"Deputado {camara_id}",
            "current_party": party,
            "current_uf": uf,
            "current_legislature_id": legislature_id,
            "photo_url": deputy.get("urlFoto"),
            "email": deputy.get("email"),
        }
        if row is None:
            row = Legislator(camara_id=camara_id, **values)
            session.add(row)
        else:
            for key, value in values.items():
                if value is not None or key == "name":
                    setattr(row, key, value)
        await session.flush()

        if legislature_id is not None:
            await self._upsert_legislator_term(session, row, legislature_id, party, uf)
        return row

    async def _enrich_legislator_detail(
        self,
        session: AsyncSession,
        legislator: Legislator,
        detail: dict[str, Any],
    ) -> None:
        """Persist bio fields from a /deputados/{id} full-profile response."""
        ultimo_status = detail.get("ultimoStatus") or {}
        gabinete = ultimo_status.get("gabinete") or {}
        bio: dict[str, Any] = {
            "civil_name": detail.get("nomeCivil"),
            "gender": detail.get("sexo"),
            "birth_date": parse_date(detail.get("dataNascimento")),
            "birth_uf": detail.get("ufNascimento"),
            "birth_city": detail.get("municipioNascimento"),
            "education": detail.get("escolaridade"),
            "website": ultimo_status.get("website") or detail.get("website"),
            "office_info": {
                "nome": gabinete.get("nome"),
                "predio": gabinete.get("predio"),
                "sala": gabinete.get("sala"),
                "andar": gabinete.get("andar"),
                "telefone": gabinete.get("telefone"),
                "email": gabinete.get("email"),
            } if gabinete else None,
        }
        for key, value in bio.items():
            if value is not None:
                setattr(legislator, key, value)
        await session.flush()

    async def _sync_legislator_orgaos(self, camara_id: int) -> None:
        """Fetch and upsert committee memberships for one deputy."""
        orgaos: list[dict[str, Any]] = [
            item async for item in self.client.iter_deputy_orgaos(camara_id)
        ]
        if not orgaos:
            return
        async with self.sessionmaker() as session:
            row = (
                await session.execute(select(Legislator).where(Legislator.camara_id == camara_id))
            ).scalar_one_or_none()
            if row is None:
                return
            for orgao_raw in orgaos:
                orgao_id_raw = orgao_raw.get("idOrgao")
                if orgao_id_raw is None:
                    continue
                orgao_id = int(orgao_id_raw)
                cargo = orgao_raw.get("titulo") or orgao_raw.get("cargo") or ""
                existing = (
                    await session.execute(
                        select(LegislatorOrgao).where(
                            LegislatorOrgao.legislator_id == row.id,
                            LegislatorOrgao.camara_orgao_id == orgao_id,
                            LegislatorOrgao.cargo == cargo,
                        )
                    )
                ).scalar_one_or_none()
                values = {
                    "orgao_sigla": orgao_raw.get("siglaOrgao"),
                    "orgao_nome": orgao_raw.get("nomeOrgao") or orgao_raw.get("nomePublicacao"),
                    "start_date": parse_date(orgao_raw.get("dataInicio")),
                    "end_date": parse_date(orgao_raw.get("dataFim")),
                }
                if existing is None:
                    session.add(LegislatorOrgao(
                        legislator_id=row.id,
                        camara_orgao_id=orgao_id,
                        cargo=cargo,
                        **values,
                    ))
                else:
                    for k, v in values.items():
                        setattr(existing, k, v)
            await session.commit()

    async def _upsert_legislator_term(
        self,
        session: AsyncSession,
        legislator: Legislator,
        legislature_id: int,
        party: str | None,
        uf: str | None,
    ) -> LegislatorTerm:
        row = (
            await session.execute(
                select(LegislatorTerm).where(
                    LegislatorTerm.legislator_id == legislator.id,
                    LegislatorTerm.legislature_id == legislature_id,
                    LegislatorTerm.party == party,
                    LegislatorTerm.uf == uf,
                )
            )
        ).scalar_one_or_none()
        if row is None:
            row = LegislatorTerm(
                legislator_id=legislator.id,
                legislature_id=legislature_id,
                party=party,
                uf=uf,
            )
            session.add(row)
            await session.flush()
        return row

    async def _upsert_vote(
        self,
        session: AsyncSession,
        voting_session: VotingSession,
        legislator: Legislator,
        value: VoteValue,
        source_payload: dict[str, Any],
        legislature_id: int | None,
    ) -> Vote:
        row = (
            await session.execute(
                select(Vote).where(
                    Vote.voting_session_id == voting_session.id,
                    Vote.legislator_id == legislator.id,
                )
            )
        ).scalar_one_or_none()
        values = {
            "value": value,
            "party": deputy_party(source_payload) or legislator.current_party,
            "uf": deputy_uf(source_payload) or legislator.current_uf,
            "legislature_id": legislature_id or legislator.current_legislature_id,
            "legislator_name": deputy_name(source_payload) or legislator.name,
            "raw_payload": source_payload,
        }
        if row is None:
            row = Vote(
                voting_session_id=voting_session.id,
                legislator_id=legislator.id,
                **values,
            )
            session.add(row)
        else:
            for key, value_ in values.items():
                setattr(row, key, value_)
        await session.flush()
        return row


def default_start_date() -> dt.date:
    return dt.date(2019, 1, 1)


def default_end_date() -> dt.date:
    return dt.datetime.now(dt.UTC).date()


def parse_date_arg(value: str | None, default: dt.date) -> dt.date:
    if value is None:
        return default
    return dt.date.fromisoformat(value)


def unique_years(dates: Iterable[dt.date]) -> list[int]:
    return sorted({date.year for date in dates})


def comparable_datetime(moment: dt.datetime | None) -> dt.datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=dt.UTC)
    return moment.astimezone(dt.UTC)
