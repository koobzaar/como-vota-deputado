from __future__ import annotations

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import Select, extract, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from astraea.api.deps import CurrentOfficialLegislatorDep, SessionDep
from astraea.api.schemas import (
    LegislatorClaimRead,
    LegislatorDetail,
    LegislatorFullProfile,
    LegislatorOrgaoRead,
    LegislatorSummary,
    LegislatorTermRead,
    LegislatorVoteRead,
    LegislatorVoteYearSummary,
    Page,
    VoteJustificationRead,
    VoteJustificationWrite,
    VoteValueTotals,
)
from astraea.camara.deputy_profiles import load_legislator_full_profile
from astraea.camara.normalizers import infer_legislature_id
from astraea.db.models import (
    Legislator,
    LegislatorClaimStatus,
    LegislatorTerm,
    LegislatorVoteJustification,
    Proposition,
    Vote,
    VoteValue,
    VotingSession,
)
from astraea.text import normalize_key

router = APIRouter()


def _summary(row: Legislator) -> LegislatorSummary:
    active_legislature = infer_legislature_id(dt.datetime.now(dt.UTC))
    return LegislatorSummary(
        id=row.camara_id,
        name=row.name,
        party=row.current_party,
        uf=row.current_uf,
        legislature_id=row.current_legislature_id,
        photo_url=row.photo_url,
        is_active=(row.current_legislature_id == active_legislature) if active_legislature else False,  # noqa: E501
    )


def _justification_read(row: LegislatorVoteJustification | None) -> VoteJustificationRead | None:
    if row is None:
        return None
    return VoteJustificationRead(
        source_url=row.source_url,
        text=row.text,
        updated_at=row.updated_at,
    )


def _vote_totals_from_row(row: object) -> VoteValueTotals:
    return VoteValueTotals(
        sim=int(getattr(row, "sim", 0) or 0),
        nao=int(getattr(row, "nao", 0) or 0),
        abstencao=int(getattr(row, "abstencao", 0) or 0),
        ausencia=int(getattr(row, "ausencia", 0) or 0),
        total=int(getattr(row, "total", 0) or 0),
    )


def _vote_count_columns() -> tuple:
    return (
        func.count().filter(Vote.value == VoteValue.SIM).label("sim"),
        func.count().filter(Vote.value == VoteValue.NAO).label("nao"),
        func.count().filter(Vote.value == VoteValue.ABSTENCAO).label("abstencao"),
        func.count().filter(Vote.value == VoteValue.AUSENCIA).label("ausencia"),
        func.count().label("total"),
    )


async def _count(session: AsyncSession, stmt: Select[tuple[Legislator]]) -> int:
    result = await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))
    return int(result.scalar_one())


@router.get("", response_model=Page[LegislatorSummary])
async def list_legislators(
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    uf: str | None = Query(default=None, min_length=2, max_length=2),
    party: str | None = Query(default=None, min_length=1, max_length=40),
    legislature_id: int | None = Query(default=None, ge=1),
    is_active: bool | None = Query(default=None),
    name: str | None = Query(default=None, min_length=1, max_length=120),
) -> Page[LegislatorSummary]:
    stmt = select(Legislator)
    if uf:
        stmt = stmt.where(Legislator.current_uf == uf.upper())
    if party:
        stmt = stmt.where(Legislator.current_party_normalized.contains(normalize_key(party)))
    if name:
        stmt = stmt.where(Legislator.name_normalized.contains(normalize_key(name)))
    if legislature_id:
        stmt = (
            stmt.join(LegislatorTerm)
            .where(LegislatorTerm.legislature_id == legislature_id)
            .distinct()
        )
    if is_active is not None:
        active_legislature = infer_legislature_id(dt.datetime.now(dt.UTC))
        if active_legislature:
            if is_active:
                stmt = stmt.where(Legislator.current_legislature_id == active_legislature)
            else:
                stmt = stmt.where(Legislator.current_legislature_id != active_legislature)
    stmt = stmt.order_by(Legislator.name.asc())

    total = await _count(session, stmt)
    rows = (
        await session.execute(stmt.offset((page - 1) * size).limit(size))
    ).scalars().unique().all()
    return Page(items=[_summary(row) for row in rows], total=total, page=page, size=size)


