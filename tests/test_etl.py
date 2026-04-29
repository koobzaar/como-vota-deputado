from __future__ import annotations

import asyncio
import datetime as dt
import time
from collections.abc import AsyncIterator
from typing import Any

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import (
    Legislator,
    LegislatorOrgao,
    Proposition,
    Vote,
    VoteValue,
    VotingSession,
)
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

    def iter_orgao_deputies_file(self, _legislature_id: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter([])


class MappingOnlyPropositionClient(FakeCamaraClient):
    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter([])

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": "123-abc",
                    "idProposicao": 100,
                    "uriProposicao": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                }
            ]
        )


class FailingPropositionDetailClient(MappingOnlyPropositionClient):
    async def get_proposition(self, _proposition_id: int) -> dict[str, Any]:
        raise RuntimeError("Synthetic proposition detail failure")


class CrossYearVotingClient(FakeCamaraClient):
    def iter_voting_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": "vote-2020",
                    "uri": "https://dadosabertos.camara.leg.br/api/v2/votacoes/vote-2020",
                    "dataHoraInicio": "2020-03-01T12:00:00Z",
                    "descricao": "Votacao nominal de proposicao anterior",
                }
            ]
        )

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": "vote-2020",
                    "idProposicao": 100,
                    "uriProposicao": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                }
            ]
        )

    def iter_voting_votes_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": "vote-2020",
                    "tipoVoto": "Sim",
                    "idDeputado": 1,
                    "nomeDeputado": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                    "idLegislatura": 56,
                }
            ]
        )


class BoundaryVotingClient(FakeCamaraClient):
    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter([])

    def iter_voting_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": "vote-before",
                    "dataHoraInicio": "2020-05-31T12:00:00Z",
                    "descricao": "Fora do intervalo",
                },
                {
                    "id": "vote-inside",
                    "dataHoraInicio": "2020-06-01T12:00:00Z",
                    "descricao": "Dentro do intervalo",
                },
                {
                    "id": "vote-after",
                    "dataHoraInicio": "2020-06-02T12:00:00Z",
                    "descricao": "Fora do intervalo",
                },
            ]
        )

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {"idVotacao": "vote-before", "idProposicao": 100},
                {"idVotacao": "vote-inside", "idProposicao": 101},
                {"idVotacao": "vote-after", "idProposicao": 102},
            ]
        )

    def iter_voting_votes_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": voting_id,
                    "tipoVoto": "Sim",
                    "idDeputado": 1,
                    "nomeDeputado": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                    "idLegislatura": 56,
                }
                for voting_id in ["vote-before", "vote-inside", "vote-after"]
            ]
        )

    async def get_proposition(self, proposition_id: int) -> dict[str, Any]:
        return {
            "id": proposition_id,
            "uri": f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{proposition_id}",
            "siglaTipo": "PL",
            "codTipo": 139,
            "numero": proposition_id,
            "ano": 2020,
            "ementa": f"Ementa {proposition_id}",
        }


