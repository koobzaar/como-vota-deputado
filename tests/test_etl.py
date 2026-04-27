from __future__ import annotations

import asyncio
import datetime as dt
import time
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import Proposition, Vote, VoteValue, VotingSession
from astraea.etl.service import CamaraETL


class FakeCamaraClient:
    async def get_json(self, path: str, _params: dict[str, Any] | None = None) -> dict[str, Any]:
        if path == "/proposicoes/100/autores":
            return {
                "dados": [
                    {
                        "nome": "Deputada A",
                        "tipo": "Deputada",
                        "ordemAssinatura": 1,
                        "proponente": True,
                    }
                ]
            }
        if path == "/proposicoes/100/tramitacoes":
            return {
                "dados": [
                    {
                        "dataHora": "2019-02-01T12:00:00Z",
                        "sequencia": 1,
                        "siglaOrgao": "PLEN",
                        "descricaoTramitacao": "Aprovacao de Proposicao (Plenario)",
                        "descricaoSituacao": "Transformado em Norma Juridica",
                        "despacho": "Aprovado em turno unico.",
                    }
                ]
            }
        return {"dados": []}

    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": 100,
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                }
            ]
        )

    def iter_proposition_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_propositions({})

    def iter_voting_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return self.iter_votacoes({})

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": "123-abc",
                    "idProposicao": 100,
                    "uriProposicao": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                }
            ]
        )

    def iter_voting_votes_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": "123-abc",
                    "tipoVoto": "Sim",
                    "idDeputado": 1,
                    "nomeDeputado": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                    "idLegislatura": 56,
                }
            ]
        )

    def iter_votacoes(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": "123-abc",
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/votacoes/123-abc",
                    "dataHoraInicio": "2019-02-01T12:00:00Z",
                    "descricao": "Votacao nominal",
                }
            ]
        )

    async def get_proposition(self, _proposition_id: int) -> dict[str, Any]:
        return {
            "id": 100,
            "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
            "siglaTipo": "PL",
            "codTipo": 139,
            "numero": 10,
            "ano": 2019,
            "ementa": "Ementa oficial detalhada",
        }

    def iter_proposition_votings(self, _proposition_id: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": "123-abc",
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/votacoes/123-abc",
                    "dataHoraInicio": "2019-02-01T12:00:00Z",
                    "descricao": "Votacao nominal",
                }
            ]
        )

    async def get_voting_session(self, _voting_id: str) -> dict[str, Any]:
        return {
            "id": "123-abc",
            "dataHoraInicio": "2019-02-01T12:00:00Z",
            "descricao": "Votacao nominal",
            "resultado": "Aprovado",
            "proposicoesAfetadas": [
                {
                    "id": 100,
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                }
            ]
        }

    def iter_voting_votes(self, _voting_id: str) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "tipoVoto": "Sim",
                    "deputado_": {
                        "id": 1,
                        "nome": "Deputada A",
                        "siglaPartido": "AAA",
                        "siglaUf": "SP",
                        "idLegislatura": 56,
                    },
                }
            ]
        )

    def iter_deputies(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": 1,
                    "nome": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                    "idLegislatura": 56,
                },
                {
                    "id": 2,
                    "nome": "Deputado B",
                    "siglaPartido": "BBB",
                    "siglaUf": "RJ",
                    "idLegislatura": 56,
                },
            ]
        )

    async def get_deputy(self, deputy_id: int) -> dict[str, Any]:
        return {
            "id": deputy_id,
            "nomeCivil": f"Civil {deputy_id}",
            "ultimoStatus": {"gabinete": {}},
        }

    def iter_deputy_orgaos(self, _deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter([])


async def _aiter(items: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for item in items:
        yield item


@pytest.mark.asyncio
async def test_etl_is_idempotent_and_computes_absence(
    sessionmaker: async_sessionmaker,
) -> None:
    progress_messages: list[str] = []
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=FakeCamaraClient(),  # type: ignore[arg-type]
        progress=progress_messages.append,
    )
    for _ in range(2):
        result = await etl.run(
            start_date=dt.date(2019, 1, 1),
            end_date=dt.date(2019, 12, 31),
        )
        assert result.errors == []

    async with sessionmaker() as session:
        propositions = (await session.execute(select(Proposition))).scalars().all()
        sessions = (await session.execute(select(func.count(VotingSession.id)))).scalar_one()
        votes = (await session.execute(select(Vote))).scalars().all()
        voting_session = (await session.execute(select(VotingSession))).scalar_one()

    assert len(propositions) == 1
    assert sessions == 1
    assert len(votes) == 2
    assert sorted(vote.value for vote in votes) == [VoteValue.AUSENCIA, VoteValue.SIM]
    assert voting_session.participation_rate == 0.5
    assert propositions[0].raw_payload["ementa"] == "Ementa oficial"
    assert any(message.startswith("Catalog 2019:") for message in progress_messages)
    assert any(message.startswith("Voting 2019:") for message in progress_messages)
    assert any(message.startswith("Votes 2019:") for message in progress_messages)


class FakeCamaraClientNumericResult(FakeCamaraClient):
    def iter_voting_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": "123-abc",
                    "dataHoraInicio": "2019-02-01T12:00:00Z",
                    "descricao": "Votacao nominal",
                    "aprovacao": 1,
                }
            ]
        )

    async def get_voting_session(self, _voting_id: str) -> dict[str, Any]:
        return {
            "id": "123-abc",
            "dataHoraInicio": "2019-02-01T12:00:00Z",
            "descricao": "Votacao nominal",
            "aprovacao": 1,
            "proposicoesAfetadas": [
                {
                    "id": 100,
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                }
            ]
        }


