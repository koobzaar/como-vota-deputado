from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request, Response
from sqlalchemy import Select, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from astraea.api.deps import CurrentUserDep, SessionDep
from astraea.api.proposition_data import proposition_summary
from astraea.api.schemas import (
    Page,
    SimilarityResult,
    SimilarityScope,
    ThemeSummary,
    ThemeWeightRead,
    ThemeWeightWrite,
    UserProfileRead,
    UserProfileUpdate,
    UserVoteRead,
    UserVoteWrite,
)
from astraea.db.models import (
    Legislator,
    Proposition,
    PropositionTheme,
    Theme,
    User,
    UserThemeWeight,
    UserVote,
    Vote,
    VotingSession,
)
from astraea.similarity import accordance, score_from_proposition_accordances

router = APIRouter()

BRAZILIAN_UFS = {
    "AC",
    "AL",
    "AP",
    "AM",
    "BA",
    "CE",
    "DF",
    "ES",
    "GO",
    "MA",
    "MT",
    "MS",
    "MG",
    "PA",
    "PB",
    "PR",
    "PE",
    "PI",
    "RJ",
    "RN",
    "RS",
    "RO",
    "RR",
    "SC",
    "SP",
    "SE",
    "TO",
}


def _normalize_uf(value: str) -> str:
    uf = value.strip().upper()
    if uf not in BRAZILIAN_UFS:
        raise HTTPException(status_code=422, detail="Invalid Brazilian UF")
    return uf


def _profile(row: User) -> UserProfileRead:
    return UserProfileRead(
        id=row.id,
        uf=row.uf,
        first_login_at=row.first_login_at,
    )


def _legislator_summary(row: Legislator) -> dict[str, object]:
    return {
        "id": row.camara_id,
        "name": row.name,
        "party": row.current_party,
        "uf": row.current_uf,
        "legislature_id": row.current_legislature_id,
        "photo_url": row.photo_url,
    }


def _theme_weight_read(row: UserThemeWeight) -> ThemeWeightRead:
    return ThemeWeightRead(
        theme=ThemeSummary(
            slug=row.theme.slug,
            name=row.theme.name,
            description=row.theme.description,
        ),
        weight=row.weight,
        updated_at=row.updated_at,
    )


async def _count(session: AsyncSession, stmt: Select[tuple[UserVote]]) -> int:
    result = await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))
    return int(result.scalar_one())


@router.get("", response_model=UserProfileRead)
async def get_me(current_user: CurrentUserDep) -> UserProfileRead:
    return _profile(current_user)


@router.put("", response_model=UserProfileRead)
async def update_me(
    payload: UserProfileUpdate,
    current_user: CurrentUserDep,
    session: SessionDep,
) -> UserProfileRead:
    current_user.uf = _normalize_uf(payload.uf)
    await session.commit()
    await session.refresh(current_user)
    return _profile(current_user)


@router.put("/votes/{proposition_id}", response_model=UserVoteRead)
async def upsert_user_vote(
    proposition_id: int,
    payload: UserVoteWrite,
    current_user: CurrentUserDep,
    session: SessionDep,
) -> UserVoteRead:
    proposition = (
        await session.execute(
            select(Proposition)
            .where(Proposition.camara_id == proposition_id)
            .options(
                selectinload(Proposition.voting_sessions),
                selectinload(Proposition.voting_sessions).selectinload(VotingSession.votes),
                selectinload(Proposition.theme_links).selectinload(PropositionTheme.theme),
            )
        )
    ).scalar_one_or_none()
    if proposition is None:
        raise HTTPException(status_code=404, detail="Proposition not found")
    if not proposition.voting_sessions:
        raise HTTPException(status_code=400, detail="Proposition has no nominal voting sessions")

    user_vote = (
        await session.execute(
            select(UserVote).where(
                UserVote.user_id == current_user.id,
                UserVote.proposition_id == proposition.id,
            )
        )
    ).scalar_one_or_none()

    if user_vote is None:
        user_vote = UserVote(
            user_id=current_user.id,
            proposition_id=proposition.id,
            value=payload.value,
            weight=payload.weight if payload.weight is not None else 1.0,
        )
        proposition.interaction_count += 1
        session.add(user_vote)
    else:
        if not user_vote.active:
            user_vote.active = True
            proposition.interaction_count += 1
        user_vote.value = payload.value
        if payload.weight is not None:
            user_vote.weight = payload.weight

    await session.commit()
    await session.refresh(user_vote)
    return UserVoteRead(
        proposition=proposition_summary(proposition, current_user_vote=user_vote),
        value=user_vote.value,
        weight=user_vote.weight,
        updated_at=user_vote.updated_at,
    )


