from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from astraea.api.deps import SessionDep
from astraea.api.schemas import (
    PropositionSummary,
    ThemeSummary,
    VoteJustificationRead,
    VoteRead,
    VotingSessionDetail,
)
from astraea.db.models import Proposition, PropositionTheme, Vote, VotingSession

router = APIRouter()


@router.get("/{voting_session_id}", response_model=VotingSessionDetail)
async def get_voting_session(
    voting_session_id: str,
    session: SessionDep,
) -> VotingSessionDetail:
    row = (
        await session.execute(
            select(VotingSession)
            .where(VotingSession.camara_id == voting_session_id)
            .options(
                selectinload(VotingSession.proposition)
                .selectinload(Proposition.theme_links)
                .selectinload(PropositionTheme.theme),
                selectinload(VotingSession.votes).selectinload(Vote.legislator),
                selectinload(VotingSession.votes).selectinload(Vote.justification),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Voting session not found")

    votes = sorted(row.votes, key=lambda vote: (vote.uf or "", vote.legislator_name or ""))
    proposition = row.proposition
    proposition_themes = [
        ThemeSummary(
            slug=link.theme.slug,
            name=link.theme.name,
            description=link.theme.description,
        )
        for link in sorted(proposition.theme_links, key=lambda item: item.theme.name)
        if link.theme.is_active
    ]
    return VotingSessionDetail(
        id=row.camara_id,
        start_at=row.start_at,
        end_at=row.end_at,
        description=row.description,
        result=row.result,
        participation_rate=row.participation_rate,
        proposition=PropositionSummary(
            id=proposition.camara_id,
            type_acronym=proposition.type_acronym,
            type_code=proposition.type_code,
            number=proposition.number,
            year=proposition.year,
            ementa=proposition.ementa,
            chamber_url=proposition.chamber_url,
            last_vote_at=proposition.last_vote_at,
            interaction_count=proposition.interaction_count,
            themes=proposition_themes,
        ),
        votes=[
            VoteRead(
                legislator_id=vote.legislator.camara_id,
                legislator_name=vote.legislator_name or vote.legislator.name,
                party=vote.party,
                uf=vote.uf,
                legislature_id=vote.legislature_id,
                value=vote.value,
                justification=(
                    VoteJustificationRead(
                        source_url=vote.justification.source_url,
                        text=vote.justification.text,
                        updated_at=vote.justification.updated_at,
                    )
                    if vote.justification is not None
                    else None
                ),
            )
            for vote in votes
        ],
    )