@router.get("/me", response_model=LegislatorClaimRead)
async def get_verified_legislator_profile(
    current_legislator: CurrentOfficialLegislatorDep,
) -> LegislatorClaimRead:
    return LegislatorClaimRead(
        legislator=_summary(current_legislator),
        official_subject=f"official:{current_legislator.camara_id}",
        status=LegislatorClaimStatus.APPROVED,
    )


@router.put("/me/votes/{voting_session_id}/justification", response_model=VoteJustificationRead)
async def upsert_vote_justification(
    voting_session_id: str,
    payload: VoteJustificationWrite,
    current_legislator: CurrentOfficialLegislatorDep,
    session: SessionDep,
) -> VoteJustificationRead:
    vote = (
        await session.execute(
            select(Vote)
            .join(VotingSession, Vote.voting_session_id == VotingSession.id)
            .where(
                Vote.legislator_id == current_legislator.id,
                VotingSession.camara_id == voting_session_id,
            )
            .options(selectinload(Vote.justification))
        )
    ).scalar_one_or_none()
    if vote is None:
        raise HTTPException(status_code=404, detail="Vote not found for verified legislator")

    if vote.justification is None:
        vote.justification = LegislatorVoteJustification(
            vote_id=vote.id,
            legislator_id=current_legislator.id,
            source_url=str(payload.source_url),
            text=payload.text,
        )
        session.add(vote.justification)
    else:
        vote.justification.source_url = str(payload.source_url)
        vote.justification.text = payload.text

    await session.commit()
    await session.refresh(vote.justification)
    response = _justification_read(vote.justification)
    if response is None:
        raise HTTPException(status_code=500, detail="Justification was not persisted")
    return response


@router.delete("/me/votes/{voting_session_id}/justification", status_code=204)
async def delete_vote_justification(
    voting_session_id: str,
    current_legislator: CurrentOfficialLegislatorDep,
    session: SessionDep,
) -> None:
    vote = (
        await session.execute(
            select(Vote)
            .join(VotingSession, Vote.voting_session_id == VotingSession.id)
            .where(
                Vote.legislator_id == current_legislator.id,
                VotingSession.camara_id == voting_session_id,
            )
            .options(selectinload(Vote.justification))
        )
    ).scalar_one_or_none()
    if vote is None or vote.justification is None:
        raise HTTPException(status_code=404, detail="Justification not found")

    await session.delete(vote.justification)
    await session.commit()