@router.delete("/votes/{proposition_id}", status_code=204)
async def delete_user_vote(
    proposition_id: int,
    current_user: CurrentUserDep,
    session: SessionDep,
) -> Response:
    proposition = (
        await session.execute(select(Proposition).where(Proposition.camara_id == proposition_id))
    ).scalar_one_or_none()
    if proposition is None:
        raise HTTPException(status_code=404, detail="Proposition not found")

    user_vote = (
        await session.execute(
            select(UserVote).where(
                UserVote.user_id == current_user.id,
                UserVote.proposition_id == proposition.id,
            )
        )
    ).scalar_one_or_none()
    if user_vote is None or not user_vote.active:
        return Response(status_code=204)

    user_vote.active = False
    proposition.interaction_count = max(0, proposition.interaction_count - 1)
    await session.commit()
    return Response(status_code=204)


@router.get("/votes", response_model=Page[UserVoteRead])
async def list_user_votes(
    current_user: CurrentUserDep,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> Page[UserVoteRead]:
    stmt = (
        select(UserVote)
        .where(UserVote.user_id == current_user.id, UserVote.active.is_(True))
        .options(
            selectinload(UserVote.proposition)
            .selectinload(Proposition.voting_sessions)
            .selectinload(VotingSession.votes),
        )
        .options(
            selectinload(UserVote.proposition)
            .selectinload(Proposition.theme_links)
            .selectinload(PropositionTheme.theme)
        )
        .order_by(UserVote.updated_at.desc(), UserVote.id.desc())
    )
    total = await _count(session, stmt)
    rows = (
        await session.execute(stmt.offset((page - 1) * size).limit(size))
    ).scalars().all()
    return Page(
        items=[
            UserVoteRead(
                proposition=proposition_summary(row.proposition, current_user_vote=row),
                value=row.value,
                weight=row.weight,
                updated_at=row.updated_at,
            )
            for row in rows
        ],
        total=total,
        page=page,
        size=size,
    )


@router.get("/theme-weights", response_model=list[ThemeWeightRead])
async def list_theme_weights(
    current_user: CurrentUserDep,
    session: SessionDep,
) -> list[ThemeWeightRead]:
    rows = (
        await session.execute(
            select(UserThemeWeight)
            .where(UserThemeWeight.user_id == current_user.id)
            .options(selectinload(UserThemeWeight.theme))
            .join(Theme)
            .order_by(Theme.name.asc())
        )
    ).scalars().all()
    return [_theme_weight_read(row) for row in rows]


@router.put("/theme-weights/{theme_slug}", response_model=ThemeWeightRead)
async def upsert_theme_weight(
    theme_slug: str,
    payload: ThemeWeightWrite,
    current_user: CurrentUserDep,
    session: SessionDep,
) -> ThemeWeightRead:
    theme = (
        await session.execute(
            select(Theme).where(Theme.slug == theme_slug, Theme.is_active.is_(True))
        )
    ).scalar_one_or_none()
    if theme is None:
        raise HTTPException(status_code=404, detail="Theme not found")

    row = (
        await session.execute(
            select(UserThemeWeight).where(
                UserThemeWeight.user_id == current_user.id,
                UserThemeWeight.theme_id == theme.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        row = UserThemeWeight(user_id=current_user.id, theme_id=theme.id, weight=payload.weight)
        session.add(row)
    else:
        row.weight = payload.weight

    await session.commit()
    await session.refresh(row)
    row.theme = theme
    return _theme_weight_read(row)


@router.get("/similarity", response_model=Page[SimilarityResult])
async def get_similarity(
    request: Request,
    current_user: CurrentUserDep,
    session: SessionDep,
    nationwide: bool = False,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 50,
) -> Page[SimilarityResult]:
    if not nationwide and current_user.uf is None:
        raise HTTPException(status_code=400, detail="User UF must be set before state matching")

    user_votes = (
        await session.execute(
            select(UserVote).where(UserVote.user_id == current_user.id, UserVote.active.is_(True))
        )
    ).scalars().all()
    if not user_votes:
        return Page(items=[], total=0, page=page, size=size)

    user_vote_by_proposition = {row.proposition_id: row for row in user_votes}
    user_theme_weights = {
        row.theme_id: row.weight
        for row in (
            await session.execute(
                select(UserThemeWeight).where(UserThemeWeight.user_id == current_user.id)
            )
        ).scalars().all()
    }
    proposition_theme_links = (
        await session.execute(
            select(PropositionTheme)
            .join(Theme)
            .where(
                PropositionTheme.proposition_id.in_(list(user_vote_by_proposition)),
                Theme.is_active.is_(True),
            )
        )
    ).scalars().all()
    theme_ids_by_proposition: dict[int, list[int]] = {}
    for link in proposition_theme_links:
        theme_ids_by_proposition.setdefault(link.proposition_id, []).append(link.theme_id)
    weights_by_proposition = {
        proposition_id: (
            sum(user_theme_weights.get(theme_id, 1.0) for theme_id in theme_ids)
            / len(theme_ids)
            if theme_ids
            else 1.0
        )
        for proposition_id, theme_ids in theme_ids_by_proposition.items()
    }
    stmt = (
        select(Legislator, Vote, VotingSession)
        .join(Vote, Vote.legislator_id == Legislator.id)
        .join(VotingSession, Vote.voting_session_id == VotingSession.id)
        .where(VotingSession.proposition_id.in_(list(user_vote_by_proposition)))
    )
    if not nationwide:
        stmt = stmt.where(Legislator.current_uf == current_user.uf)

    rows = (await session.execute(stmt)).all()
    per_legislator: dict[int, dict[int, list[float]]] = {}
    legislators: dict[int, Legislator] = {}
    for legislator, vote, voting_session in rows:
        user_vote = user_vote_by_proposition.get(voting_session.proposition_id)
        if user_vote is None:
            continue
        legislators[legislator.id] = legislator
        per_legislator.setdefault(legislator.id, {}).setdefault(
            voting_session.proposition_id,
            [],
        ).append(
            accordance(
                user_vote=user_vote.value,
                legislator_vote=vote.value,
                participation_rate=voting_session.participation_rate,
            )
        )

    settings = request.app.state.settings
    scope = SimilarityScope.NATIONWIDE if nationwide else SimilarityScope.STATE
    results: list[SimilarityResult] = []
    for legislator_id, per_proposition in per_legislator.items():
        proposition_accordances: list[float] = []
        weights: list[float] = []
        for proposition_id, session_scores in per_proposition.items():
            if not session_scores:
                continue
            proposition_accordances.append(sum(session_scores) / len(session_scores))
            weights.append(weights_by_proposition.get(proposition_id, 1.0))
        if not proposition_accordances:
            continue
        score = score_from_proposition_accordances(
            proposition_accordances=proposition_accordances,
            global_mean=settings.global_mean_similarity,
            prior_strength=settings.bayesian_prior_strength,
            weights=weights,
        )
        legislator = legislators[legislator_id]
        results.append(
            SimilarityResult(
                legislator=_legislator_summary(legislator),
                raw_score=score.raw_score,
                smoothed_score=score.smoothed_score,
                overlap_count=score.overlap_count,
                effective_sample_size=score.effective_sample_size,
                wilson_lower=score.wilson_lower,
                confidence=score.confidence,
                scope=scope,
            )
        )

    results.sort(
        key=lambda item: (
            -item.smoothed_score,
            -item.overlap_count,
            item.legislator.name,
        )
    )
    total = len(results)
    return Page(
        items=results[(page - 1) * size : page * size],
        total=total,
        page=page,
        size=size,
    )
