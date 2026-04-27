from __future__ import annotations

import datetime as dt

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker

from astraea.db.models import (
    Legislator,
    Proposition,
    User,
    UserVote,
    UserVoteValue,
    Vote,
    VoteValue,
    VotingSession,
)

AUTH_HEADERS = {"Authorization": "Bearer user-1"}


@pytest.fixture
async def similarity_soft_delete_seed(sessionmaker: async_sessionmaker) -> None:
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
        session.add_all([legislator_a, legislator_b, proposition_100, proposition_200])
        await session.flush()

        voting_100 = VotingSession(
            camara_id="100-a",
            proposition_id=proposition_100.id,
            start_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            participation_rate=1.0,
        )
        voting_200 = VotingSession(
            camara_id="200-a",
            proposition_id=proposition_200.id,
            start_at=dt.datetime(2019, 2, 3, 12, tzinfo=dt.UTC),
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
                    voting_session_id=voting_100.id,
                    legislator_id=legislator_b.id,
                    value=VoteValue.NAO,
                    legislator_name="Deputado B",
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
            ]
        )
        await session.commit()


@pytest.fixture
async def analytics_soft_delete_seed(sessionmaker: async_sessionmaker) -> None:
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
            user = User(auth_subject=f"sp-active-{index}", uf="SP")
            session.add(user)
            await session.flush()
            session.add(
                UserVote(
                    user_id=user.id,
                    proposition_id=proposition.id,
                    value=UserVoteValue.FOR,
                )
            )

        inactive_user = User(auth_subject="sp-inactive", uf="SP")
        session.add(inactive_user)
        await session.flush()
        session.add(
            UserVote(
                user_id=inactive_user.id,
                proposition_id=proposition.id,
                value=UserVoteValue.AGAINST,
                active=False,
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_inactive_votes_do_not_contribute_to_similarity(
    api_client: AsyncClient,
    similarity_soft_delete_seed: None,
) -> None:
    await api_client.put("/api/v1/me", headers=AUTH_HEADERS, json={"uf": "SP"})
    await api_client.put("/api/v1/me/votes/100", headers=AUTH_HEADERS, json={"value": "FOR"})
    await api_client.put("/api/v1/me/votes/200", headers=AUTH_HEADERS, json={"value": "FOR"})

    delete_response = await api_client.delete("/api/v1/me/votes/200", headers=AUTH_HEADERS)
    similarity_response = await api_client.get("/api/v1/me/similarity", headers=AUTH_HEADERS)

    assert delete_response.status_code == 204
    assert similarity_response.status_code == 200
    body = similarity_response.json()
    assert body["total"] == 2
    assert all(item["overlap_count"] == 1 for item in body["items"])
    assert all(item["effective_sample_size"] == pytest.approx(1.0) for item in body["items"])


@pytest.mark.asyncio
async def test_inactive_votes_do_not_contribute_to_uf_analytics(
    api_client: AsyncClient,
    analytics_soft_delete_seed: None,
) -> None:
    response = await api_client.get("/api/v1/analytics/propositions/300/uf")

    assert response.status_code == 200
    assert response.json() == [
        {
            "uf": "SP",
            "total_users": 30,
            "for_count": 30,
            "against_count": 0,
            "for_percentage": 1.0,
            "against_percentage": 0.0,
            "minimum_group_size": 30,
        }
    ]
