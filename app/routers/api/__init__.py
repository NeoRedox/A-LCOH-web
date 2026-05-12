"""Umbrella router for /api/v1/*.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from fastapi import APIRouter

from app.routers.api.keys import router as keys_router
from app.routers.api.sessions import router as sessions_router
from app.routers.api.steps import router as steps_router

router = APIRouter(prefix="/api/v1")
router.include_router(keys_router)
router.include_router(sessions_router)
router.include_router(steps_router)
