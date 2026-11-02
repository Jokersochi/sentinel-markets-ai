"""Versioned API router."""

from fastapi import APIRouter

from app.api.v1.analysis import router as analysis_router
from app.api.v1.audit import router as audit_router
from app.api.v1.auth import router as auth_router
from app.api.v1.health import router as health_router
from app.api.v1.market import router as market_router
from app.api.v1.paper import router as paper_router
from app.api.v1.payments import router as payments_router
from app.api.v1.pilot import router as pilot_router
from app.api.v1.snapshot import router as snapshot_router
from app.api.v1.subscription import router as subscription_router
from app.api.v1.system import router as system_router
from app.api.v1.watchlist import router as watchlist_router

api_router = APIRouter()
api_router.include_router(health_router)
api_router.include_router(market_router)
api_router.include_router(snapshot_router)
api_router.include_router(analysis_router)
api_router.include_router(audit_router)
api_router.include_router(paper_router)
api_router.include_router(auth_router)
api_router.include_router(watchlist_router)
api_router.include_router(subscription_router)
api_router.include_router(payments_router)
api_router.include_router(system_router)
api_router.include_router(pilot_router)
