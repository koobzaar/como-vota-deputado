from __future__ import annotations

from fastapi import APIRouter

from astraea.api.v1.analytics import router as analytics_router
from astraea.api.v1.legislators import router as legislators_router
from astraea.api.v1.me import router as me_router
from astraea.api.v1.propositions import router as propositions_router
from astraea.api.v1.themes import router as themes_router
from astraea.api.v1.voting_sessions import router as voting_sessions_router

router = APIRouter()
router.include_router(me_router, prefix="/me", tags=["me"])
router.include_router(analytics_router, prefix="/analytics", tags=["analytics"])
router.include_router(themes_router, prefix="/themes", tags=["themes"])
router.include_router(propositions_router, prefix="/propositions", tags=["propositions"])
router.include_router(voting_sessions_router, prefix="/voting-sessions", tags=["voting-sessions"])
router.include_router(legislators_router, prefix="/legislators", tags=["legislators"])
