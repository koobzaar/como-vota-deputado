from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from sqlalchemy import Select, case, func, literal, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from astraea.api.deps import OptionalCurrentUserDep, SessionDep
from astraea.api.proposition_data import proposition_summary
from astraea.api.schemas import (
    Page,
    PropositionAuthorRead,
    PropositionDetail,
    PropositionStatusRead,
    PropositionSummary,
    PropositionTramitationRead,
    VotingSessionSummary,
)
from astraea.camara.normalizers import parse_datetime
from astraea.camara.proposition_details import load_proposition_extra_data
from astraea.db.models import Proposition, PropositionTheme, Theme, UserVote, VotingSession

router = APIRouter()

# ── Smart search patterns ────────────────────────────────────────────────────
# "PEC 3/2021", "PL 1234/2020", "MPV 1234 2023", "pec3/2021"
_PROP_REF_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<type>[A-Za-z]{2,5})\s*"
    r"(?P<number>\d{1,5})\s*[/\s]\s*"
    r"(?P<year>\d{4})(?!\d)"
)
# Number-only: "3/2021" (type may come from the dropdown)
_NUM_YEAR_RE = re.compile(
    r"(?<![A-Za-z0-9])(?P<number>\d{1,5})\s*[/\s]\s*"
    r"(?P<year>\d{4})(?!\d)"
)


@dataclass(frozen=True)
class _ParsedRef:
    type_acronym: str | None
    number: int
    year: int


def _parse_search(raw: str) -> _ParsedRef | None:
    """Try to extract a structured proposition reference from free text."""
    m = _PROP_REF_RE.search(raw)
    if m:
        return _ParsedRef(
            type_acronym=m.group("type").upper(),
            number=int(m.group("number")),
            year=int(m.group("year")),
        )
    m = _NUM_YEAR_RE.search(raw)
    if m:
        return _ParsedRef(
            type_acronym=None,
            number=int(m.group("number")),
            year=int(m.group("year")),
        )
    return None


def _session_summary(row: VotingSession) -> VotingSessionSummary:
    return VotingSessionSummary(
        id=row.camara_id,
        start_at=row.start_at,
        end_at=row.end_at,
        description=row.description,
        result=row.result,
        participation_rate=row.participation_rate,
    )


async def _count(session: AsyncSession, stmt: Select[tuple[Proposition]]) -> int:
    result = await session.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))
    return int(result.scalar_one())


