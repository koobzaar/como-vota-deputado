from __future__ import annotations

import datetime as dt

import pytest
from httpx import AsyncClient
from sqlalchemy import select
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
async def soft_delete_seed(sessionmaker: async_sessionmaker) -> None:
    async with sessionmaker() as session:
        legislator = Legislator(
            camara_id=1,
            name="Deputada A",
            current_party="AAA",
            current_uf="SP",
            current_legislature_id=56,
        )
        proposition = Proposition(
            camara_id=100,
            type_acronym="PL",
            type_code=139,
            number=10,
            year=2019,
            ementa="Primeira proposicao",
            last_vote_at=dt.datetime(2019, 2, 2, 12, tzinfo=dt.UTC),
        )
        session.add_all([legislator, proposition])
        await session.flush()

        voting_session = VotingSession(
            camara_id="100-a",
            proposition_id=proposition.id,
            start_at=dt.datetime(2019, 2, 1, 12, tzinfo=dt.UTC),
            participation_rate=1.0,
        )
        session.add(voting_session)
        await session.flush()
        session.add(
            Vote(
                voting_session_id=voting_session.id,
                legislator_id=legislator.id,
                value=VoteValue.SIM,
                legislator_name="Deputada A",
            )
        )
        await session.commit()


@pytest.mark.asyncio
async def test_user_vote_soft_delete_marks_row_inactive_and_hides_it_everywhere(
    api_client: AsyncClient,
    sessionmaker: async_sessionmaker,
    soft_delete_seed: None,
) -> None:
    create_response = await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 2.0},
    )
    assert create_response.status_code == 200

    delete_response = await api_client.delete("/api/v1/me/votes/100", headers=AUTH_HEADERS)
    assert delete_response.status_code == 204

    votes_response = await api_client.get("/api/v1/me/votes", headers=AUTH_HEADERS)
    assert votes_response.status_code == 200
    assert votes_response.json()["items"] == []
    assert votes_response.json()["total"] == 0

    propositions_response = await api_client.get("/api/v1/propositions", headers=AUTH_HEADERS)
    assert propositions_response.status_code == 200
    assert propositions_response.json()["items"][0]["current_user_vote"] is None
    assert propositions_response.json()["items"][0]["interaction_count"] == 0

    detail_response = await api_client.get("/api/v1/propositions/100", headers=AUTH_HEADERS)
    assert detail_response.status_code == 200
    assert detail_response.json()["current_user_vote"] is None
    assert detail_response.json()["interaction_count"] == 0

    async with sessionmaker() as session:
        user_vote = (await session.execute(select(UserVote))).scalar_one()
        proposition = (
            await session.execute(select(Proposition).where(Proposition.camara_id == 100))
        ).scalar_one()
    assert user_vote.active is False
    assert proposition.interaction_count == 0


@pytest.mark.asyncio
async def test_user_vote_soft_delete_is_idempotent_for_missing_or_inactive_votes(
    api_client: AsyncClient,
    soft_delete_seed: None,
) -> None:
    missing_vote_response = await api_client.delete("/api/v1/me/votes/100", headers=AUTH_HEADERS)
    assert missing_vote_response.status_code == 204

    await api_client.put("/api/v1/me/votes/100", headers=AUTH_HEADERS, json={"value": "FOR"})

    first_delete = await api_client.delete("/api/v1/me/votes/100", headers=AUTH_HEADERS)
    second_delete = await api_client.delete("/api/v1/me/votes/100", headers=AUTH_HEADERS)

    assert first_delete.status_code == 204
    assert second_delete.status_code == 204


@pytest.mark.asyncio
async def test_user_vote_soft_delete_returns_404_for_unknown_proposition(
    api_client: AsyncClient,
) -> None:
    response = await api_client.delete("/api/v1/me/votes/999999", headers=AUTH_HEADERS)

    assert response.status_code == 404
    assert response.json()["detail"] == "Proposition not found"


@pytest.mark.asyncio
async def test_user_vote_reactivation_reuses_same_row_and_restores_interaction_count(
    api_client: AsyncClient,
    sessionmaker: async_sessionmaker,
    soft_delete_seed: None,
) -> None:
    await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "FOR", "weight": 2.0},
    )

    async with sessionmaker() as session:
        original_vote = (await session.execute(select(UserVote))).scalar_one()
        original_vote_id = original_vote.id

    delete_response = await api_client.delete("/api/v1/me/votes/100", headers=AUTH_HEADERS)
    restore_response = await api_client.put(
        "/api/v1/me/votes/100",
        headers=AUTH_HEADERS,
        json={"value": "AGAINST", "weight": 0.5},
    )

    assert delete_response.status_code == 204
    assert restore_response.status_code == 200
    assert restore_response.json()["value"] == "AGAINST"
    assert restore_response.json()["weight"] == 0.5
    assert restore_response.json()["proposition"]["interaction_count"] == 1

    async with sessionmaker() as session:
        restored_vote = (await session.execute(select(UserVote))).scalar_one()
        proposition = (
            await session.execute(select(Proposition).where(Proposition.camara_id == 100))
        ).scalar_one()
    assert restored_vote.id == original_vote_id
    assert restored_vote.active is True
    assert proposition.interaction_count == 1
