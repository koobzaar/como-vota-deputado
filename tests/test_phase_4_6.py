from __future__ import annotations

import datetime as dt

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import (
    Legislator,
    Proposition,
    PropositionTheme,
    Theme,
    User,
    UserVote,
    UserVoteValue,
    Vote,
    VoteValue,
    VotingSession,
)

USER_HEADERS = {"Authorization": "Bearer user-phase-4"}
OFFICIAL_HEADERS = {"Authorization": "Bearer official:1"}


@pytest.fixture
async def themed_seed(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
        economia = Theme(
            slug="economia",
            name="Economia",
            description="Economic policy",
            is_active=True,
        )
        educacao = Theme(
            slug="educacao",
            name="Educacao",
            description="Education policy",
            is_active=True,
        )
        legislator_a = Legislator(
            camara_id=1,
            name="Deputada A",
            current_party="AAA",
            current_uf="SP",
            current_legislature_id=56,
        )
        legislator_b = Legislator(
            camara_id=2,
            name="Deputado B",
            current_party="BBB",
            current_uf="SP",
            current_legislature_id=56,
        )
        proposition_100 = Proposition(
            camara_id=100,
            type_acronym="PL",
            type_code=139,
            number=10,
            year=2019,
            ementa="Tema economia",
            last_vote_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            raw_payload={"descricaoTipo": "Projeto de Lei"},
        )
        proposition_200 = Proposition(
            camara_id=200,
            type_acronym="PL",
            type_code=139,
            number=20,
            year=2019,
            ementa="Tema educacao",
            last_vote_at=dt.datetime(2019, 2, 2, 12, tzinfo=dt.UTC),
            raw_payload={"descricaoTipo": "Projeto de Lei"},
        )
        session.add_all(
            [economia, educacao, legislator_a, legislator_b, proposition_100, proposition_200]
        )
        await session.flush()
        session.add_all(
            [
                PropositionTheme(proposition_id=proposition_100.id, theme_id=economia.id),
                PropositionTheme(proposition_id=proposition_200.id, theme_id=educacao.id),
            ]
        )
        voting_100 = VotingSession(
            camara_id="100-a",
            proposition_id=proposition_100.id,
            start_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            participation_rate=1.0,
        )
        voting_200 = VotingSession(
            camara_id="200-a",
            proposition_id=proposition_200.id,
            start_at=dt.datetime(2019, 2, 2, 12, tzinfo=dt.UTC),
            participation_rate=1.0,
        )
        session.add_all([voting_100, voting_200])
        await session.flush()
        session.add_all(
            [
                Vote(
                    voting_session_id=voting_100.id,
                    legislator_id=legislator_a.id,
                    value=VoteValue.SIM,
                    legislator_name="Deputada A",
                ),
                Vote(
                    voting_session_id=voting_200.id,
                    legislator_id=legislator_a.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputada A",
                ),
                Vote(
                    voting_session_id=voting_100.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputado B",
                ),
                Vote(
                    voting_session_id=voting_200.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.SIM,
                    legislator_name="Deputado B",
                ),
            ]
        )
        await session.commit()


@pytest.fixture
async def analytics_seed(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
        proposition = Proposition(
            camara_id=300,
            type_acronym="PL",
            type_code=139,
            number=30,
            year=2019,
            ementa="Analytics proposition",
        )
        session.add(proposition)
        await session.flush()

        for index in range(30):
            user = User(auth_subject=f"sp-{index}", uf="SP")
            session.add(user)
            await session.flush()
            session.add(
                UserVote(
                    user_id=user.id,
                    proposition_id=proposition.id,
                    value=UserVoteValue.FOR if index < 20 else UserVoteValue.AGAINST,
                )
            )
        for index in range(29):
            user = User(auth_subject=f"rj-{index}", uf="RJ")
            session.add(user)
            await session.flush()
            session.add(
                UserVote(
                    user_id=user.id,
                    proposition_id=proposition.id,
                    value=UserVoteValue.FOR,
                )
            )
        await session.commit()


@pytest.mark.asyncio
async def test_theme_endpoints_and_proposition_filter(
    api_client: AsyncClient,
    themed_seed: None,
) -> None:
    themes = await api_client.get("/api/v1/themes")
    assert themes.status_code == 200
    assert {item["slug"] for item in themes.json()} == {"economia", "educacao"}

    detail = await api_client.get("/api/v1/themes/economia")
    assert detail.status_code == 200
    assert detail.json()["name"] == "Economia"

    propositions = await api_client.get("/api/v1/propositions", params={"theme": "economia"})
    assert propositions.status_code == 200
    assert propositions.json()["total"] == 1
    assert propositions.json()["items"][0]["id"] == 100
    assert propositions.json()["items"][0]["themes"][0]["slug"] == "economia"

    proposition_detail = await api_client.get("/api/v1/propositions/200")
    assert proposition_detail.status_code == 200
    assert proposition_detail.json()["themes"][0]["slug"] == "educacao"
    assert proposition_detail.json()["has_nominal_voting_sessions"] is True


@pytest.mark.asyncio
async def test_theme_weights_replace_proposition_weights_in_similarity(
    api_client: AsyncClient,
    themed_seed: None,
) -> None:
    await api_client.put("/api/v1/me", headers=USER_HEADERS, json={"uf": "SP"})
    await api_client.put(
        "/api/v1/me/votes/100",
        headers=USER_HEADERS,
        json={"value": "FOR", "weight": 0.5},
    )
    await api_client.put(
        "/api/v1/me/votes/200",
        headers=USER_HEADERS,
        json={"value": "FOR", "weight": 0.5},
    )
    economy_weight = await api_client.put(
        "/api/v1/me/theme-weights/economia",
        headers=USER_HEADERS,
        json={"weight": 2.0},
    )
    education_weight = await api_client.put(
        "/api/v1/me/theme-weights/educacao",
        headers=USER_HEADERS,
        json={"weight": 0.5},
    )
    invalid_weight = await api_client.put(
        "/api/v1/me/theme-weights/economia",
        headers=USER_HEADERS,
        json={"weight": 1.5},
    )

    assert economy_weight.status_code == 200
    assert education_weight.status_code == 200
    assert invalid_weight.status_code == 422

    weights = await api_client.get("/api/v1/me/theme-weights", headers=USER_HEADERS)
    assert weights.status_code == 200
    assert {item["theme"]["slug"]: item["weight"] for item in weights.json()} == {
        "economia": 2.0,
        "educacao": 0.5,
    }

    response = await api_client.get("/api/v1/me/similarity", headers=USER_HEADERS)
    assert response.status_code == 200
    top_match = response.json()["items"][0]
    assert top_match["legislator"]["id"] == 1
    assert top_match["raw_score"] == pytest.approx(0.8)
    assert top_match["effective_sample_size"] == pytest.approx(2.5)
    assert top_match["weighting_mode"] == "THEME"


@pytest.mark.asyncio
async def test_verified_legislator_justifications_are_public(
    api_client: AsyncClient,
    themed_seed: None,
) -> None:
    missing_auth = await api_client.put(
        "/api/v1/legislators/me/votes/100-a/justification",
        json={"source_url": "https://example.com/source", "text": "Official explanation"},
    )
    assert missing_auth.status_code == 401

    profile = await api_client.get("/api/v1/legislators/me", headers=OFFICIAL_HEADERS)
    assert profile.status_code == 200
    assert profile.json()["legislator"]["id"] == 1
    assert profile.json()["status"] == "APPROVED"

    created = await api_client.put(
        "/api/v1/legislators/me/votes/100-a/justification",
        headers=OFFICIAL_HEADERS,
        json={"source_url": "https://example.com/source", "text": "Official explanation"},
    )
    assert created.status_code == 200
    assert created.json()["source_url"].startswith("https://example.com/source")

    session_detail = await api_client.get("/api/v1/voting-sessions/100-a")
    vote = next(item for item in session_detail.json()["votes"] if item["legislator_id"] == 1)
    assert vote["justification"]["text"] == "Official explanation"

    legislator_detail = await api_client.get("/api/v1/legislators/1")
    profile_vote = next(
        item for item in legislator_detail.json()["votes"] if item["voting_session_id"] == "100-a"
    )
    assert profile_vote["justification"]["text"] == "Official explanation"

    deleted = await api_client.delete(
        "/api/v1/legislators/me/votes/100-a/justification",
        headers=OFFICIAL_HEADERS,
    )
    assert deleted.status_code == 204

    session_after_delete = await api_client.get("/api/v1/voting-sessions/100-a")
    vote_after_delete = next(
        item for item in session_after_delete.json()["votes"] if item["legislator_id"] == 1
    )
    assert vote_after_delete["justification"] is None


@pytest.mark.asyncio
async def test_uf_analytics_uses_k_anonymity_threshold(
    api_client: AsyncClient,
    analytics_seed: None,
) -> None:
    response = await api_client.get("/api/v1/analytics/propositions/300/uf")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["uf"] == "SP"
    assert body[0]["total_users"] == 30
    assert body[0]["for_count"] == 20
    assert body[0]["against_count"] == 10
    assert body[0]["for_percentage"] == pytest.approx(20 / 30)
    assert body[0]["against_percentage"] == pytest.approx(10 / 30)
    assert body[0]["minimum_group_size"] == 30