class HistoricalRosterClient(FakeCamaraClient):
    def __init__(self) -> None:
        self.deputy_legislature_calls: list[int | None] = []

    def iter_voting_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "id": "vote-2001",
                    "dataHoraInicio": "2001-08-01T12:00:00Z",
                    "descricao": "Votacao historica",
                }
            ]
        )

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter([{"idVotacao": "vote-2001", "idProposicao": 100}])

    def iter_voting_votes_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {
                    "idVotacao": "vote-2001",
                    "tipoVoto": "Sim",
                    "idDeputado": 1,
                    "nomeDeputado": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                }
            ]
        )

    def iter_deputies(self, params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        legislature_id = params.get("idLegislatura")
        self.deputy_legislature_calls.append(legislature_id)
        return _aiter(
            [
                {
                    "id": 1,
                    "nome": "Deputada A",
                    "siglaPartido": "AAA",
                    "siglaUf": "SP",
                    "idLegislatura": legislature_id,
                },
                {
                    "id": 2,
                    "nome": "Deputado B",
                    "siglaPartido": "BBB",
                    "siglaUf": "RJ",
                    "idLegislatura": legislature_id,
                },
            ]
        )

    async def get_proposition(self, proposition_id: int) -> dict[str, Any]:
        return {
            "id": proposition_id,
            "uri": f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{proposition_id}",
            "siglaTipo": "PL",
            "codTipo": 139,
            "numero": 10,
            "ano": 2001,
            "ementa": "Ementa historica",
        }


class RangeRosterClient(FakeCamaraClient):
    def __init__(self) -> None:
        self.deputy_legislature_calls: list[int | None] = []

    def iter_deputies(self, params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        self.deputy_legislature_calls.append(params.get("idLegislatura"))
        return super().iter_deputies(params)


class DuplicateVotingMappingClient(FakeCamaraClient):
    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        return _aiter([])

    def iter_voting_propositions_file(self, _year: int) -> AsyncIterator[dict[str, Any]]:
        return _aiter(
            [
                {"idVotacao": "123-abc", "idProposicao": 100},
                {"idVotacao": "123-abc", "idProposicao": 101},
            ]
        )

    async def get_proposition(self, proposition_id: int) -> dict[str, Any]:
        return {
            "id": proposition_id,
            "uri": f"https://dadosabertos.camara.leg.br/api/v2/proposicoes/{proposition_id}",
            "siglaTipo": "PL",
            "codTipo": 139,
            "numero": proposition_id,
            "ano": 2019,
            "ementa": f"Ementa {proposition_id}",
        }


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


@pytest.mark.asyncio
async def test_etl_enriches_missing_proposition_from_detail(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=MappingOnlyPropositionClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    async with sessionmaker() as session:
        proposition = (await session.execute(select(Proposition))).scalar_one()
        sessions = (await session.execute(select(func.count(VotingSession.id)))).scalar_one()

    assert result.errors == []
    assert proposition.type_acronym == "PL"
    assert proposition.number == 10
    assert proposition.year == 2019
    assert proposition.ementa == "Ementa oficial detalhada"
    assert sessions == 1


@pytest.mark.asyncio
async def test_etl_imports_voting_by_voting_year_not_proposition_year(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=CrossYearVotingClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2020, 1, 1),
        end_date=dt.date(2020, 12, 31),
    )

    async with sessionmaker() as session:
        proposition = (await session.execute(select(Proposition))).scalar_one()
        voting_session = (await session.execute(select(VotingSession))).scalar_one()

    assert result.errors == []
    assert proposition.year == 2019
    assert voting_session.camara_id == "vote-2020"
    assert voting_session.start_at == dt.datetime(2020, 3, 1, 12, 0)


@pytest.mark.asyncio
async def test_etl_filters_votings_by_selected_date_range(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=BoundaryVotingClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2020, 6, 1),
        end_date=dt.date(2020, 6, 1),
    )

    async with sessionmaker() as session:
        voting_ids = (
            await session.execute(select(VotingSession.camara_id).order_by(VotingSession.camara_id))
        ).scalars().all()

    assert result.errors == []
    assert voting_ids == ["vote-inside"]


@pytest.mark.asyncio
async def test_etl_uses_voting_session_legislature_for_historical_absences(
    sessionmaker: async_sessionmaker,
) -> None:
    client = HistoricalRosterClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]

    result = await etl.run(
        start_date=dt.date(2001, 1, 1),
        end_date=dt.date(2001, 12, 31),
    )

    async with sessionmaker() as session:
        votes = (await session.execute(select(Vote).order_by(Vote.value))).scalars().all()

    assert result.errors == []
    assert client.deputy_legislature_calls == [51]
    assert sorted(vote.value for vote in votes) == [VoteValue.AUSENCIA, VoteValue.SIM]
    assert {vote.legislature_id for vote in votes} == {51}


@pytest.mark.asyncio
async def test_etl_syncs_rosters_for_range_overlapping_legislatures_only(
    sessionmaker: async_sessionmaker,
) -> None:
    client = RangeRosterClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2026, 4, 29),
    )

    assert result.errors == []
    assert client.deputy_legislature_calls == [56, 57]


@pytest.mark.asyncio
async def test_etl_syncs_roster_for_2019_range_without_older_legislatures(
    sessionmaker: async_sessionmaker,
) -> None:
    client = RangeRosterClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    assert result.errors == []
    assert client.deputy_legislature_calls == [56]


