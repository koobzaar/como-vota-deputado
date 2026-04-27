import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import Legislator


@pytest.fixture
async def seeded_legislator(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
        session.add(
            Legislator(
                camara_id=74646,
                name="Aécio Neves",
                current_party="PSDB",
                current_uf="MG",
                current_legislature_id=57,
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_legislator_full_profile_endpoint_returns_slim_payload(
    api_client: AsyncClient,
    seeded_legislator: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from astraea.api.schemas import (
        CountMetricRead,
        LegislatorActivityRead,
        LegislatorExpenseSummaryRead,
        LegislatorFullProfile,
        LegislatorProfileHeaderRead,
        SectionState,
    )
    from astraea.api.v1 import legislators as legislators_module

    async def fake_loader(**_kwargs) -> LegislatorFullProfile:
        return LegislatorFullProfile(
            header=LegislatorProfileHeaderRead(
                id=74646,
                name="Aécio Neves",
                official_page_url="https://www.camara.leg.br/deputados/74646",
                legislature_period="2023 - 2027",
            ),
            available_years=[2023, 2024, 2025, 2026],
            selected_year=2026,
            activity=LegislatorActivityRead(
                authored_propositions=CountMetricRead(state=SectionState.AVAILABLE, count=4),
                nominal_votes=CountMetricRead(state=SectionState.AVAILABLE, count=70),
            ),
            parliamentary_expenses=LegislatorExpenseSummaryRead(state=SectionState.EMPTY),
        )

    monkeypatch.setattr(legislators_module, "load_legislator_full_profile", fake_loader)

    response = await api_client.get("/api/v1/legislators/74646/full-profile", params={"year": 2026})
    assert response.status_code == 200
    body = response.json()
    assert body["header"]["name"] == "Aécio Neves"
    assert body["selected_year"] == 2026
    assert body["activity"]["nominal_votes"]["count"] == 70
    assert "memberships" not in body
    assert "history" not in body
    assert "cabinet_budget" not in body


@pytest.mark.asyncio
async def test_legislator_full_profile_endpoint_returns_404_for_unknown_legislator(
    api_client: AsyncClient,
) -> None:
    response = await api_client.get("/api/v1/legislators/999/full-profile")
    assert response.status_code == 404
    assert response.json()["detail"] == "Legislator not found"


@pytest.mark.asyncio
async def test_legislator_full_profile_endpoint_surfaces_invalid_year(
    api_client: AsyncClient,
    seeded_legislator: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from astraea.api.v1 import legislators as legislators_module

    async def fake_loader(**_kwargs):
        raise ValueError("Year 1999 is not available for legislator 74646")

    monkeypatch.setattr(legislators_module, "load_legislator_full_profile", fake_loader)

    response = await api_client.get("/api/v1/legislators/74646/full-profile", params={"year": 1999})
    assert response.status_code == 404
    assert "Year 1999 is not available" in response.json()["detail"]
