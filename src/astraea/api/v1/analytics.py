from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import func, select

from astraea.api.deps import SessionDep
from astraea.api.schemas import UFPropositionAnalytics
from astraea.db.models import Proposition, User, UserVote, UserVoteValue

router = APIRouter()

MINIMUM_GROUP_SIZE = 30


@router.get("/propositions/{proposition_id}/uf", response_model=list[UFPropositionAnalytics])
async def get_proposition_uf_analytics(
    proposition_id: int,
    session: SessionDep,
) -> list[UFPropositionAnalytics]:
    proposition = (
        await session.execute(select(Proposition).where(Proposition.camara_id == proposition_id))
    ).scalar_one_or_none()
    if proposition is None:
        raise HTTPException(status_code=404, detail="Proposition not found")

    rows = (
        await session.execute(
            select(User.uf, UserVote.value, func.count(UserVote.id))
            .join(User, UserVote.user_id == User.id)
            .where(
                UserVote.proposition_id == proposition.id,
                UserVote.active.is_(True),
                User.uf.is_not(None),
            )
            .group_by(User.uf, UserVote.value)
        )
    ).all()

    counts_by_uf: dict[str, dict[UserVoteValue, int]] = {}
    for uf, value, count in rows:
        if uf is None:
            continue
        vote_value = value if isinstance(value, UserVoteValue) else UserVoteValue(value)
        counts_by_uf.setdefault(uf, {UserVoteValue.FOR: 0, UserVoteValue.AGAINST: 0})[
            vote_value
        ] = int(count)

    analytics: list[UFPropositionAnalytics] = []
    for uf, counts in counts_by_uf.items():
        for_count = counts[UserVoteValue.FOR]
        against_count = counts[UserVoteValue.AGAINST]
        total = for_count + against_count
        if total < MINIMUM_GROUP_SIZE:
            continue
        analytics.append(
            UFPropositionAnalytics(
                uf=uf,
                total_users=total,
                for_count=for_count,
                against_count=against_count,
                for_percentage=for_count / total,
                against_percentage=against_count / total,
                minimum_group_size=MINIMUM_GROUP_SIZE,
            )
        )

    return sorted(analytics, key=lambda item: item.uf)