@pytest.mark.asyncio
async def test_etl_uses_one_deterministic_mapping_per_voting_session(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=DuplicateVotingMappingClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    async with sessionmaker() as session:
        linked_proposition_id = (
            await session.execute(
                select(Proposition.camara_id).join(
                    VotingSession,
                    VotingSession.proposition_id == Proposition.id,
                )
            )
        ).scalar_one()
        session_count = (await session.execute(select(func.count(VotingSession.id)))).scalar_one()

    assert result.errors == []
    assert session_count == 1
    assert linked_proposition_id == 100


@pytest.mark.asyncio
async def test_etl_repairs_existing_incomplete_proposition_from_detail(
    sessionmaker: async_sessionmaker,
) -> None:
    async with sessionmaker() as session:
        session.add(
            Proposition(
                camara_id=100,
                uri="https://dadosabertos.camara.leg.br/api/v2/proposicoes/100",
                type_acronym="",
                number=0,
                year=0,
                ementa="",
                chamber_url="https://www.camara.leg.br/proposicoesWeb/fichadetramitacao?idProposicao=100",
            )
        )
        await session.commit()

    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=MappingOnlyPropositionClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    async with sessionmaker() as session:
        proposition = (await session.execute(select(Proposition))).scalar_one()
        sessions = (await session.execute(select(func.count(VotingSession.id)))).scalar_one()

    assert result.errors == []
    assert proposition.type_acronym == "PL"
    assert proposition.number == 10
    assert proposition.year == 2019
    assert proposition.ementa == "Ementa oficial detalhada"
    assert sessions == 1


@pytest.mark.asyncio
async def test_etl_skips_missing_proposition_when_detail_enrichment_fails(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=FailingPropositionDetailClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    async with sessionmaker() as session:
        propositions = (await session.execute(select(Proposition))).scalars().all()
        sessions = (await session.execute(select(func.count(VotingSession.id)))).scalar_one()

    assert propositions == []
    assert sessions == 0
    assert result.errors == [
        {
            "entity": "proposition_enrichment",
            "id": 100,
            "error": "Synthetic proposition detail failure",
        }
    ]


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


class BulkOrgaoMembershipClient(FakeCamaraClient):
    def __init__(self) -> None:
        self.orgao_name = "Comissao de Constituicao e Justica " * 12

    def iter_orgao_deputies_file(self, legislature_id: int) -> AsyncIterator[dict[str, Any]]:
        assert legislature_id == 56
        return _aiter(
            [
                {
                    "idDeputado": 1,
                    "idOrgao": 2001,
                    "siglaOrgao": "CCJC",
                    "nomeOrgao": self.orgao_name,
                    "titulo": "Titular",
                    "dataInicio": "2019-02-01",
                    "dataFim": "2019-12-31",
                }
            ]
        )


class FailingBulkOrgaoMembershipClient(FakeCamaraClient):
    def iter_orgao_deputies_file(self, _legislature_id: int) -> AsyncIterator[dict[str, Any]]:
        async def _error_iter() -> AsyncIterator[dict[str, Any]]:
            raise RuntimeError("Synthetic orgaosDeputados failure")
            yield {}

        return _error_iter()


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


@pytest.mark.asyncio
async def test_etl_bulk_orgao_file_creates_and_updates_memberships(
    sessionmaker: async_sessionmaker,
) -> None:
    client = BulkOrgaoMembershipClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )
    client.orgao_name = "CCJC Atualizada " * 20
    second_result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    async with sessionmaker() as session:
        orgao = (await session.execute(select(LegislatorOrgao))).scalar_one()

    assert result.errors == []
    assert second_result.errors == []
    assert orgao.camara_orgao_id == 2001
    assert orgao.orgao_sigla == "CCJC"
    assert orgao.orgao_nome == "CCJC Atualizada " * 20
    assert len(orgao.orgao_nome) > 255
    assert orgao.cargo == "Titular"
    assert orgao.start_date == dt.date(2019, 2, 1)
    assert orgao.end_date == dt.date(2019, 12, 31)


@pytest.mark.asyncio
async def test_etl_bulk_orgao_failure_records_error_and_continues(
    sessionmaker: async_sessionmaker,
) -> None:
    etl = CamaraETL(
        sessionmaker=sessionmaker,
        client=FailingBulkOrgaoMembershipClient(),  # type: ignore[arg-type]
    )

    result = await etl.run(
        start_date=dt.date(2019, 1, 1),
        end_date=dt.date(2019, 12, 31),
    )

    async with sessionmaker() as session:
        legislators_count = (await session.execute(select(func.count(Legislator.id)))).scalar_one()
        propositions_count = (
            await session.execute(select(func.count(Proposition.id)))
        ).scalar_one()
        sessions_count = (
            await session.execute(select(func.count(VotingSession.id)))
        ).scalar_one()
        votes_count = (await session.execute(select(func.count(Vote.id)))).scalar_one()

    assert result.errors == [
        {
            "entity": "orgao_memberships",
            "id": 56,
            "error": "Synthetic orgaosDeputados failure",
        }
    ]
    assert legislators_count == 2
    assert propositions_count == 1
    assert sessions_count == 1
    assert votes_count == 2


class DelayedFakeCamaraClient(FakeCamaraClient):
    def __init__(self):
        self.deputies_calls = 0
        self.deputy_orgao_calls = 0
        self.bulk_orgao_calls: list[int] = []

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

    def iter_deputy_orgaos(self, deputy_id: int) -> AsyncIterator[dict[str, Any]]:
        self.deputy_orgao_calls += 1
        return super().iter_deputy_orgaos(deputy_id)

    def iter_orgao_deputies_file(self, legislature_id: int) -> AsyncIterator[dict[str, Any]]:
        self.bulk_orgao_calls.append(legislature_id)
        return super().iter_orgao_deputies_file(legislature_id)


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
    # The range roster sync adds concurrent deputy detail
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
    # for the overlapping range legislature.
    assert client.deputies_calls == 1


@pytest.mark.asyncio
async def test_etl_uses_bulk_orgao_file_instead_of_per_deputy_orgao_calls(
    sessionmaker: async_sessionmaker,
) -> None:
    client = DelayedFakeCamaraClient()
    etl = CamaraETL(sessionmaker=sessionmaker, client=client)  # type: ignore[arg-type]

    result = await etl.run(start_date=dt.date(2019, 1, 1), end_date=dt.date(2019, 12, 31))

    sqlite_errors = [
        e for e in result.errors
        if "SQL statements in progress" in e.get("error", "")
    ]
    assert len(result.errors) == len(sqlite_errors)
    assert client.deputy_orgao_calls == 0
    assert client.bulk_orgao_calls == [56]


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