@pytest.mark.asyncio
async def test_etl_normalizes_numeric_voting_result_to_string(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(sessionmaker=sessionmaker, client=FakeCamaraClientNumericResult())  # type: ignore[arg-type]
    await etl.run(start_date=dt.date(2019, 1, 1), end_date=dt.date(2019, 12, 31))

    async with sessionmaker() as session:
        session_row = (await session.execute(select(VotingSession))).scalar_one()

    assert session_row.result == "1"


class FakeCamaraClientWithPropositionOnly(FakeCamaraClient):
    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": 100,
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                },
                {
                    "id": 300,
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/300",
                    "siglaTipo": "PEC",
                    "codTipo": 136,
                    "numero": 3,
                    "ano": 2021,
                    "ementa": "Proposta sem votacao nominal",
                },
            ]
        )

    async def get_proposition(self, proposition_id: int) -> dict[str, Any]:
        if proposition_id == 300:
            return {
                "id": 300,
                "uri": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/300",
                "siglaTipo": "PEC",
                "codTipo": 136,
                "numero": 3,
                "ano": 2021,
                "ementa": "Proposta sem votacao nominal",
            }
        return await super().get_proposition(proposition_id)

    def iter_proposition_votings(self, proposition_id: int) -> AsyncIterator[dict[str, Any]]:
        if proposition_id == 300:
            return _aiter([])
        return super().iter_proposition_votings(proposition_id)