@router.get("", response_model=Page[PropositionSummary])
async def list_propositions(
    request: Request,
    session: SessionDep,
    current_user: OptionalCurrentUserDep,
    page: Annotated[int, Query(ge=1)] = 1,
    size: Annotated[int, Query(ge=1, le=100)] = 20,
    type_acronym: str | None = Query(default=None, alias="type"),
    year: int | None = Query(default=None, ge=1900, le=2100),
    number: int | None = Query(default=None, ge=1),
    search: str | None = Query(default=None, min_length=1),
    theme: str | None = Query(default=None, min_length=1),
    sort: Literal["recent_vote", "interactions"] = "recent_vote",
) -> Page[PropositionSummary]:
    stmt = select(Proposition).options(
        selectinload(Proposition.theme_links).selectinload(PropositionTheme.theme),
        selectinload(Proposition.voting_sessions).selectinload(VotingSession.votes),
    )

    # ── Smart search: parse structured references ────────────────────────
    parsed_ref: _ParsedRef | None = None
    if search:
        parsed_ref = _parse_search(search.strip())

    if parsed_ref:
        # The parsed reference overrides type/year from query params.
        ref_type = parsed_ref.type_acronym or (
            type_acronym.upper() if type_acronym else None
        )

        # Build an OR filter: exact match OR same type+year OR ementa hit
        conditions = []
        if ref_type:
            conditions.append(
                (Proposition.type_acronym == ref_type)
                & (Proposition.number == parsed_ref.number)
                & (Proposition.year == parsed_ref.year)
            )
            conditions.append(
                (Proposition.type_acronym == ref_type)
                & (Proposition.year == parsed_ref.year)
            )
        else:
            conditions.append(
                (Proposition.number == parsed_ref.number)
                & (Proposition.year == parsed_ref.year)
            )
        conditions.append(Proposition.ementa.ilike(f"%{search}%"))

        combined = conditions[0]
        for cond in conditions[1:]:
            combined = combined | cond
        stmt = stmt.where(combined)

        # Rank: exact match → type+year → ementa fallback
        if ref_type:
            rank = case(
                (
                    (Proposition.type_acronym == ref_type)
                    & (Proposition.number == parsed_ref.number)
                    & (Proposition.year == parsed_ref.year),
                    literal(0),
                ),
                (
                    (Proposition.type_acronym == ref_type)
                    & (Proposition.year == parsed_ref.year),
                    literal(1),
                ),
                else_=literal(2),
            )
        else:
            rank = case(
                (
                    (Proposition.number == parsed_ref.number)
                    & (Proposition.year == parsed_ref.year),
                    literal(0),
                ),
                else_=literal(1),
            )

        if sort == "interactions":
            stmt = stmt.order_by(
                rank.asc(),
                Proposition.interaction_count.desc(),
                Proposition.last_vote_at.desc(),
            )
        else:
            stmt = stmt.order_by(
                rank.asc(),
                Proposition.last_vote_at.desc().nullslast(),
                Proposition.camara_id.desc(),
            )
    else:
        # ── Standard filters (no structured ref detected) ────────────
        if type_acronym:
            stmt = stmt.where(
                Proposition.type_acronym == type_acronym.upper()
            )
        if year:
            stmt = stmt.where(Proposition.year == year)
        if number:
            stmt = stmt.where(Proposition.number == number)
        if search:
            stmt = stmt.where(Proposition.ementa.ilike(f"%{search}%"))

        if sort == "interactions":
            stmt = stmt.order_by(
                Proposition.interaction_count.desc(),
                Proposition.last_vote_at.desc(),
            )
        else:
            stmt = stmt.order_by(
                Proposition.last_vote_at.desc().nullslast(),
                Proposition.camara_id.desc(),
            )

    if theme:
        stmt = (
            stmt.join(PropositionTheme)
            .join(Theme)
            .where(Theme.slug == theme)
        )

    total = await _count(session, stmt)
    rows = (
        await session.execute(stmt.offset((page - 1) * size).limit(size))
    ).scalars().all()
    vote_map = await _current_user_vote_map(session, current_user, [row.id for row in rows])
    return Page(
        items=[
            proposition_summary(row, current_user_vote=vote_map.get(row.id))
            for row in rows
        ],
        total=total,
        page=page,
        size=size,
    )


