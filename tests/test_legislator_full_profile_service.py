from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker
from sqlalchemy.orm import selectinload

from astraea.camara import deputy_profiles as deputy_profiles_module
from astraea.camara.deputy_profiles import load_legislator_full_profile
from astraea.config import Settings
from astraea.db.models import (
    Legislator,
    LegislatorOrgao,
    LegislatorTerm,
    Proposition,
    Vote,
    VoteValue,
    VotingSession,
)


class FakeDeputyProfileClient:
    def __init__(
        self,
        *,
        detail: dict[str, Any],
        authored: list[dict[str, Any]],
        expenses: list[dict[str, Any]],
    ) -> None:
        self.detail = detail
        self.authored = authored
        self.expenses = expenses
        self.calls = {"detail": 0, "authored": 0, "expenses": 0}

    async def get_deputy(self, _deputy_id: int) -> dict[str, Any]:
        self.calls["detail"] += 1
        return self.detail

    def iter_propositions(self, _params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        self.calls["authored"] += 1
        return _aiter(self.authored)

    def iter_deputy_expenses(
        self,
        _deputy_id: int,
        _params: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        self.calls["expenses"] += 1
        return _aiter(self.expenses)


class ErroringDeputyProfileClient(FakeDeputyProfileClient):
    def iter_deputy_expenses(
        self,
        _deputy_id: int,
        _params: dict[str, Any],
    ) -> AsyncIterator[dict[str, Any]]:
        self.calls["expenses"] += 1

        async def _raise() -> AsyncIterator[dict[str, Any]]:
            raise RuntimeError("expenses unavailable")
            yield {}

        return _raise()


async def _aiter(items: list[dict[str, Any]]) -> AsyncIterator[dict[str, Any]]:
    for item in items:
        yield item


@pytest.fixture(autouse=True)
def clear_full_profile_cache() -> None:
    deputy_profiles_module._FULL_PROFILE_CACHE.clear()


@pytest.fixture
async def seeded_legislator_profile(sessionmaker: async_sessionmaker) -> Legislator:
    async with sessionmaker() as session:
        legislator = Legislator(
            camara_id=74646,
            name="Aécio Neves",
            current_party="PSDB",
            current_uf="MG",
            current_legislature_id=57,
            civil_name="AÉCIO NEVES DA CUNHA",
            photo_url="https://www.camara.leg.br/internet/deputado/bandep/74646.jpg",
        )
        session.add(legislator)
        await session.flush()
        session.add(
            LegislatorTerm(
                legislator_id=legislator.id,
                legislature_id=57,
                party="PSDB",
                uf="MG",
            )
        )
        session.add(
            LegislatorOrgao(
                legislator_id=legislator.id,
                camara_orgao_id=2018,
                orgao_sigla="CREDN",
                orgao_nome="Comissão de Relações Exteriores e de Defesa Nacional",
                cargo="Titular",
            )
        )
        proposition = Proposition(
            camara_id=2605055,
            type_acronym="PL",
            number=793,
            year=2026,
            ementa="Medida excepcional de proteção social.",
        )
        session.add(proposition)
        await session.flush()
        voting_session = VotingSession(
            camara_id="vs-1",
            proposition_id=proposition.id,
            start_at=dt.datetime(2026, 3, 5, 14, tzinfo=dt.UTC),
            participation_rate=0.8,
        )
        session.add(voting_session)
        await session.flush()
        session.add(
            Vote(
                voting_session_id=voting_session.id,
                legislator_id=legislator.id,
                value=VoteValue.SIM,
                party="PSDB",
                uf="MG",
                legislature_id=57,
                legislator_name="Aécio Neves",
            )
        )
        await session.commit()

        row = (
            await session.execute(
                select(Legislator).where(Legislator.id == legislator.id).options(
                    selectinload(Legislator.terms),
                    selectinload(Legislator.orgaos),
                )
            )
        ).scalar_one()
        return row


@pytest.mark.asyncio
async def test_load_legislator_full_profile_aggregates_live_and_db_data(
    sessionmaker: async_sessionmaker,
    seeded_legislator_profile: Legislator,
) -> None:
    client = FakeDeputyProfileClient(
        detail={
            "nomeCivil": "AÉCIO NEVES DA CUNHA",
            "dataNascimento": "1960-03-10",
            "municipioNascimento": "Belo Horizonte",
            "ufNascimento": "MG",
            "escolaridade": "Superior",
            "redeSocial": ["https://example.com/social"],
            "ultimoStatus": {
                "nome": "Aécio Neves",
                "siglaPartido": "PSDB",
                "siglaUf": "MG",
                "idLegislatura": 57,
                "urlFoto": "https://www.camara.leg.br/internet/deputado/bandep/74646.jpg",
                "situacao": "Exercício",
                "condicaoEleitoral": "Titular",
                "gabinete": {
                    "nome": "20",
                    "predio": "x",
                    "telefone": "3215-5964",
                    "email": "dep.aecioneves@camara.leg.br",
                },
            },
        },
        authored=[
            {
                "id": 2605055,
                "siglaTipo": "PL",
                "numero": 793,
                "ano": 2026,
                "ementa": "Medida excepcional de proteção social.",
                "dataApresentacao": "2026-02-26T12:34:00Z",
            }
        ],
        expenses=[
            {"mes": 3, "tipoDespesa": "PASSAGEM AÉREA", "valorLiquido": 100.0},
            {"mes": 3, "tipoDespesa": "PASSAGEM AÉREA", "valorLiquido": 50.0},
            {"mes": 4, "tipoDespesa": "COMBUSTÍVEIS", "valorLiquido": 75.25},
        ],
    )

    async with sessionmaker() as session:
        row = (
            await session.execute(
                select(Legislator)
                .where(Legislator.id == seeded_legislator_profile.id)
                .options(
                    selectinload(Legislator.terms),
                    selectinload(Legislator.orgaos),
                )
            )
        ).scalar_one()
        profile = await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=Settings(),
            selected_year=2026,
            today=dt.date(2026, 4, 27),
            client=client,
        )

    assert profile.header.name == "Aécio Neves"
    assert profile.header.address == "Gabinete 20 - Ed. Principal - Câmara dos Deputados"
    assert profile.header.mandate_label == "Titular em exercício"
    assert profile.selected_year == 2026
    assert 2026 in profile.available_years
    assert profile.activity.authored_propositions.count == 1
    assert profile.activity.nominal_votes.count == 1
    assert profile.parliamentary_expenses.total_spent == 225.25
    assert profile.parliamentary_expenses.monthly_totals[0].month == 3
    assert profile.parliamentary_expenses.top_categories[0].category == "PASSAGEM AÉREA"


@pytest.mark.asyncio
async def test_load_legislator_full_profile_handles_unavailable_sections_and_invalid_year(
    sessionmaker: async_sessionmaker,
    seeded_legislator_profile: Legislator,
) -> None:
    client = ErroringDeputyProfileClient(
        detail={
            "ultimoStatus": {
                "nome": "Aécio Neves",
                "siglaPartido": "PSDB",
                "siglaUf": "MG",
                "idLegislatura": 57,
            }
        },
        authored=[],
        expenses=[],
    )

    async with sessionmaker() as session:
        row = (
            await session.execute(
                select(Legislator)
                .where(Legislator.id == seeded_legislator_profile.id)
                .options(
                    selectinload(Legislator.terms),
                    selectinload(Legislator.orgaos),
                )
            )
        ).scalar_one()
        profile = await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=Settings(),
            selected_year=2024,
            today=dt.date(2026, 4, 27),
            client=client,
        )
        assert profile.parliamentary_expenses.state == "UNAVAILABLE"
        assert profile.activity.authored_propositions.state == "EMPTY"

        with pytest.raises(ValueError, match="Year 1999 is not available"):
            await load_legislator_full_profile(
                legislator=row,
                session=session,
                settings=Settings(),
                selected_year=1999,
                today=dt.date(2026, 4, 27),
                client=client,
            )


