from __future__ import annotations

from fastapi import APIRouter, HTTPException
from sqlalchemy import select

from astraea.api.deps import SessionDep
from astraea.api.schemas import ThemeDetail, ThemeSummary
from astraea.db.models import Theme

router = APIRouter()


def theme_summary(row: Theme) -> ThemeSummary:
    return ThemeSummary(slug=row.slug, name=row.name, description=row.description)


@router.get("", response_model=list[ThemeSummary])
async def list_themes(session: SessionDep) -> list[ThemeSummary]:
    rows = (
        await session.execute(
            select(Theme).where(Theme.is_active.is_(True)).order_by(Theme.name.asc())
        )
    ).scalars().all()
    return [theme_summary(row) for row in rows]


@router.get("/{theme_slug}", response_model=ThemeDetail)
async def get_theme(theme_slug: str, session: SessionDep) -> ThemeDetail:
    row = (
        await session.execute(select(Theme).where(Theme.slug == theme_slug))
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Theme not found")
    return ThemeDetail(
        slug=row.slug,
        name=row.name,
        description=row.description,
        is_active=row.is_active,
    )
