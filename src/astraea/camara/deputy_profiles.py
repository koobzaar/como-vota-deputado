from __future__ import annotations

import asyncio
import datetime as dt
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from astraea.api.schemas import (
    CategoryAmountRead,
    CountMetricRead,
    LegislatorActivityRead,
    LegislatorExpenseSummaryRead,
    LegislatorFullProfile,
    LegislatorOfficialLinkRead,
    LegislatorProfileHeaderRead,
    MonthlyAmountRead,
    SectionState,
)
from astraea.camara.client import CamaraClient
from astraea.camara.normalizers import parse_date
from astraea.config import Settings
from astraea.db.models import Legislator, Vote, VoteValue, VotingSession

PARTY_BLOCK_BUILDING_LABELS = {
    "x": "Ed. Principal",
}
_FULL_PROFILE_CACHE_TTL_SECONDS = 600.0
_FULL_PROFILE_CACHE: dict[tuple[int, int], tuple[float, LegislatorFullProfile]] = {}


@asynccontextmanager
async def _profile_client(
    settings: Settings,
    client: CamaraClient | None = None,
) -> AsyncIterator[CamaraClient]:
    if client is not None:
        yield client
        return

    async with CamaraClient(
        base_url=settings.camara_base_url,
        timeout_seconds=settings.camara_timeout_seconds,
        max_retries=settings.camara_max_retries,
    ) as owned_client:
        yield owned_client


async def load_legislator_full_profile(
    *,
    legislator: Legislator,
    session: AsyncSession,
    settings: Settings,
    selected_year: int | None = None,
    today: dt.date | None = None,
    client: CamaraClient | None = None,
) -> LegislatorFullProfile:
    custom_today_supplied = today is not None
    today = today or dt.date.today()

    available_years = await _available_years(
        session=session,
        legislator=legislator,
        today=today,
    )
    chosen_year = selected_year or max(available_years)
    if chosen_year not in available_years:
        raise ValueError(
            f"Year {chosen_year} is not available for legislator "
            f"{legislator.camara_id}"
        )

    cache_key = (legislator.camara_id, chosen_year)
    if not custom_today_supplied and client is None:
        cached = _get_cached_full_profile(cache_key)
        if cached is not None:
            return cached

    async with _profile_client(settings, client) as active_client:
        detail_result, authored_result, expenses_result = await asyncio.gather(
            _best_effort_detail(active_client.get_deputy(legislator.camara_id)),
            _best_effort_collect(
                active_client.iter_propositions(
                    {
                        "idDeputadoAutor": legislator.camara_id,
                        "ano": chosen_year,
                        "itens": 100,
                        "ordem": "DESC",
                        "ordenarPor": "id",
                    }
                )
            ),
            _best_effort_collect(
                active_client.iter_deputy_expenses(
                    legislator.camara_id,
                    {
                        "ano": chosen_year,
                        "itens": 100,
                        "ordem": "DESC",
                        "ordenarPor": "mes",
                    },
                )
            ),
        )

    nominal_votes_count = await _count_nominal_votes(
        session=session,
        legislator=legislator,
        year=chosen_year,
    )

    profile = LegislatorFullProfile(
        header=_build_header(
            legislator=legislator,
            detail=detail_result.data,
            today=today,
        ),
        available_years=available_years,
        selected_year=chosen_year,
        activity=_build_activity(
            authored_rows=authored_result.data,
            authored_error=authored_result.error,
            nominal_votes_count=nominal_votes_count,
        ),
        parliamentary_expenses=_build_expense_summary(
            rows=expenses_result.data,
            error=expenses_result.error,
        ),
    )

    if not custom_today_supplied and client is None:
        _store_cached_full_profile(cache_key, profile)
    return profile


class _Result:
    def __init__(self, data: Any, error: str | None = None) -> None:
        self.data = data
        self.error = error


async def _best_effort_detail(coro) -> _Result:
    try:
        return _Result(await coro)
    except Exception as exc:  # noqa: BLE001
        return _Result({}, str(exc))


async def _best_effort_collect(iterator: AsyncIterator[dict[str, Any]]) -> _Result:
    try:
        return _Result([item async for item in iterator])
    except Exception as exc:  # noqa: BLE001
        return _Result([], str(exc))


