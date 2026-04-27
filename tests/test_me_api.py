from __future__ import annotations

import datetime as dt

import pytest
from httpx import AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import (
    Legislator,
    Proposition,
    UserVote,
    Vote,
    VoteValue,
    VotingSession,
)

AUTH_HEADERS = {"Authorization": "Bearer user-1"}


@pytest.fixture
async def similarity_seed(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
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
        legislator_c = Legislator(
            camara_id=3,
            name="Deputada C",
            current_party="CCC",
            current_uf="RJ",
            current_legislature_id=56,
        )
        proposition_100 = Proposition(
            camara_id=100,
            type_acronym="PL",
            type_code=139,
            number=10,
            year=2019,
            ementa="Primeira proposicao",
            last_vote_at=dt.datetime(2019, 2, 2, 12, tzinfo=dt.UTC),
        )
        proposition_200 = Proposition(
            camara_id=200,
            type_acronym="PL",
            type_code=139,
            number=20,
            year=2019,
            ementa="Segunda proposicao",
            last_vote_at=dt.datetime(2019, 2, 3, 12, tzinfo=dt.UTC),
        )
        proposition_without_votes = Proposition(
            camara_id=300,
            type_acronym="PL",
            type_code=139,
            number=30,
            year=2019,
            ementa="Sem votacao nominal",
        )
        session.add_all(
            [
                legislator_a,
                legislator_b,
                legislator_c,
                proposition_100,
                proposition_200,
                proposition_without_votes,
            ]
        )
        await session.flush()

        voting_100_a = VotingSession(
            camara_id="100-a",
            proposition_id=proposition_100.id,
            start_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            participation_rate=1.0,
        )
        voting_100_b = VotingSession(
            camara_id="100-b",
            proposition_id=proposition_100.id,
            start_at=dt.datetime(2019, 2, 2, 12, tzinfo=dt.UTC),
            participation_rate=0.5,
        )
        voting_200 = VotingSession(
            camara_id="200-a",
            proposition_id=proposition_200.id,
            start_at=dt.datetime(2019, 2, 3, 12, tzinfo=dt.UTC),
            participation_rate=0.5,
        )
        session.add_all([voting_100_a, voting_100_b, voting_200])
        await session.flush()

        session.add_all(
            [
                Vote(
                    voting_session_id=voting_100_a.id,
                    legislator_id=legislator_a.id,
                    value=VoteValue.SIM,
                    legislator_name="Deputada A",
                ),
                Vote(
                    voting_session_id=voting_100_a.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputado B",
                ),
                Vote(
                    voting_session_id=voting_100_a.id,
                    legislator_id=legislator_c.id,
                    value=VoteValue.SIM,
                    legislator_name="Deputada C",
                ),
                Vote(
                    voting_session_id=voting_100_b.id,
                    legislator_id=legislator_a.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputada A",
                ),
                Vote(
                    voting_session_id=voting_100_b.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputado B",
                ),
                Vote(
                    voting_session_id=voting_100_b.id,
                    legislator_id=legislator_c.id,
                    value=VoteValue.AUSENCIA,
                    legislator_name="Deputada C",
                ),
                Vote(
                    voting_session_id=voting_200.id,
                    legislator_id=legislator_a.id,
                    value=VoteValue.SIM,
                    legislator_name="Deputada A",
                ),
                Vote(
                    voting_session_id=voting_200.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.SIM,
                    legislator_name="Deputado B",
                ),
                Vote(
                    voting_session_id=voting_200.id,
                    legislator_id=legislator_c.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputada C",
                ),
            ]
        )
        await session.commit()


@pytest.mark.asyncio
async def test_authenticated_profile_requires_bearer(api_client: AsyncClient) -> None:
    response = await api_client.get("/api/v1/me")

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_user_profile_and_vote_upsert(
    api_client: AsyncClient,
    similarity_seed: None,
    sessionmaker: async_sessionmaker,
) -> None:
    profile = await api_client.put("/api/v1/me", headers=AUTH_HEADERS, json={"uf": "sp"})
    assert profile.status_code == 200
    assert profile.json()["uf"] == "SP"

    first_vote = await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 2.0},
    )
    second_vote = await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "AGAINST"},
    )
    assert first_vote.status_code == 200
    assert first_vote.json()["weight"] == 2.0
    assert first_vote.json()["proposition"]["current_user_vote"]["value"] == "FOR"
    assert second_vote.status_code == 200
    assert second_vote.json()["value"] == "AGAINST"
    assert second_vote.json()["weight"] == 2.0
    assert second_vote.json()["proposition"]["current_user_vote"]["value"] == "AGAINST"

    listed = await api_client.get("/api/v1/me/votes", headers=AUTH_HEADERS)
    assert listed.status_code == 200
    assert listed.json()["total"] == 1
    assert listed.json()["items"][0]["value"] == "AGAINST"
    assert listed.json()["items"][0]["weight"] == 2.0
    assert listed.json()["items"][0]["proposition"]["has_nominal_voting_sessions"] is True

    async with sessionmaker() as session:
        vote_count = int(
            (
                await session.execute(
                    select(func.count()).select_from(
                        select(UserVote).where(UserVote.value == "AGAINST").subquery()
                    )
                )
            ).scalar_one()
        )
        proposition = (
            await session.execute(select(Proposition).where(Proposition.camara_id == 100))
        ).scalar_one()
    assert vote_count == 1
    assert proposition.interaction_count == 1