@router.get("/{legislator_id}", response_model=LegislatorDetail)
async def get_legislator(
    legislator_id: int,
    session: SessionDep,
    votes_page: Annotated[int, Query(ge=1)] = 1,
    votes_size: Annotated[int, Query(ge=1, le=100)] = 20,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
) -> LegislatorDetail:
    row = (
        await session.execute(
            select(Legislator)
            .where(Legislator.camara_id == legislator_id)
            .options(selectinload(Legislator.terms))
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Legislator not found")

    votes_base = (
        select(Vote, VotingSession, Proposition)
        .join(VotingSession, Vote.voting_session_id == VotingSession.id)
        .join(Proposition, VotingSession.proposition_id == Proposition.id)
        .where(Vote.legislator_id == row.id)
        .options(selectinload(Vote.justification))
        .order_by(VotingSession.start_at.desc().nullslast(), VotingSession.camara_id.desc())
    )
    vote_filter_conditions = [Vote.legislator_id == row.id]
    if year is not None:
        start = dt.datetime(year, 1, 1, tzinfo=dt.UTC)
        end = dt.datetime(year + 1, 1, 1, tzinfo=dt.UTC)
        year_conditions = [VotingSession.start_at >= start, VotingSession.start_at < end]
        votes_base = votes_base.where(*year_conditions)
        vote_filter_conditions.extend(year_conditions)

    total_votes = int(
        (
            await session.execute(
                select(func.count()).select_from(votes_base.order_by(None).subquery())
            )
        ).scalar_one()
    )
    totals_row = (
        await session.execute(
            select(*_vote_count_columns())
            .select_from(Vote)
            .join(VotingSession, Vote.voting_session_id == VotingSession.id)
            .where(*vote_filter_conditions)
        )
    ).one()
    vote_year = extract("year", VotingSession.start_at).label("year")
    yearly_rows = (
        await session.execute(
            select(
                vote_year,
                func.count(func.distinct(VotingSession.proposition_id)).label(
                    "propositions_count"
                ),
                func.count(func.distinct(VotingSession.id)).label("voting_sessions_count"),
                *_vote_count_columns(),
            )
            .select_from(Vote)
            .join(VotingSession, Vote.voting_session_id == VotingSession.id)
            .where(Vote.legislator_id == row.id, VotingSession.start_at.is_not(None))
            .group_by(vote_year)
            .order_by(vote_year.desc())
        )
    ).all()
    vote_rows = (
        await session.execute(votes_base.offset((votes_page - 1) * votes_size).limit(votes_size))
    ).all()

    summary = _summary(row)
    return LegislatorDetail(
        **summary.model_dump(),
        email=row.email,
        civil_name=row.civil_name,
        gender=row.gender,
        birth_date=row.birth_date,
        birth_uf=row.birth_uf,
        birth_city=row.birth_city,
        education=row.education,
        website=row.website,
        office_info=row.office_info,
        terms=[
            LegislatorTermRead(
                legislature_id=term.legislature_id,
                party=term.party,
                uf=term.uf,
                start_date=term.start_date,
                end_date=term.end_date,
            )
            for term in sorted(row.terms, key=lambda item: item.legislature_id)
        ],
        orgaos=[
            LegislatorOrgaoRead(
                camara_orgao_id=orgao.camara_orgao_id,
                orgao_sigla=orgao.orgao_sigla,
                orgao_nome=orgao.orgao_nome,
                cargo=orgao.cargo,
                start_date=orgao.start_date,
                end_date=orgao.end_date,
            )
            for orgao in sorted(
                row.orgaos,
                key=lambda o: (o.end_date is None, o.end_date or o.start_date or dt.date.min),
                reverse=True,
            )
        ],
        votes=[
            LegislatorVoteRead(
                voting_session_id=voting_session.camara_id,
                proposition_id=proposition.camara_id,
                proposition_label=(
                    f"{proposition.type_acronym} {proposition.number}/{proposition.year}"
                ),
                vote_date=voting_session.start_at,
                value=vote.value,
                party=vote.party,
                uf=vote.uf,
                justification=_justification_read(vote.justification),
            )
            for vote, voting_session, proposition in vote_rows
        ],
        votes_total=total_votes,
        votes_page=votes_page,
        votes_size=votes_size,
        vote_totals=_vote_totals_from_row(totals_row),
        vote_totals_by_year=[
            LegislatorVoteYearSummary(
                year=int(year_row.year),
                propositions_count=int(year_row.propositions_count),
                voting_sessions_count=int(year_row.voting_sessions_count),
                vote_totals=_vote_totals_from_row(year_row),
            )
            for year_row in yearly_rows
        ],
    )


@router.get("/{legislator_id}/full-profile", response_model=LegislatorFullProfile)
async def get_legislator_full_profile(
    request: Request,
    legislator_id: int,
    session: SessionDep,
    year: Annotated[int | None, Query(ge=1900, le=2100)] = None,
) -> LegislatorFullProfile:
    row = (
        await session.execute(
            select(Legislator)
            .where(Legislator.camara_id == legislator_id)
            .options(
                selectinload(Legislator.terms),
                selectinload(Legislator.orgaos),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Legislator not found")

    try:
        return await load_legislator_full_profile(
            legislator=row,
            session=session,
            settings=request.app.state.settings,
            selected_year=year,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