@router.get("/{proposition_id}", response_model=PropositionDetail)
async def get_proposition(
    request: Request,
    proposition_id: int,
    session: SessionDep,
    current_user: OptionalCurrentUserDep,
) -> PropositionDetail:
    row = (
        await session.execute(
            select(Proposition)
            .where(Proposition.camara_id == proposition_id)
            .options(
                selectinload(Proposition.voting_sessions).selectinload(VotingSession.votes),
                selectinload(Proposition.theme_links).selectinload(PropositionTheme.theme),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Proposition not found")

    current_vote = None
    if current_user is not None:
        current_vote = (
            await session.execute(
                select(UserVote).where(
                    UserVote.user_id == current_user.id,
                    UserVote.proposition_id == row.id,
                    UserVote.active.is_(True),
                )
            )
        ).scalar_one_or_none()

    summary = proposition_summary(row, current_user_vote=current_vote)
    sessions = sorted(
        row.voting_sessions,
        key=lambda item: item.start_at or item.created_at,
        reverse=True,
    )
    extras = await load_proposition_extra_data(
        row.camara_id,
        row.raw_payload,
        request.app.state.settings,
    )
    status_payload = row.raw_payload.get("statusProposicao") if row.raw_payload else None
    return PropositionDetail(
        **summary.model_dump(),
        voting_sessions=[_session_summary(item) for item in sessions],
        descricao_tipo=_payload_string(row.raw_payload, "descricaoTipo"),
        data_apresentacao=parse_datetime(_payload_string(row.raw_payload, "dataApresentacao")),
        ementa_detalhada=_payload_string(row.raw_payload, "ementaDetalhada"),
        keywords=_keywords(row.raw_payload),
        official_status=_status_read(status_payload, extras.tramitations),
        authors=[_author_read(item) for item in extras.authors],
        tramitations=[_tramitation_read(item) for item in extras.tramitations],
        full_text=extras.full_text,
        full_text_status=extras.full_text_status,
        full_text_source_url=extras.full_text_source_url,
    )


async def _current_user_vote_map(
    session: AsyncSession,
    current_user,
    proposition_ids: list[int],
) -> dict[int, UserVote]:
    if current_user is None or not proposition_ids:
        return {}

    rows = (
        await session.execute(
            select(UserVote).where(
                UserVote.user_id == current_user.id,
                UserVote.proposition_id.in_(proposition_ids),
                UserVote.active.is_(True),
            )
        )
    ).scalars().all()
    return {row.proposition_id: row for row in rows}


def _payload_string(payload: dict | None, key: str) -> str | None:
    if not payload:
        return None
    value = payload.get(key)
    return value if isinstance(value, str) and value else None


def _keywords(payload: dict | None) -> list[str]:
    keywords = _payload_string(payload, "keywords")
    if not keywords:
        return []
    return [item.strip() for item in keywords.split(",") if item.strip()]


def _status_read(
    payload: dict | None,
    tramitations: list[dict],
) -> PropositionStatusRead | None:
    if not payload:
        return None
    return PropositionStatusRead(
        data_hora=parse_datetime(payload.get("dataHora")),
        sequencia=_int_or_none(payload.get("sequencia")),
        orgao_sigla=_string_or_none(payload.get("siglaOrgao")),
        orgao_uri=_string_or_none(payload.get("uriOrgao")),
        ultimo_relator_uri=_string_or_none(payload.get("uriUltimoRelator")),
        regime=_string_or_none(payload.get("regime")),
        descricao_tramitacao=_string_or_none(payload.get("descricaoTramitacao")),
        tipo_tramitacao_codigo=_string_or_none(payload.get("codTipoTramitacao")),
        descricao_situacao=_string_or_none(payload.get("descricaoSituacao")),
        situacao_codigo=_int_or_none(payload.get("codSituacao")),
        despacho=_string_or_none(payload.get("despacho")),
        url=_string_or_none(payload.get("url")),
        ambito=_string_or_none(payload.get("ambito")),
        apreciacao=_string_or_none(payload.get("apreciacao")),
        state=_official_state(payload, tramitations),
    )


def _author_read(payload: dict) -> PropositionAuthorRead:
    return PropositionAuthorRead(
        uri=_string_or_none(payload.get("uri")),
        nome=_string_or_none(payload.get("nome")) or "Autor nao informado",
        tipo=_string_or_none(payload.get("tipo")),
        ordem_assinatura=_int_or_none(payload.get("ordemAssinatura")),
        proponente=bool(payload.get("proponente")),
    )


def _tramitation_read(payload: dict) -> PropositionTramitationRead:
    return PropositionTramitationRead(
        data_hora=parse_datetime(payload.get("dataHora")),
        sequencia=_int_or_none(payload.get("sequencia")),
        orgao_sigla=_string_or_none(payload.get("siglaOrgao")),
        orgao_uri=_string_or_none(payload.get("uriOrgao")),
        ultimo_relator_uri=_string_or_none(payload.get("uriUltimoRelator")),
        regime=_string_or_none(payload.get("regime")),
        descricao_tramitacao=_string_or_none(payload.get("descricaoTramitacao")),
        tipo_tramitacao_codigo=_string_or_none(payload.get("codTipoTramitacao")),
        descricao_situacao=_string_or_none(payload.get("descricaoSituacao")),
        situacao_codigo=_int_or_none(payload.get("codSituacao")),
        despacho=_string_or_none(payload.get("despacho")),
        url=_string_or_none(payload.get("url")),
        ambito=_string_or_none(payload.get("ambito")),
        apreciacao=_string_or_none(payload.get("apreciacao")),
    )


def _official_state(payload: dict, tramitations: list[dict]) -> str:
    values = " ".join(
        str(item or "")
        for item in [
            payload.get("descricaoSituacao"),
            payload.get("descricaoTramitacao"),
            payload.get("despacho"),
            *(tramitation.get("descricaoTramitacao") for tramitation in tramitations[-3:]),
            *(tramitation.get("despacho") for tramitation in tramitations[-3:]),
        ]
    ).upper()
    if "TRANSFORMADO EM NORMA JURIDICA" in values or "TRANSFORMADO NA LEI" in values:
        return "ENACTED"
    if "REJEI" in values:
        return "REJECTED"
    if "APROVA" in values:
        return "APPROVED"
    if values.strip():
        return "IN_PROGRESS"
    return "UNKNOWN"


def _string_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _int_or_none(value: object) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
