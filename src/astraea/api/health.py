from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import text

from astraea.api.deps import SessionDep
from astraea.api.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
async def health(session: SessionDep) -> HealthResponse:
    await session.execute(text("select 1"))
    return HealthResponse(status="ok", database="ok")