async def _available_years(
    *,
    session: AsyncSession,
    legislator: Legislator,
    today: dt.date,
) -> list[int]:
    years: set[int] = set()

    for term in legislator.terms:
        start_year, end_year = _term_year_range(
            term.legislature_id,
            term.start_date,
            term.end_date,
            today,
        )
        years.update(range(start_year, end_year + 1))

    vote_rows = (
        await session.execute(
            select(VotingSession.start_at)
            .join(Vote, Vote.voting_session_id == VotingSession.id)
            .where(
                Vote.legislator_id == legislator.id,
                VotingSession.start_at.is_not(None),
            )
        )
    ).scalars()
    for started_at in vote_rows:
        if started_at is not None:
            years.add(started_at.year)

    if legislator.current_legislature_id is not None:
        start_year, end_year = _term_year_range(
            legislator.current_legislature_id,
            None,
            None,
            today,
        )
        years.update(range(start_year, end_year + 1))

    if not years:
        years.add(today.year)

    return sorted(year for year in years if year <= today.year)


async def _count_nominal_votes(
    *,
    session: AsyncSession,
    legislator: Legislator,
    year: int,
) -> int:
    start = dt.datetime(year, 1, 1, tzinfo=dt.UTC)
    end = dt.datetime(year + 1, 1, 1, tzinfo=dt.UTC)
    result = await session.execute(
        select(func.count())
        .select_from(Vote)
        .join(VotingSession, Vote.voting_session_id == VotingSession.id)
        .where(
            Vote.legislator_id == legislator.id,
            Vote.value != VoteValue.AUSENCIA,
            VotingSession.start_at >= start,
            VotingSession.start_at < end,
        )
    )
    return int(result.scalar_one())


def _build_header(
    *,
    legislator: Legislator,
    detail: dict[str, Any],
    today: dt.date,
) -> LegislatorProfileHeaderRead:
    ultimo_status = detail.get("ultimoStatus") if isinstance(detail, dict) else None
    if not isinstance(ultimo_status, dict):
        ultimo_status = {}
    gabinete = ultimo_status.get("gabinete")
    if not isinstance(gabinete, dict):
        gabinete = {}

    office_email = _string(gabinete.get("email")) or legislator.email
    social_links = [
        LegislatorOfficialLinkRead(label="Rede social", url=url)
        for url in detail.get("redeSocial", [])
        if isinstance(url, str) and url
    ]
    if legislator.website:
        social_links.insert(
            0,
            LegislatorOfficialLinkRead(label="Site oficial", url=legislator.website),
        )

    return LegislatorProfileHeaderRead(
        id=legislator.camara_id,
        name=_string(ultimo_status.get("nome")) or legislator.name,
        civil_name=_string(detail.get("nomeCivil")) or legislator.civil_name,
        photo_url=_string(ultimo_status.get("urlFoto")) or legislator.photo_url,
        party=_string(ultimo_status.get("siglaPartido")) or legislator.current_party,
        uf=_string(ultimo_status.get("siglaUf")) or legislator.current_uf,
        legislature_id=(
            _int(ultimo_status.get("idLegislatura")) or legislator.current_legislature_id
        ),
        legislature_period=_legislature_period_label(
            _int(ultimo_status.get("idLegislatura")) or legislator.current_legislature_id,
            today,
        ),
        mandate_label=_mandate_label(
            _string(ultimo_status.get("condicaoEleitoral")),
            _string(ultimo_status.get("situacao")),
        ),
        status_label=(
            _string(ultimo_status.get("descricaoStatus"))
            or _string(ultimo_status.get("situacao"))
        ),
        email=office_email,
        phone=_string(gabinete.get("telefone")),
        address=_office_address(gabinete),
        birth_date=parse_date(_string(detail.get("dataNascimento"))) or legislator.birth_date,
        birth_place=_birth_place(
            _string(detail.get("municipioNascimento")) or legislator.birth_city,
            _string(detail.get("ufNascimento")) or legislator.birth_uf,
        ),
        education=_string(detail.get("escolaridade")) or legislator.education,
        website=_string(detail.get("urlWebsite")) or legislator.website,
        official_page_url=f"https://www.camara.leg.br/deputados/{legislator.camara_id}",
        links=social_links,
    )


def _build_activity(
    *,
    authored_rows: list[dict[str, Any]],
    authored_error: str | None,
    nominal_votes_count: int,
) -> LegislatorActivityRead:
    return LegislatorActivityRead(
        authored_propositions=_count_metric(authored_rows, authored_error),
        nominal_votes=_count_metric([{}] * nominal_votes_count, None),
    )


