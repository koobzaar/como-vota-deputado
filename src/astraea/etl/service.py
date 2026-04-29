from __future__ import annotations

import asyncio
import datetime as dt
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any, TypeVar

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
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
from astraea.text import normalize_key

ModelT = TypeVar("ModelT")

# asyncpg hard-caps query arguments at 32,767.  We use a conservative budget
# to leave headroom for SQLAlchemy/dialect-generated parameters.
POSTGRES_BIND_PARAMETER_LIMIT = 32767
POSTGRES_BULK_UPSERT_PARAMETER_BUDGET = 30000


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
        progress: Callable[[str], None] | None = None,
        batch_size: int = 5000,
    ) -> None:
        self.sessionmaker = sessionmaker
        self.client = client
        self.progress = progress
        self.batch_size = batch_size
        self._deputies_by_legislature: dict[int, list[dict[str, Any]]] = {}
        self._deputies_lock = asyncio.Lock()

    def _progress(self, message: str) -> None:
        if self.progress is not None:
            self.progress(message)

    def _voting_legislature_id(
        self,
        *,
        voting_payload: dict[str, Any],
        raw_votes: list[dict[str, Any]],
        result: ETLResult,
        voting_id: str,
        voting_summary: dict[str, Any] | None = None,
    ) -> int | None:
        start_at = comparable_datetime(
            pick_voting_start(voting_payload)
            or (pick_voting_start(voting_summary) if voting_summary else None)
        )
        raw_id = voting_payload.get("idLegislatura")
        if raw_id is None and voting_summary is not None:
            raw_id = voting_summary.get("idLegislatura")
        if raw_id is None:
            for raw_vote in raw_votes:
                raw_id = deputy_legislature_id(raw_vote)
                if raw_id is not None:
                    break
        if raw_id is None:
            raw_id = infer_legislature_id(start_at)
        if raw_id is not None:
            return int(raw_id)

        result.errors.append(
            {
                "entity": "voting_legislature",
                "id": voting_id,
                "error": (
                    "Could not infer legislature for voting session; "
                    "computed absences skipped"
                ),
            }
        )
        return None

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
            self._progress(f"ETL started for {start_date.isoformat()}..{end_date.isoformat()}")
            await self._sync_deputies_for_range(start_date, end_date, result)
            await self._sync_proposition_catalog(
                start_date=start_date,
                end_date=end_date,
                max_propositions=max_propositions,
                result=result,
            )
            await self._sync_voting_enrichment(
                start_date=start_date,
                end_date=end_date,
                max_propositions=max_propositions,
                result=result,
            )
            self._progress(
                "ETL finished: "
                f"propositions={result.propositions_count}, "
                f"voting_sessions={result.voting_sessions_count}, "
                f"votes={result.votes_count}, errors={len(result.errors)}"
            )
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

    async def _sync_proposition_catalog(
        self,
        start_date: dt.date,
        end_date: dt.date,
        max_propositions: int | None,
        result: ETLResult,
    ) -> None:
        processed = 0

        for year in range(start_date.year, end_date.year + 1):
            started_at = time.perf_counter()
            chunk_start = max(start_date, dt.date(year, 1, 1))
            chunk_end = min(end_date, dt.date(year, 12, 31))
            batch: list[dict[str, Any]] = []
            year_processed = 0
            year_seen = 0
            last_reported = 0
            self._progress(f"Catalog {year}: reading proposicoes-{year}.json")
            async for proposition_summary in self.client.iter_proposition_file(year):
                if not _proposition_in_date_range(proposition_summary, chunk_start, chunk_end):
                    continue
                year_seen += 1
                if max_propositions is not None and processed >= max_propositions:
                    break
                try:
                    batch.append(_proposition_payload_from_file(proposition_summary))
                except Exception as exc:  # noqa: BLE001
                    result.errors.append(
                        {
                            "entity": "proposition_catalog",
                            "id": proposition_summary.get("id"),
                            "error": str(exc),
                        }
                    )
                    continue

                if len(batch) >= self.batch_size:
                    await self._upsert_proposition_batch(batch)
                    result.propositions_count += len(batch)
                    processed += len(batch)
                    year_processed += len(batch)
                    batch = []
                    if year_processed - last_reported >= self.batch_size:
                        last_reported = year_processed
                        elapsed = max(time.perf_counter() - started_at, 0.001)
                        self._progress(
                            f"Catalog {year}: upserted {year_processed}/{year_seen} "
                            f"matching propositions ({year_processed / elapsed:.0f}/s)"
                        )
                    if max_propositions is not None and processed >= max_propositions:
                        break
            if batch:
                await self._upsert_proposition_batch(batch)
                result.propositions_count += len(batch)
                processed += len(batch)
                year_processed += len(batch)
            elapsed = max(time.perf_counter() - started_at, 0.001)
            self._progress(
                f"Catalog {year}: complete, upserted {year_processed}/{year_seen} "
                f"matching propositions in {elapsed:.1f}s ({year_processed / elapsed:.0f}/s)"
            )
            if max_propositions is not None and processed >= max_propositions:
                break

    async def _sync_voting_enrichment(
        self,
        start_date: dt.date,
        end_date: dt.date,
        max_propositions: int | None,
        result: ETLResult,
    ) -> None:
        processed_pairs = 0

        for year in range(start_date.year, end_date.year + 1):
            chunk_start = max(start_date, dt.date(year, 1, 1))
            chunk_end = min(end_date, dt.date(year, 12, 31))
            self._progress(f"Voting {year}: reading votacoes-{year}.json")
            voting_rows = {}
            voting_file_rows = 0
            async for item in self.client.iter_voting_file(year):
                voting_file_rows += 1
                voting_id = _voting_id(item)
                if (
                    voting_id is not None
                    and _voting_in_date_range(item, chunk_start, chunk_end)
                ):
                    voting_rows[voting_id] = item
            self._progress(
                f"Voting {year}: loaded {len(voting_rows)}/{voting_file_rows} "
                "votings in range"
            )

            votes_result, mappings_result = await asyncio.gather(
                self._load_votes_by_voting_id(year, voting_rows),
                self._load_voting_mappings(year),
                return_exceptions=True,
            )

            if isinstance(votes_result, Exception):
                result.errors.append(
                    {
                        "entity": "voting_votes",
                        "id": year,
                        "error": str(votes_result),
                    }
                )
                continue
            votes_by_voting_id = votes_result

            if isinstance(mappings_result, Exception):
                result.errors.append(
                    {
                        "entity": "voting_enrichment",
                        "id": year,
                        "error": str(mappings_result),
                    }
                )
                continue
            mappings = mappings_result

            if await self._uses_postgresql():
                year_pairs = await self._process_voting_year_bulk(
                    year=year,
                    voting_rows=voting_rows,
                    votes_by_voting_id=votes_by_voting_id,
                    mappings=mappings,
                    max_pairs=(
                        None
                        if max_propositions is None
                        else max(max_propositions - processed_pairs, 0)
                    ),
                    result=result,
                )
                processed_pairs += year_pairs
                if max_propositions is not None and processed_pairs >= max_propositions:
                    break
                continue

            selected = _select_voting_mappings(
                voting_rows=voting_rows,
                votes_by_voting_id=votes_by_voting_id,
                mappings=mappings,
                max_pairs=(
                    None
                    if max_propositions is None
                    else max(max_propositions - processed_pairs, 0)
                ),
            )
            year_pairs = 0
            for voting_id, _proposition_id, voting_payload, mapping in selected:
                try:
                    proposition_db_id = await self._ensure_proposition(mapping, result)
                    if proposition_db_id is None:
                        continue
                    await self._process_voting_payload(
                        proposition_db_id=proposition_db_id,
                        voting_id=voting_id,
                        voting_summary=voting_payload,
                        voting_payload=voting_payload,
                        raw_votes=votes_by_voting_id.get(voting_id, []),
                        result=result,
                    )
                    processed_pairs += 1
                    year_pairs += 1
                    if year_pairs % 1000 == 0:
                        self._progress(
                            f"Voting mappings {year}: processed {year_pairs}/"
                            f"{len(mappings)} proposition-voting links"
                        )
                except Exception as exc:  # noqa: BLE001
                    result.errors.append(
                        {
                            "entity": "voting_enrichment",
                            "id": mapping.get("idVotacao") or mapping.get("id"),
                            "error": str(exc),
                        }
                    )
            self._progress(
                f"Voting mappings {year}: complete, processed {year_pairs}/"
                f"{len(mappings)} proposition-voting links"
            )
            if max_propositions is not None and processed_pairs >= max_propositions:
                break

    async def _load_votes_by_voting_id(
        self,
        year: int,
        voting_rows: dict[str, dict[str, Any]],
    ) -> dict[str, list[dict[str, Any]]]:
        self._progress(f"Votes {year}: reading votacoesVotos-{year}.json")
        votes_by_voting_id: dict[str, list[dict[str, Any]]] = {}
        vote_file_rows = 0
        vote_rows_in_range = 0
        async for raw_vote in self.client.iter_voting_votes_file(year):
            vote_file_rows += 1
            voting_id = _voting_id(raw_vote)
            if voting_id is None or voting_id not in voting_rows:
                continue
            vote_rows_in_range += 1
            votes_by_voting_id.setdefault(voting_id, []).append(raw_vote)
            if vote_file_rows % 100_000 == 0:
                self._progress(
                    f"Votes {year}: scanned {vote_file_rows} rows, "
                    f"kept {vote_rows_in_range}"
                )
        self._progress(
            f"Votes {year}: loaded {vote_rows_in_range}/{vote_file_rows} rows "
            "for votings in range"
        )
        return votes_by_voting_id

    async def _load_voting_mappings(self, year: int) -> list[dict[str, Any]]:
        self._progress(f"Voting mappings {year}: reading votacoesProposicoes-{year}.json")
        return [item async for item in self.client.iter_voting_propositions_file(year)]

    async def _process_voting_year_bulk(
        self,
        *,
        year: int,
        voting_rows: dict[str, dict[str, Any]],
        votes_by_voting_id: dict[str, list[dict[str, Any]]],
        mappings: list[dict[str, Any]],
        max_pairs: int | None,
        result: ETLResult,
    ) -> int:
        if max_pairs is not None and max_pairs <= 0:
            return 0

        started_at = time.perf_counter()
        selected = _select_voting_mappings(
            voting_rows=voting_rows,
            votes_by_voting_id=votes_by_voting_id,
            mappings=mappings,
            max_pairs=max_pairs,
        )
        missing_propositions = {
            proposition_id: mapping
            for _voting_id, proposition_id, _voting_payload, mapping in selected
        }

        if not selected:
            self._progress(f"Voting mappings {year}: complete, processed 0/{len(mappings)} votings")
            return 0

        proposition_ids = {proposition_id for _, proposition_id, _, _ in selected}
        async with self.sessionmaker() as session:
            proposition_map = await self._usable_proposition_id_map(session, proposition_ids)

            enrichment_payloads = []
            for camara_id in sorted(proposition_ids - set(proposition_map)):
                payload = await self._proposition_enrichment_payload(
                    camara_id,
                    missing_propositions[camara_id],
                    result,
                )
                if payload is not None:
                    enrichment_payloads.append(payload)

            await self._upsert_proposition_rows(session, enrichment_payloads)
            if enrichment_payloads:
                proposition_map = await self._usable_proposition_id_map(session, proposition_ids)

            session_infos: list[dict[str, Any]] = []
            legislator_payloads: dict[int, dict[str, Any]] = {}
            term_specs: set[tuple[int, int, str | None, str | None]] = set()

            for voting_id, proposition_id, voting_payload, _mapping in selected:
                proposition_db_id = proposition_map.get(proposition_id)
                if proposition_db_id is None:
                    continue
                session_info = await self._build_voting_session_info(
                    proposition_db_id=proposition_db_id,
                    voting_id=voting_id,
                    voting_payload=voting_payload,
                    raw_votes=votes_by_voting_id.get(voting_id, []),
                    result=result,
                )
                if session_info is None:
                    continue
                session_infos.append(session_info)
                for payload in session_info["legislator_payloads"]:
                    camara_id = deputy_camara_id(payload)
                    if camara_id is None:
                        continue
                    legislator_payloads[camara_id] = payload
                    legislature_id = (
                        deputy_legislature_id(payload) or session_info["legislature_id"]
                    )
                    if legislature_id is not None:
                        term_specs.add(
                            (
                                camara_id,
                                int(legislature_id),
                                deputy_party(payload),
                                deputy_uf(payload),
                            )
                        )

            await self._upsert_legislator_rows(
                session,
                [_legislator_row_from_payload(payload) for payload in legislator_payloads.values()],
            )
            legislator_map = await self._legislator_id_map(session, legislator_payloads.keys())

            await self._upsert_legislator_term_rows(
                session,
                [
                    {
                        "legislator_id": legislator_map[camara_id],
                        "legislature_id": legislature_id,
                        "party": party,
                        "uf": uf,
                    }
                    for camara_id, legislature_id, party, uf in term_specs
                    if camara_id in legislator_map
                ],
            )

            await self._upsert_voting_session_rows(
                session,
                [_voting_session_row_from_info(info) for info in session_infos],
            )
            voting_session_map = await self._voting_session_id_map(
                session,
                [info["voting_id"] for info in session_infos],
            )

            vote_rows: list[dict[str, Any]] = []
            prop_last_vote_at: dict[int, dt.datetime] = {}
            for info in session_infos:
                voting_session_id = voting_session_map.get(info["voting_id"])
                if voting_session_id is None:
                    continue
                if info["start_at"] is not None:
                    current = prop_last_vote_at.get(info["proposition_id"])
                    if current is None or info["start_at"] > current:
                        prop_last_vote_at[info["proposition_id"]] = info["start_at"]
                for vote_spec in info["vote_specs"]:
                    legislator_id = legislator_map.get(vote_spec["legislator_camara_id"])
                    if legislator_id is None:
                        continue
                    vote_rows.append(
                        {
                            "voting_session_id": voting_session_id,
                            "legislator_id": legislator_id,
                            "value": vote_spec["value"].value,
                            "party": vote_spec["party"],
                            "uf": vote_spec["uf"],
                            "legislature_id": vote_spec["legislature_id"],
                            "legislator_name": vote_spec["legislator_name"],
                            "raw_payload": vote_spec["raw_payload"],
                        }
                    )

            await self._upsert_vote_rows(session, vote_rows)
            for proposition_id, last_vote_at in prop_last_vote_at.items():
                await session.execute(
                    update(Proposition)
                    .where(
                        Proposition.id == proposition_id,
                        (Proposition.last_vote_at.is_(None))
                        | (Proposition.last_vote_at < last_vote_at),
                    )
                    .values(last_vote_at=last_vote_at)
                )
            await session.commit()

        result.voting_sessions_count += len(session_infos)
        result.votes_count += len(vote_rows)
        elapsed = max(time.perf_counter() - started_at, 0.001)
        self._progress(
            f"Voting mappings {year}: complete, processed {len(session_infos)}/"
            f"{len(mappings)} votings, upserted {len(vote_rows)} votes "
            f"in {elapsed:.1f}s ({len(vote_rows) / elapsed:.0f} votes/s)"
        )
        return len(session_infos)

    async def _build_voting_session_info(
        self,
        *,
        proposition_db_id: int,
        voting_id: str,
        voting_payload: dict[str, Any],
        raw_votes: list[dict[str, Any]],
        result: ETLResult,
    ) -> dict[str, Any] | None:
        start_at = comparable_datetime(pick_voting_start(voting_payload))
        legislature_id = self._voting_legislature_id(
            voting_payload=voting_payload,
            raw_votes=raw_votes,
            result=result,
            voting_id=voting_id,
        )

        active_deputies = await self._active_deputies(legislature_id)
        active_by_id = {
            deputy_camara_id(item): item
            for item in active_deputies
            if deputy_camara_id(item) is not None
        }

        actual_ids: set[int] = set()
        actual_non_absent = 0
        vote_specs: list[dict[str, Any]] = []
        legislator_payloads: list[dict[str, Any]] = []
        for raw_vote in raw_votes:
            try:
                vote_value = normalize_vote_value(
                    raw_vote.get("tipoVoto") or raw_vote.get("voto") or raw_vote.get("siglaVoto")
                )
                legislator_camara_id = deputy_camara_id(raw_vote)
            except Exception as exc:  # noqa: BLE001
                result.errors.append(
                    {
                        "entity": "vote",
                        "id": voting_id,
                        "error": str(exc),
                    }
                )
                continue
            if legislator_camara_id is None:
                continue
            actual_ids.add(legislator_camara_id)
            if vote_value != VoteValue.AUSENCIA:
                actual_non_absent += 1
            legislator_payloads.append(raw_vote)
            vote_specs.append(
                _vote_spec_from_payload(
                    payload=raw_vote,
                    legislator_camara_id=legislator_camara_id,
                    value=vote_value,
                    legislature_id=legislature_id or deputy_legislature_id(raw_vote),
                )
            )

        for camara_id, deputy in active_by_id.items():
            if camara_id in actual_ids:
                continue
            legislator_payloads.append(deputy)
            vote_specs.append(
                _vote_spec_from_payload(
                    payload={"computed": True, "source": "active_roster"},
                    legislator_camara_id=camara_id,
                    value=VoteValue.AUSENCIA,
                    legislature_id=legislature_id or deputy_legislature_id(deputy),
                    fallback_legislator=deputy,
                )
            )

        if not vote_specs:
            return None

        denominator = len(active_by_id) if active_by_id else len(actual_ids)
        return {
            "voting_id": voting_id,
            "proposition_id": proposition_db_id,
            "uri": voting_payload.get("uri"),
            "start_at": start_at,
            "end_at": pick_voting_end(voting_payload),
            "description": voting_payload.get("descricao"),
            "result": pick_voting_result(voting_payload),
            "raw_payload": voting_payload,
            "participation_rate": actual_non_absent / denominator if denominator else 0.0,
            "legislature_id": legislature_id,
            "legislator_payloads": legislator_payloads,
            "vote_specs": vote_specs,
        }

    async def _upsert_proposition_with_detail(
        self,
        proposition_summary: dict[str, Any],
    ) -> Proposition:
        proposition_payload = _proposition_payload_from_file(proposition_summary)
        async with self.sessionmaker() as session:
            proposition = await self._upsert_proposition(session, proposition_payload)
            await session.commit()
            return proposition

    async def _ensure_proposition(
        self,
        proposition_summary: dict[str, Any],
        result: ETLResult,
    ) -> int | None:
        proposition_id = _proposition_id(proposition_summary)
        if proposition_id is None:
            raise ValueError(f"Could not identify proposition in payload: {proposition_summary}")
        async with self.sessionmaker() as session:
            row = (
                await session.execute(
                    select(
                        Proposition.id,
                        Proposition.type_acronym,
                        Proposition.number,
                        Proposition.year,
                        Proposition.ementa,
                    ).where(Proposition.camara_id == proposition_id)
                )
            ).one_or_none()
            if row is not None:
                row_id, type_acronym, number, year, ementa = row
                if _proposition_metadata_is_complete(type_acronym, number, year, ementa):
                    return int(row_id)

        payload = await self._proposition_enrichment_payload(
            proposition_id,
            proposition_summary,
            result,
        )
        if payload is None:
            return None

        proposition = await self._upsert_proposition_with_detail(payload)
        return proposition.id

    async def _uses_postgresql(self) -> bool:
        async with self.sessionmaker() as session:
            return session.get_bind().dialect.name == "postgresql"

    async def _upsert_proposition_batch(self, payloads: list[dict[str, Any]]) -> None:
        if not payloads:
            return
        async with self.sessionmaker() as session:
            if session.get_bind().dialect.name == "postgresql":
                await self._upsert_proposition_rows(session, payloads)
            else:
                for payload in payloads:
                    await self._upsert_proposition(session, payload)
            await session.commit()

    async def _upsert_proposition_rows(
        self,
        session: AsyncSession,
        payloads: list[dict[str, Any]],
    ) -> None:
        rows = [_proposition_row_from_payload(payload) for payload in payloads]
        await self._bulk_upsert_rows(
            session,
            Proposition,
            rows,
            index_columns=["camara_id"],
            update_columns=[
                "uri",
                "type_acronym",
                "type_code",
                "number",
                "year",
                "ementa",
                "chamber_url",
                "raw_payload",
            ],
        )

    async def _upsert_legislator_rows(
        self,
        session: AsyncSession,
        rows: list[dict[str, Any]],
    ) -> None:
        await self._bulk_upsert_rows(
            session,
            Legislator,
            rows,
            index_columns=["camara_id"],
            update_columns=[
                "uri",
                "name",
                "name_normalized",
                "current_party",
                "current_party_normalized",
                "current_uf",
                "current_legislature_id",
                "photo_url",
                "email",
            ],
        )

    async def _upsert_legislator_term_rows(
        self,
        session: AsyncSession,
        rows: list[dict[str, Any]],
    ) -> None:
        await self._bulk_upsert_rows(
            session,
            LegislatorTerm,
            rows,
            index_columns=["legislator_id", "legislature_id", "party", "uf"],
            update_columns=[],
        )

    async def _upsert_voting_session_rows(
        self,
        session: AsyncSession,
        rows: list[dict[str, Any]],
    ) -> None:
        await self._bulk_upsert_rows(
            session,
            VotingSession,
            rows,
            index_columns=["camara_id"],
            update_columns=[
                "uri",
                "proposition_id",
                "start_at",
                "end_at",
                "description",
                "result",
                "participation_rate",
                "raw_payload",
            ],
        )

    async def _upsert_vote_rows(
        self,
        session: AsyncSession,
        rows: list[dict[str, Any]],
    ) -> None:
        await self._bulk_upsert_rows(
            session,
            Vote,
            rows,
            index_columns=["voting_session_id", "legislator_id"],
            update_columns=[
                "value",
                "party",
                "uf",
                "legislature_id",
                "legislator_name",
                "raw_payload",
            ],
        )

    async def _upsert_legislator_orgao_rows(
        self,
        session: AsyncSession,
        rows: list[dict[str, Any]],
    ) -> None:
        await self._bulk_upsert_rows(
            session,
            LegislatorOrgao,
            rows,
            index_columns=["legislator_id", "camara_orgao_id", "cargo"],
            update_columns=[
                "orgao_sigla",
                "orgao_nome",
                "start_date",
                "end_date",
            ],
        )

    async def _bulk_upsert_rows(
        self,
        session: AsyncSession,
        model: type,
        rows: list[dict[str, Any]],
        *,
        index_columns: list[str],
        update_columns: list[str],
    ) -> None:
        if not rows:
            return
        table = model.__table__
        unique_rows = _dedupe_rows(rows, index_columns)
        conflict_columns = [table.c[name] for name in index_columns]
        # Use the table's column count — SQLAlchemy may emit more columns than
        # the dict keys (e.g. columns with Python-side defaults like
        # ``interaction_count``).
        table_column_count = len(table.columns)
        max_rows = _bind_safe_chunk_size(
            unique_rows, self.batch_size, table_column_count=table_column_count,
        )
        for chunk in _chunks(unique_rows, max_rows):
            insert_stmt = pg_insert(table).values(chunk)
            if not update_columns:
                statement = insert_stmt.on_conflict_do_nothing(index_elements=conflict_columns)
            else:
                set_values = {
                    column_name: getattr(insert_stmt.excluded, column_name)
                    for column_name in update_columns
                }
                if "updated_at" in table.c:
                    set_values["updated_at"] = func.now()
                statement = insert_stmt.on_conflict_do_update(
                    index_elements=conflict_columns,
                    set_=set_values,
                )
            await session.execute(statement)

    async def _usable_proposition_id_map(
        self,
        session: AsyncSession,
        camara_ids: Iterable[int],
    ) -> dict[int, int]:
        ids = list(camara_ids)
        if not ids:
            return {}
        rows = await session.execute(
            select(
                Proposition.camara_id,
                Proposition.id,
                Proposition.type_acronym,
                Proposition.number,
                Proposition.year,
                Proposition.ementa,
            ).where(Proposition.camara_id.in_(ids))
        )
        return {
            int(camara_id): int(row_id)
            for camara_id, row_id, type_acronym, number, year, ementa in rows.all()
            if _proposition_metadata_is_complete(type_acronym, number, year, ementa)
        }

    async def _proposition_enrichment_payload(
        self,
        proposition_id: int,
        fallback_payload: dict[str, Any],
        result: ETLResult,
    ) -> dict[str, Any] | None:
        try:
            payload = await self.client.get_proposition(proposition_id)
        except Exception as exc:  # noqa: BLE001
            if _proposition_payload_metadata_is_complete(fallback_payload):
                return _proposition_payload_from_file(fallback_payload)
            result.errors.append(
                {
                    "entity": "proposition_enrichment",
                    "id": proposition_id,
                    "error": str(exc),
                }
            )
            return None

        try:
            normalized = _proposition_payload_from_file(payload)
        except Exception as exc:  # noqa: BLE001
            result.errors.append(
                {
                    "entity": "proposition_enrichment",
                    "id": proposition_id,
                    "error": str(exc),
                }
            )
            return None

        if _proposition_payload_metadata_is_complete(normalized):
            return normalized

        if _proposition_payload_metadata_is_complete(fallback_payload):
            return _proposition_payload_from_file(fallback_payload)

        result.errors.append(
            {
                "entity": "proposition_enrichment",
                "id": proposition_id,
                "error": "Camara proposition detail is incomplete",
            }
        )
        return None

    async def _legislator_id_map(
        self,
        session: AsyncSession,
        camara_ids: Iterable[int],
    ) -> dict[int, int]:
        ids = list(camara_ids)
        if not ids:
            return {}
        rows = await session.execute(
            select(Legislator.camara_id, Legislator.id).where(Legislator.camara_id.in_(ids))
        )
        return {int(camara_id): int(row_id) for camara_id, row_id in rows.all()}

    async def _voting_session_id_map(
        self,
        session: AsyncSession,
        camara_ids: Iterable[str],
    ) -> dict[str, int]:
        ids = list(camara_ids)
        if not ids:
            return {}
        rows = await session.execute(
            select(VotingSession.camara_id, VotingSession.id).where(
                VotingSession.camara_id.in_(ids)
            )
        )
        return {str(camara_id): int(row_id) for camara_id, row_id in rows.all()}

    async def _process_voting_payload(
        self,
        proposition_db_id: int,
        voting_id: str,
        voting_summary: dict[str, Any],
        voting_payload: dict[str, Any],
        raw_votes: list[dict[str, Any]],
        result: ETLResult,
    ) -> None:
        start_at = pick_voting_start(voting_payload) or pick_voting_start(voting_summary)
        start_at = comparable_datetime(start_at)
        legislature_id = self._voting_legislature_id(
            voting_payload=voting_payload,
            raw_votes=raw_votes,
            result=result,
            voting_id=voting_id,
            voting_summary=voting_summary,
        )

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

    async def _sync_deputies_for_range(
        self,
        start_date: dt.date,
        end_date: dt.date,
        result: ETLResult,
    ) -> None:
        legislature_ids = _legislatures_for_range(start_date, end_date)
        if not legislature_ids:
            self._progress("Deputies: no overlapping legislatures for selected range")
            return

        legislature_label = ", ".join(str(item) for item in legislature_ids)
        self._progress(f"Deputies: syncing rosters for legislatures {legislature_label}")
        for legislature_id in legislature_ids:
            await self._sync_deputies_for_legislature(legislature_id, result)
        self._progress(f"Deputies: rosters synced for legislatures {legislature_label}")

    async def _sync_deputies_for_legislature(
        self,
        legislature_id: int,
        result: ETLResult,
    ) -> None:
        started_at = time.perf_counter()
        deputies = await self._active_deputies(legislature_id)
        if not deputies:
            self._progress(f"Deputies L{legislature_id}: roster empty")
            await self._sync_legislature_orgao_memberships(legislature_id, result)
            return

        detail_needed = await self._deputies_needing_detail(deputies)
        details_by_id = await self._fetch_deputy_details(detail_needed)

        async with self.sessionmaker() as session:
            if session.get_bind().dialect.name == "postgresql":
                await self._upsert_legislator_rows(
                    session,
                    [_legislator_row_from_payload(deputy) for deputy in deputies],
                )
                legislator_map = await self._legislator_id_map(
                    session,
                    [
                        camara_id
                        for deputy in deputies
                        if (camara_id := deputy_camara_id(deputy)) is not None
                    ],
                )
                await self._upsert_legislator_term_rows(
                    session,
                    [
                        {
                            "legislator_id": legislator_map[camara_id],
                            "legislature_id": legislature_id,
                            "party": deputy_party(deputy),
                            "uf": deputy_uf(deputy),
                        }
                        for deputy in deputies
                        if (camara_id := deputy_camara_id(deputy)) in legislator_map
                    ],
                )
                rows = (
                    await session.execute(
                        select(Legislator).where(Legislator.camara_id.in_(details_by_id))
                    )
                ).scalars().all()
                for row in rows:
                    detail = details_by_id.get(row.camara_id)
                    if detail is not None:
                        await self._enrich_legislator_detail(session, row, detail)
            else:
                for deputy in deputies:
                    detail = details_by_id.get(deputy_camara_id(deputy), deputy)
                    merged = {**deputy, **detail}
                    legislator = await self._upsert_legislator(session, merged)
                    if deputy_camara_id(deputy) in details_by_id:
                        await self._enrich_legislator_detail(session, legislator, detail)
            await session.commit()

        elapsed = max(time.perf_counter() - started_at, 0.001)
        self._progress(
            f"Deputies L{legislature_id}: roster upserted {len(deputies)} deputies, "
            f"enriched {len(details_by_id)} in {elapsed:.1f}s"
        )
        await self._sync_legislature_orgao_memberships(legislature_id, result)

    async def _deputies_needing_detail(
        self,
        deputies: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        ids = [
            camara_id
            for deputy in deputies
            if (camara_id := deputy_camara_id(deputy)) is not None
        ]
        if not ids:
            return []

        async with self.sessionmaker() as session:
            rows = await session.execute(
                select(
                    Legislator.camara_id,
                    Legislator.civil_name,
                    Legislator.gender,
                    Legislator.birth_date,
                    Legislator.birth_uf,
                    Legislator.birth_city,
                    Legislator.education,
                    Legislator.website,
                    Legislator.office_info,
                ).where(Legislator.camara_id.in_(ids))
            )
            complete_ids = {
                int(camara_id)
                for (
                    camara_id,
                    civil_name,
                    gender,
                    birth_date,
                    birth_uf,
                    birth_city,
                    education,
                    website,
                    office_info,
                ) in rows.all()
                if _legislator_bio_is_populated(
                    civil_name=civil_name,
                    gender=gender,
                    birth_date=birth_date,
                    birth_uf=birth_uf,
                    birth_city=birth_city,
                    education=education,
                    website=website,
                    office_info=office_info,
                )
            }

        return [
            deputy
            for deputy in deputies
            if (camara_id := deputy_camara_id(deputy)) is not None
            and camara_id not in complete_ids
        ]

    async def _fetch_deputy_details(
        self,
        deputies: list[dict[str, Any]],
    ) -> dict[int, dict[str, Any]]:
        sem = asyncio.Semaphore(5)
        details: dict[int, dict[str, Any]] = {}

        async def fetch_detail(deputy: dict[str, Any]) -> None:
            camara_id = deputy_camara_id(deputy)
            if camara_id is None:
                return
            async with sem:
                try:
                    details[camara_id] = await self.client.get_deputy(camara_id)
                except Exception:  # noqa: BLE001
                    return

        await asyncio.gather(*[asyncio.create_task(fetch_detail(deputy)) for deputy in deputies])
        return details

    async def _sync_legislature_orgao_memberships(
        self,
        legislature_id: int,
        result: ETLResult,
    ) -> None:
        started_at = time.perf_counter()
        try:
            orgaos = [
                item async for item in self.client.iter_orgao_deputies_file(legislature_id)
            ]
        except Exception as exc:  # noqa: BLE001
            result.errors.append(
                {
                    "entity": "orgao_memberships",
                    "id": legislature_id,
                    "error": str(exc),
                }
            )
            self._progress(
                f"Deputies L{legislature_id}: orgao memberships skipped after bulk file error"
            )
            return

        deputy_ids = {
            camara_id
            for item in orgaos
            if (camara_id := _membership_deputy_id(item)) is not None
        }
        async with self.sessionmaker() as session:
            legislator_map = await self._legislator_id_map(session, deputy_ids)
            rows = [
                row
                for item in orgaos
                if (
                    row := _legislator_orgao_row_from_payload(
                        item,
                        legislator_map=legislator_map,
                    )
                )
                is not None
            ]
            if session.get_bind().dialect.name == "postgresql":
                await self._upsert_legislator_orgao_rows(session, rows)
            else:
                await self._upsert_legislator_orgaos_sqlite(session, rows)
            await session.commit()

        elapsed = max(time.perf_counter() - started_at, 0.001)
        self._progress(
            f"Deputies L{legislature_id}: orgao memberships upserted {len(rows)}/"
            f"{len(orgaos)} rows in {elapsed:.1f}s"
        )

    async def _upsert_legislator_orgaos_sqlite(
        self,
        session: AsyncSession,
        rows: list[dict[str, Any]],
    ) -> None:
        if not rows:
            return
        keys = {
            (row["legislator_id"], row["camara_orgao_id"], row["cargo"])
            for row in rows
        }
        existing_rows = (
            await session.execute(
                select(LegislatorOrgao).where(
                    LegislatorOrgao.legislator_id.in_(
                        {legislator_id for legislator_id, _orgao_id, _cargo in keys}
                    )
                )
            )
        ).scalars().all()
        existing_by_key = {
            (row.legislator_id, row.camara_orgao_id, row.cargo): row
            for row in existing_rows
        }
        for row in _dedupe_rows(rows, ["legislator_id", "camara_orgao_id", "cargo"]):
            key = (row["legislator_id"], row["camara_orgao_id"], row["cargo"])
            existing = existing_by_key.get(key)
            values = {
                "orgao_sigla": row["orgao_sigla"],
                "orgao_nome": row["orgao_nome"],
                "start_date": row["start_date"],
                "end_date": row["end_date"],
            }
            if existing is None:
                session.add(LegislatorOrgao(**row))
            else:
                for name, value in values.items():
                    setattr(existing, name, value)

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
        camara_id = _proposition_id(payload)
        if camara_id is None:
            raise ValueError(f"Could not identify proposition in payload: {payload}")
        row = (
            await session.execute(select(Proposition).where(Proposition.camara_id == camara_id))
        ).scalar_one_or_none()
        values = _proposition_row_from_payload(payload)
        values.pop("camara_id")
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


def _legislatures_for_range(start_date: dt.date, end_date: dt.date) -> list[int]:
    legislatures: set[int] = set()
    for year in range(start_date.year, end_date.year + 1):
        legislature_id = infer_legislature_id(dt.datetime(year, 1, 1, tzinfo=dt.UTC))
        if legislature_id is not None:
            legislatures.add(legislature_id)
    return sorted(legislatures)


def comparable_datetime(moment: dt.datetime | None) -> dt.datetime | None:
    if moment is None:
        return None
    if moment.tzinfo is None:
        return moment.replace(tzinfo=dt.UTC)
    return moment.astimezone(dt.UTC)


def _chunks[T](items: list[T], size: int) -> Iterable[list[T]]:
    for index in range(0, len(items), size):
        yield items[index:index + size]


def _bind_safe_chunk_size(
    rows: list[dict[str, Any]],
    batch_size: int,
    budget: int = POSTGRES_BULK_UPSERT_PARAMETER_BUDGET,
    *,
    table_column_count: int | None = None,
) -> int:
    """Return the max number of rows per INSERT that fits within *budget* bind parameters.

    *table_column_count*, when provided, is the number of columns on the target
    table.  This is the authoritative source because SQLAlchemy may include
    columns that are absent from the row dicts (e.g. those with Python-side
    defaults like ``Proposition.interaction_count``).

    If *rows* is empty, returns *batch_size* unchanged (the caller will
    short-circuit anyway).
    """
    if not rows:
        return batch_size
    if table_column_count is not None and table_column_count > 0:
        params_per_row = table_column_count
    else:
        params_per_row = len(rows[0])
    if params_per_row <= 0:
        return batch_size
    max_rows = max(1, budget // params_per_row)
    return min(batch_size, max_rows)


def _dedupe_rows(rows: list[dict[str, Any]], key_columns: list[str]) -> list[dict[str, Any]]:
    deduped: dict[tuple[Any, ...], dict[str, Any]] = {}
    for row in rows:
        deduped[tuple(row.get(column) for column in key_columns)] = row
    return list(deduped.values())


def _select_voting_mappings(
    *,
    voting_rows: dict[str, dict[str, Any]],
    votes_by_voting_id: dict[str, list[dict[str, Any]]],
    mappings: list[dict[str, Any]],
    max_pairs: int | None,
) -> list[tuple[str, int, dict[str, Any], dict[str, Any]]]:
    selected: list[tuple[str, int, dict[str, Any], dict[str, Any]]] = []
    seen_votings: set[str] = set()

    for mapping in mappings:
        voting_id = _voting_id(mapping)
        proposition_id = _proposition_id(mapping)
        if voting_id is None or proposition_id is None or voting_id not in voting_rows:
            continue
        if voting_id in seen_votings or not votes_by_voting_id.get(voting_id):
            continue
        seen_votings.add(voting_id)
        selected.append((voting_id, proposition_id, voting_rows[voting_id], mapping))
        if max_pairs is not None and len(selected) >= max_pairs:
            break

    return selected


def _proposition_metadata_is_complete(
    type_acronym: Any,
    number: Any,
    year: Any,
    ementa: Any,
) -> bool:
    return (
        isinstance(type_acronym, str)
        and bool(type_acronym.strip())
        and _nonzero_int(number)
        and _nonzero_int(year)
        and isinstance(ementa, str)
        and bool(ementa.strip())
    )


def _proposition_payload_metadata_is_complete(payload: dict[str, Any]) -> bool:
    try:
        normalized = _proposition_payload_from_file(payload)
    except Exception:  # noqa: BLE001
        return False
    return _proposition_metadata_is_complete(
        normalized.get("siglaTipo"),
        normalized.get("numero"),
        normalized.get("ano"),
        normalized.get("ementa"),
    )


def _nonzero_int(value: Any) -> bool:
    if value is None or value == "":
        return False
    try:
        return int(value) != 0
    except (TypeError, ValueError):
        return False


def _legislator_bio_is_populated(
    *,
    civil_name: Any,
    gender: Any,
    birth_date: Any,
    birth_uf: Any,
    birth_city: Any,
    education: Any,
    website: Any,
    office_info: Any,
) -> bool:
    return any(
        value not in (None, "", {})
        for value in (
            civil_name,
            gender,
            birth_date,
            birth_uf,
            birth_city,
            education,
            website,
            office_info,
        )
    )


def _proposition_row_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    camara_id = _proposition_id(payload)
    if camara_id is None:
        raise ValueError(f"Could not identify proposition in payload: {payload}")
    return {
        "camara_id": camara_id,
        "uri": payload.get("uri"),
        "type_acronym": (
            payload.get("siglaTipo")
            or payload.get("siglaTipoProposicao")
            or payload.get("tipo")
            or ""
        ),
        "type_code": payload.get("codTipo") or payload.get("codTipoProposicao"),
        "number": int(payload.get("numero") or payload.get("numeroProposicao") or 0),
        "year": int(payload.get("ano") or payload.get("anoProposicao") or 0),
        "ementa": payload.get("ementa") or "",
        "chamber_url": chamber_proposition_url(camara_id),
        "raw_payload": payload,
    }


def _legislator_row_from_payload(payload: dict[str, Any]) -> dict[str, Any]:
    camara_id = deputy_camara_id(payload)
    if camara_id is None:
        raise ValueError(f"Could not identify deputy in payload: {payload}")
    deputy = deputy_payload(payload)
    party = deputy_party(payload)
    name = deputy_name(payload) or f"Deputado {camara_id}"
    return {
        "camara_id": camara_id,
        "uri": deputy.get("uri") or payload.get("uri"),
        "name": name,
        "name_normalized": normalize_key(name),
        "current_party": party,
        "current_party_normalized": normalize_key(party) if party else None,
        "current_uf": deputy_uf(payload),
        "current_legislature_id": deputy_legislature_id(payload),
        "photo_url": deputy.get("urlFoto"),
        "email": deputy.get("email"),
    }


def _voting_session_row_from_info(info: dict[str, Any]) -> dict[str, Any]:
    return {
        "camara_id": info["voting_id"],
        "uri": info["uri"],
        "proposition_id": info["proposition_id"],
        "start_at": info["start_at"],
        "end_at": info["end_at"],
        "description": info["description"],
        "result": info["result"],
        "participation_rate": info["participation_rate"],
        "raw_payload": info["raw_payload"],
    }


def _vote_spec_from_payload(
    *,
    payload: dict[str, Any],
    legislator_camara_id: int,
    value: VoteValue,
    legislature_id: int | None,
    fallback_legislator: dict[str, Any] | None = None,
) -> dict[str, Any]:
    source = fallback_legislator or payload
    return {
        "legislator_camara_id": legislator_camara_id,
        "value": value,
        "party": deputy_party(source),
        "uf": deputy_uf(source),
        "legislature_id": legislature_id,
        "legislator_name": deputy_name(source),
        "raw_payload": payload,
    }


def _legislator_orgao_row_from_payload(
    payload: dict[str, Any],
    *,
    legislator_map: dict[int, int],
) -> dict[str, Any] | None:
    deputy_id = _membership_deputy_id(payload)
    orgao_id = _membership_orgao_id(payload)
    if deputy_id is None or orgao_id is None or deputy_id not in legislator_map:
        return None
    cargo = payload.get("titulo") or payload.get("cargo") or payload.get("descricaoCargo") or ""
    return {
        "legislator_id": legislator_map[deputy_id],
        "camara_orgao_id": orgao_id,
        "orgao_sigla": payload.get("siglaOrgao") or payload.get("sigla"),
        "orgao_nome": (
            payload.get("nomeOrgao")
            or payload.get("nomePublicacao")
            or payload.get("nome")
        ),
        "cargo": str(cargo),
        "start_date": parse_date(payload.get("dataInicio")),
        "end_date": parse_date(payload.get("dataFim")),
    }


def _membership_deputy_id(payload: dict[str, Any]) -> int | None:
    raw_id = (
        payload.get("idDeputado")
        or payload.get("codDeputado")
        or payload.get("deputado_id")
    )
    if raw_id is None:
        deputy = payload.get("deputado")
        if isinstance(deputy, dict):
            raw_id = deputy.get("id") or deputy.get("idDeputado") or deputy.get("codDeputado")
    if raw_id is None:
        raw_id = _last_uri_int(payload.get("uriDeputado") or payload.get("uriParlamentar"))
    return int(raw_id) if raw_id is not None and raw_id != "" else None


def _membership_orgao_id(payload: dict[str, Any]) -> int | None:
    raw_id = payload.get("idOrgao") or payload.get("codOrgao") or payload.get("orgao_id")
    if raw_id is None:
        orgao = payload.get("orgao")
        if isinstance(orgao, dict):
            raw_id = orgao.get("id") or orgao.get("idOrgao") or orgao.get("codOrgao")
    if raw_id is None:
        raw_id = _last_uri_int(payload.get("uriOrgao"))
    return int(raw_id) if raw_id is not None and raw_id != "" else None


def _last_uri_int(value: Any) -> int | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        return int(value.rstrip("/").split("/")[-1])
    except ValueError:
        return None


def _proposition_id(payload: dict[str, Any]) -> int | None:
    raw_id = payload.get("id") or payload.get("idProposicao") or payload.get("codProposicao")
    if raw_id is None:
        uri = payload.get("uriProposicao") or payload.get("uri")
        if isinstance(uri, str):
            raw_id = uri.rstrip("/").split("/")[-1]
    if raw_id is None:
        prop = payload.get("proposicao_") or payload.get("proposicao")
        if isinstance(prop, dict):
            raw_id = prop.get("id") or prop.get("idProposicao") or prop.get("codProposicao")
            if raw_id is None:
                uri = prop.get("uriProposicao") or prop.get("uri")
                if isinstance(uri, str):
                    raw_id = uri.rstrip("/").split("/")[-1]
    if raw_id is None:
        return None
    return int(raw_id)


def _voting_id(payload: dict[str, Any]) -> str | None:
    raw_id = payload.get("idVotacao") or payload.get("id_votacao") or payload.get("id")
    if raw_id is None:
        uri = payload.get("uriVotacao") or payload.get("uri")
        if isinstance(uri, str):
            raw_id = uri.rstrip("/").split("/")[-1]
    return str(raw_id) if raw_id is not None and raw_id != "" else None


def _proposition_payload_from_file(payload: dict[str, Any]) -> dict[str, Any]:
    proposition_id = _proposition_id(payload)
    if proposition_id is None:
        raise ValueError(f"Could not identify proposition in payload: {payload}")
    return {
        **payload,
        "id": proposition_id,
        "uri": payload.get("uri")
        or payload.get("uriProposicao")
        or f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{proposition_id}",
        "siglaTipo": payload.get("siglaTipo") or payload.get("siglaTipoProposicao"),
        "codTipo": payload.get("codTipo") or payload.get("codTipoProposicao"),
        "numero": payload.get("numero") or payload.get("numeroProposicao"),
        "ano": payload.get("ano") or payload.get("anoProposicao"),
        "ementa": payload.get("ementa") or "",
    }


def _proposition_in_date_range(
    payload: dict[str, Any],
    start_date: dt.date,
    end_date: dt.date,
) -> bool:
    presented_at = parse_date(payload.get("dataApresentacao"))
    if presented_at is None:
        raw_year = payload.get("ano") or payload.get("anoProposicao")
        if raw_year is None:
            return True
        try:
            year = int(raw_year)
        except (TypeError, ValueError):
            return True
        return start_date.year <= year <= end_date.year
    return start_date <= presented_at <= end_date


def _voting_in_date_range(
    payload: dict[str, Any],
    start_date: dt.date,
    end_date: dt.date,
) -> bool:
    started_at = pick_voting_start(payload)
    if started_at is None:
        raw_year = payload.get("ano")
        if raw_year is None:
            return True
        try:
            year = int(raw_year)
        except (TypeError, ValueError):
            return True
        return start_date.year <= year <= end_date.year
    return start_date <= started_at.date() <= end_date
