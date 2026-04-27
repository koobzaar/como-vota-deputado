from __future__ import annotations

from astraea.api.schemas import (
    CurrentUserVoteSummary,
    LatestNominalSessionSummary,
    PropositionSummary,
    ThemeSummary,
    VoteValueTotals,
)
from astraea.db.models import Proposition, UserVote, VoteValue


def proposition_theme_summaries(row: Proposition) -> list[ThemeSummary]:
    return [
        ThemeSummary(
            slug=link.theme.slug,
            name=link.theme.name,
            description=link.theme.description,
        )
        for link in sorted(row.theme_links, key=lambda item: item.theme.name)
        if link.theme.is_active
    ]


def current_user_vote_summary(row: UserVote | None) -> CurrentUserVoteSummary | None:
    if row is None or not row.active:
        return None
    return CurrentUserVoteSummary(value=row.value, weight=row.weight, updated_at=row.updated_at)


def latest_nominal_session(row: Proposition) -> LatestNominalSessionSummary | None:
    if not row.voting_sessions:
        return None

    session = max(
        row.voting_sessions,
        key=lambda item: item.start_at or item.created_at,
    )
    totals = {
        VoteValue.SIM: 0,
        VoteValue.NAO: 0,
        VoteValue.ABSTENCAO: 0,
        VoteValue.AUSENCIA: 0,
    }
    for vote in session.votes:
        totals[vote.value] += 1

    return LatestNominalSessionSummary(
        id=session.camara_id,
        start_at=session.start_at,
        end_at=session.end_at,
        description=session.description,
        result=session.result,
        participation_rate=session.participation_rate,
        vote_totals=VoteValueTotals(
            sim=totals[VoteValue.SIM],
            nao=totals[VoteValue.NAO],
            abstencao=totals[VoteValue.ABSTENCAO],
            ausencia=totals[VoteValue.AUSENCIA],
            total=sum(totals.values()),
        ),
    )


def proposition_summary(
    row: Proposition,
    *,
    current_user_vote: UserVote | None = None,
) -> PropositionSummary:
    return PropositionSummary(
        id=row.camara_id,
        type_acronym=row.type_acronym,
        type_code=row.type_code,
        number=row.number,
        year=row.year,
        ementa=row.ementa,
        chamber_url=row.chamber_url,
        last_vote_at=row.last_vote_at,
        interaction_count=row.interaction_count,
        themes=proposition_theme_summaries(row),
        has_nominal_voting_sessions=bool(row.voting_sessions),
        nominal_voting_sessions_count=len(row.voting_sessions),
        latest_nominal_session=latest_nominal_session(row),
        current_user_vote=current_user_vote_summary(current_user_vote),
    )