@pytest.mark.asyncio
async def test_user_vote_rejects_proposition_without_nominal_sessions(
    api_client: AsyncClient,
    similarity_seed: None,
) -> None:
    response = await api_client.put(
        "/api/v1/me/votes/300",
        headers=AUTH_HEADERS,
        json={"value": "FOR"},
    )

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_public_proposition_responses_include_optional_current_user_vote(
    api_client: AsyncClient,
    similarity_seed: None,
) -> None:
    await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 2.0},
    )

    list_response = await api_client.get("/api/v1/propositions", headers=AUTH_HEADERS)
    detail_response = await api_client.get("/api/v1/propositions/100", headers=AUTH_HEADERS)

    assert list_response.status_code == 200
    assert detail_response.status_code == 200
    voted_item = next(item for item in list_response.json()["items"] if item["id"] == 100)
    assert voted_item["current_user_vote"]["value"] == "FOR"
    assert detail_response.json()["current_user_vote"]["weight"] == 2.0


@pytest.mark.asyncio
async def test_user_vote_rejects_unsupported_weight(
    api_client: AsyncClient,
    similarity_seed: None,
) -> None:
    response = await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 1.5},
    )

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_similarity_requires_uf_for_state_matching(
    api_client: AsyncClient,
    similarity_seed: None,
) -> None:
    response = await api_client.get("/api/v1/me/similarity", headers=AUTH_HEADERS)

    assert response.status_code == 400


@pytest.mark.asyncio
async def test_similarity_ranking_state_and_nationwide(
    api_client: AsyncClient,
    similarity_seed: None,
) -> None:
    await api_client.put("/api/v1/me", headers=AUTH_HEADERS, json={"uf": "SP"})
    await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR"},
    )
    await api_client.put(
        "/api/v1/me/votes/200",
        headers=AUTH_HEADERS,
        json={"value": "FOR"},
    )

    state_response = await api_client.get("/api/v1/me/similarity", headers=AUTH_HEADERS)
    assert state_response.status_code == 200
    state_body = state_response.json()
    assert state_body["total"] == 2
    assert [row["legislator"]["id"] for row in state_body["items"]] == [1, 2]
    assert state_body["items"][0]["raw_score"] == pytest.approx(0.75)
    assert state_body["items"][0]["smoothed_score"] == pytest.approx(0.57)
    assert state_body["items"][0]["overlap_count"] == 2
    assert state_body["items"][0]["effective_sample_size"] == 2.0
    assert state_body["items"][0]["scope"] == "STATE"

    nationwide_response = await api_client.get(
        "/api/v1/me/similarity",
        headers=AUTH_HEADERS,
        params={"nationwide": "true"},
    )
    assert nationwide_response.status_code == 200
    nationwide_body = nationwide_response.json()
    assert nationwide_body["total"] == 3
    assert {row["legislator"]["id"] for row in nationwide_body["items"]} == {1, 2, 3}
    assert all(row["scope"] == "NATIONWIDE" for row in nationwide_body["items"])


@pytest.mark.asyncio
async def test_similarity_ignores_legacy_proposition_weights_without_themes(
    api_client: AsyncClient,
    similarity_seed: None,
) -> None:
    await api_client.put("/api/v1/me", headers=AUTH_HEADERS, json={"uf": "SP"})
    await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 2.0},
    )
    await api_client.put(
        "/api/v1/me/votes/200",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 0.5},
    )

    response = await api_client.get("/api/v1/me/similarity", headers=AUTH_HEADERS)

    assert response.status_code == 200
    body = response.json()
    top_match = body["items"][0]
    assert top_match["legislator"]["id"] == 1
    assert top_match["raw_score"] == pytest.approx(0.75)
    assert top_match["effective_sample_size"] == pytest.approx(2.0)
    assert top_match["smoothed_score"] == pytest.approx(0.57)
