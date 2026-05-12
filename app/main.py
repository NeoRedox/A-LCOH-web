"""LCOH Web Platform — FastAPI application entry point."""
from __future__ import annotations

import logging
import traceback
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

# Activar guards server-wide ANTES de configurar SQLAlchemy/Alembic.
# Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §4.3
from app import safety as _safety  # noqa: F401  (importado por sus side-effects al boot)
_safety.get_environment()  # falla rápido si ENVIRONMENT no está bien definido

from app.config import get_settings
from app.db import async_session_factory
from app.dependencies.auth import AuthRedirectError
from app.dependencies.billing import InsufficientTierError
from app.models.tier import Tier
from app.models.user import User
from app.services.billing_service import get_user_active_tier
from app.routers.account import router as account_router
from app.routers.admin import router as admin_router
from app.routers.api import router as api_v1_router
from app.routers.auth import router as auth_router
from app.routers.billing import router as billing_router
from app.routers.catalysts import router as catalysts_router
from app.routers.dashboard import router as dashboard_router
from app.routers.membranes import router as membranes_router
from app.routers.estimate import router as estimate_router
from app.routers.optimization import router as optimization_router
from app.routers.wizard import router as wizard_router
from app.routers.health import router as health_router
from app.routers.deletion import router as deletion_router

BASE_DIR = Path(__file__).resolve().parent

settings = get_settings()

app = FastAPI(
    title="A_LCOH",
    version="1.0",
    description=(
        "PEM electrolysis LCOH platform. "
        "REST API for programmatic access at /api/v1 (see /docs)."
    ),
    debug=settings.debug,
)

# ---------------------------------------------------------------------------
# Middleware  (registration order matters: last added = outermost = runs first)
# ---------------------------------------------------------------------------

# 1. Registered first → innermost → runs after session is populated
@app.middleware("http")
async def inject_sidebar_context(request: Request, call_next):
    """Inject active_tier, is_simulating, and all_tiers into request.state.

    For admin users, checks for a simulated tier slug in session and loads the
    matching tier so the UI renders as if the admin were that tier. Also loads
    all active tiers for the admin "Use as:" combobox.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(T) where T is number of active tiers
    """
    import uuid as _uuid
    from sqlalchemy import select as _select

    request.state.active_tier = None
    request.state.is_simulating = False
    request.state.all_tiers = []

    user_id_str: str | None = request.session.get("user_id")
    if not user_id_str:
        return await call_next(request)

    try:
        user_id = _uuid.UUID(user_id_str)
        async with async_session_factory() as db:
            user_row = await db.get(User, user_id)
            if user_row and user_row.is_admin:
                tiers_result = await db.execute(
                    _select(Tier).where(Tier.is_active == True).order_by(Tier.rank)  # noqa: E712
                )
                all_tiers = list(tiers_result.scalars().all())
                request.state.all_tiers = all_tiers

                simulated_slug: str | None = request.session.get("simulated_tier_slug")
                if simulated_slug:
                    simulated = next((t for t in all_tiers if t.slug == simulated_slug), None)
                    if simulated:
                        request.state.active_tier = simulated
                        request.state.is_simulating = True
                        return await call_next(request)

            request.state.active_tier = await get_user_active_tier(db, user_id)
    except Exception:
        pass

    return await call_next(request)


# 2. Registered second → outermost → runs first, populates request.session
app.add_middleware(
    SessionMiddleware,
    secret_key=settings.secret_key,
    max_age=settings.session_max_age,
)

# ---------------------------------------------------------------------------
# Static files & templates
# ---------------------------------------------------------------------------
app.mount(
    "/static",
    StaticFiles(directory=str(BASE_DIR / "static")),
    name="static",
)

templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

# ---------------------------------------------------------------------------
# Exception handlers
# ---------------------------------------------------------------------------
@app.exception_handler(AuthRedirectError)
async def auth_redirect_handler(request: Request, exc: AuthRedirectError) -> RedirectResponse:
    """Redirect unauthenticated users to the login page.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return RedirectResponse(url="/auth/login", status_code=303)


@app.exception_handler(InsufficientTierError)
async def insufficient_tier_handler(request: Request, exc: InsufficientTierError) -> RedirectResponse:
    """Redirect users to upgrade page when tier check fails.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return RedirectResponse(url="/billing/upgrade", status_code=303)


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception) -> HTMLResponse:
    """Catch unhandled errors and show a friendly error page.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    _logger = logging.getLogger(__name__)
    _logger.error("Unhandled exception: %s", exc, exc_info=True)

    detail: str = traceback.format_exc() if settings.debug else "An unexpected error occurred."

    return HTMLResponse(
        content=f'''<!DOCTYPE html>
<html><head><title>Error</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
</head><body class="bg-light">
<div class="container mt-5">
<div class="card border-danger">
<div class="card-header bg-danger text-white">Error</div>
<div class="card-body">
<p>{detail if not settings.debug else ""}</p>
{"<pre>" + detail + "</pre>" if settings.debug else ""}
<a href="/" class="btn btn-primary mt-3">Back to Dashboard</a>
</div></div></div></body></html>''',
        status_code=500,
    )


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(account_router)
app.include_router(admin_router)
app.include_router(auth_router)
app.include_router(billing_router)
app.include_router(catalysts_router)
app.include_router(dashboard_router)
app.include_router(membranes_router)
app.include_router(estimate_router)
app.include_router(optimization_router)
app.include_router(wizard_router)
app.include_router(health_router)
app.include_router(deletion_router)
app.include_router(api_v1_router)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health")
async def health(request: Request) -> JSONResponse:
    """Return service health status.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return JSONResponse({"status": "ok"})