@pytest.mark.asyncio
async def test_load_legislator_full_profile_caches_when_using_owned_client(
    sessionmaker: async_sessionmaker,
    seeded_legislator_profile: Legislator,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client = FakeDeputyProfileClient(
        detail={"ultimoStatus": {"nome": "Aécio Neves", "idLegislatura": 57}},
        authored=[],
        expenses=[],
    )

    @asynccontextmanager
    async def fake_profile_client(_settings: Settings, _client=None):
        yield client

    monkeypatch.setattr(deputy_profiles_module, "_profile_client", fake_profile_client)

    async with sessionmaker() as session:
        row = (
            await session.execute(
                select(Legislator)
                .where(Legislator.id == seeded_legislator_profile.id)
                .options(selectinload(Legislator.terms))
            )
        ).scalar_one()
        first = await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=Settings(),
            selected_year=2026,
        )
        second = await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=Settings(),
            selected_year=2026,
        )

    assert first.selected_year == second.selected_year == 2026
    assert client.calls == {"detail": 1, "authored": 1, "expenses": 1}


@pytest.mark.asyncio
async def test_load_legislator_full_profile_bypasses_cache_for_injected_client(
    sessionmaker: async_sessionmaker,
    seeded_legislator_profile: Legislator,
) -> None:
    client = FakeDeputyProfileClient(
        detail={"ultimoStatus": {"nome": "Aécio Neves", "idLegislatura": 57}},
        authored=[],
        expenses=[],
    )

    async with sessionmaker() as session:
        row = (
            await session.execute(
                select(Legislator)
                .where(Legislator.id == seeded_legislator_profile.id)
                .options(selectinload(Legislator.terms))
            )
        ).scalar_one()
        await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=Settings(),
            selected_year=2026,
            client=client,
        )
        await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=Settings(),
            selected_year=2026,
            client=client,
        )

    assert client.calls == {"detail": 2, "authored": 2, "expenses": 2}