def _build_expense_summary(
    *,
    rows: list[dict[str, Any]],
    error: str | None,
) -> LegislatorExpenseSummaryRead:
    if error:
        return LegislatorExpenseSummaryRead(state=SectionState.UNAVAILABLE)
    if not rows:
        return LegislatorExpenseSummaryRead(state=SectionState.EMPTY)

    monthly: dict[int, float] = defaultdict(float)
    categories: dict[str, float] = defaultdict(float)
    total_spent = 0.0
    for row in rows:
        amount = _float(row.get("valorLiquido")) or _float(row.get("valorDocumento")) or 0.0
        month = _int(row.get("mes"))
        category = _string(row.get("tipoDespesa")) or "Outras despesas"
        total_spent += amount
        if month is not None:
            monthly[month] += amount
        categories[category] += amount

    return LegislatorExpenseSummaryRead(
        state=SectionState.AVAILABLE,
        total_spent=round(total_spent, 2),
        records_count=len(rows),
        monthly_totals=[
            MonthlyAmountRead(month=month, amount=round(amount, 2))
            for month, amount in sorted(monthly.items())
        ],
        top_categories=[
            CategoryAmountRead(category=category, amount=round(amount, 2))
            for category, amount in sorted(
                categories.items(),
                key=lambda item: item[1],
                reverse=True,
            )[:6]
        ],
    )


def _count_metric(rows: list[Any], error: str | None) -> CountMetricRead:
    if error:
        return CountMetricRead(state=SectionState.UNAVAILABLE, detail=error)
    if not rows:
        return CountMetricRead(state=SectionState.EMPTY, count=0)
    return CountMetricRead(state=SectionState.AVAILABLE, count=len(rows))


def _get_cached_full_profile(cache_key: tuple[int, int]) -> LegislatorFullProfile | None:
    cached = _FULL_PROFILE_CACHE.get(cache_key)
    if cached is None:
        return None
    expires_at, profile = cached
    if expires_at <= time.monotonic():
        _FULL_PROFILE_CACHE.pop(cache_key, None)
        return None
    return profile


def _store_cached_full_profile(
    cache_key: tuple[int, int],
    profile: LegislatorFullProfile,
) -> None:
    _FULL_PROFILE_CACHE[cache_key] = (
        time.monotonic() + _FULL_PROFILE_CACHE_TTL_SECONDS,
        profile,
    )


def _term_year_range(
    legislature_id: int,
    start_date: dt.date | None,
    end_date: dt.date | None,
    today: dt.date,
) -> tuple[int, int]:
    if start_date is not None:
        start_year = start_date.year
    else:
        start_year = 1987 + max(0, legislature_id - 48) * 4
    if end_date is not None:
        end_year = end_date.year
    else:
        end_year = min(start_year + 3, today.year)
    return start_year, min(end_year, today.year)


def _legislature_period_label(legislature_id: int | None, today: dt.date) -> str | None:
    if legislature_id is None:
        return None
    future_today = dt.date(today.year + 1, today.month, min(today.day, 28))
    start_year, end_year = _term_year_range(legislature_id, None, None, future_today)
    return f"{start_year} - {end_year + 1}"


def _mandate_label(condition: str | None, status: str | None) -> str | None:
    if condition and status:
        return f"{condition} em {status.lower()}"
    return condition or status


def _office_address(gabinete: dict[str, Any]) -> str | None:
    gabinete_nome = _string(gabinete.get("nome")) or _string(gabinete.get("sala"))
    predio = _string(gabinete.get("predio"))
    predio_label = PARTY_BLOCK_BUILDING_LABELS.get(predio or "", predio)
    parts = []
    if gabinete_nome:
        parts.append(f"Gabinete {gabinete_nome}")
    if predio_label:
        parts.append(predio_label)
    parts.append("Câmara dos Deputados")
    text = " - ".join(part for part in parts if part)
    return text or None


def _birth_place(city: str | None, uf: str | None) -> str | None:
    if city and uf:
        return f"{city} - {uf}"
    return city or uf


def _string(value: Any) -> str | None:
    if isinstance(value, str) and value:
        return value
    return None


def _int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    return int(value)


def _float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    return float(value)