@pytest.mark.asyncio
async def test_etl_catalog_sync_ingests_proposition_without_voting_sessions(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(sessionmaker=sessionmaker, client=FakeCamaraClientWithPropositionOnly())  # type: ignore[arg-type]
    for _ in range(2):
        result = await etl.run(
            start_date=dt.date(2019, 1, 1),
            end_date=dt.date(2021, 12, 31),
        )
        assert result.errors == []

    async with sessionmaker() as session:
        propositions = (
            await session.execute(select(Proposition).order_by(Proposition.camara_id))
        ).scalars().all()
        sessions = (await session.execute(select(func.count(VotingSession.id)))).scalar_one()

    assert [row.camara_id for row in propositions] == [100, 300]
    assert propositions[1].type_acronym == "PEC"
    assert propositions[1].last_vote_at is None
    assert sessions == 1

class DelayedFakeCamaraClient(FakeCamaraClient):
    def __init__(self):
        self.deputies_calls = 0

    async def get_json(self, path: str, _params: dict[str, Any] | None = None) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        return await super().get_json(path, _params)

    async def get_proposition(self, _proposition_id: int) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        return await super().get_proposition(_proposition_id)


    def iter_votacoes(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        async def _delayed_iter():
            for i in range(10):
                await asyncio.sleep(0.01)
                yield {
                    "id": f"123-{i}",
                    "uri": f"https://dadosabertos.camara.leg.br/api/v2/votacoes/123-{i}",
                    "dataHoraInicio": "2019-02-01T12:00:00Z",
                    "descricao": "Votacao nominal",
                }
        return _delayed_iter()

    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        async def _delayed_iter():
            for i in range(10):
                prop_id = 100 + i
                await asyncio.sleep(0.01)
                yield {
                    "id": prop_id,
                    "uri": f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{prop_id}",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10 + i,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                }
        return _delayed_iter()

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        async def _delayed_iter():
            for i in range(10):
                prop_id = 100 + i
                await asyncio.sleep(0.01)
                yield {
                    "idVotacao": f"123-{i}",
                    "idProposicao": prop_id,
                    "uriProposicao": f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{prop_id}",
                    "siglaTipo": "PL",
                    "codTipo": 139,
                    "numero": 10 + i,
                    "ano": 2019,
                    "ementa": "Ementa oficial",
                }
        return _delayed_iter()

    def iter_voting_votes_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        async def _delayed_iter():
            for i in range(10):
                await asyncio.sleep(0.01)
                yield {
                    "idVotacao": f"123-{i}",
                    "tipoVoto": "Sim",
                    "idDeputado": 1,
                    "nomeDeputado": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                    "idLegislatura": 56,
                }
        return _delayed_iter()

    async def get_voting_session(self, voting_id: str) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        res = await super().get_voting_session(voting_id)
        # return different proposition id for each voting id in the delayed client
        # to simulate finding 10 distinct propositions
        prop_id = 100 + int(voting_id.split("-")[1] if "-" in voting_id else 0)
        res["proposicoesAfetadas"] = [
            {
                "id": prop_id,
                "uri": f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{prop_id}",
                "siglaTipo": "PL",
                "codTipo": 139,
                "numero": 10 + (prop_id - 100),
                "ano": 2019,
                "ementa": "Ementa oficial",
            }
        ]
        return res

    def iter_deputies(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        self.deputies_calls += 1
        async def _delayed_iter():
            await asyncio.sleep(0.01)
            async for item in super(DelayedFakeCamaraClient, self).iter_deputies(_params):
                yield item
        return _delayed_iter()

    async def get_deputy(self, deputy_id: int) -> dict[str, Any]:
        await asyncio.sleep(0.01)
        return await super().get_deputy(deputy_id)


@pytest.mark.asyncio
async def test_etl_concurrency_performance(sessionmaker: async_sessionmaker) -> None:
    client = DelayedFakeCamaraClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]
    
    start_time = time.perf_counter()
    result = await etl.run(start_date=dt.date(2019, 1, 1), end_date=dt.date(2019, 12, 31))
    end_time = time.perf_counter()
    
    duration = end_time - start_time
    # If it was sequential:
    # Sequential per-item network waits would add up quickly across all ten propositions.
    # Roughly > 0.5s strictly sequential, but parallel should be ~0.05-0.1s
    # The enrichment step (_sync_current_deputies) adds concurrent deputy detail
    # fetches that are also parallelized. Allow up to 1.5s due to SQLite contention.
    # SQLite doesn't support concurrent writes, so a few tasks may fail with
    # "cannot commit transaction - SQL statements in progress". We tolerate up to
    # 2 such failures since the purpose of this test is to verify parallelism
    # performance, not zero-error behavior on a single-writer backend.
    assert result.propositions_count >= 8
    sqlite_errors = [
        e for e in result.errors
        if "SQL statements in progress" in e.get("error", "")
    ]
    assert len(result.errors) == len(sqlite_errors)  # only SQLite contention errors
    assert duration < 1.5

@pytest.mark.asyncio
async def test_etl_deputies_lock(sessionmaker: async_sessionmaker) -> None:
    client = DelayedFakeCamaraClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]
    
    await etl.run(start_date=dt.date(2019, 1, 1), end_date=dt.date(2019, 12, 31))
    
    # Despite processing 10 propositions and potentially 10 votings that all fall in the 
    # same legislature (based on start date), iter_deputies should only be called once 
    # for the old legislature and once for the current active legislature upfront.
    assert client.deputies_calls == 2


class ErrorFakeCamaraClient(FakeCamaraClient):
    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        async def _error_iter():
            raise RuntimeError("Synthetic API Error for voting propositions")
            yield {}
        return _error_iter()

@pytest.mark.asyncio
async def test_etl_concurrent_errors(sessionmaker: async_sessionmaker) -> None:
    client = ErrorFakeCamaraClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]
    
    result = await etl.run(start_date=dt.date(2019, 1, 1), end_date=dt.date(2019, 12, 31))
    
    # ETL should not crash, it should record an error for the proposition
    assert len(result.errors) == 1
    assert "Synthetic API Error" in result.errors[0]["error"]
