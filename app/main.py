"""LCOH Web Platform — FastAPI application entry point."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from app.core.errors import sanitize_exception

# Activate server-wide guards BEFORE configuring SQLAlchemy/Alembic.
# Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §4.3
from app import safety as _safety  # noqa: F401  (imported for its boot-time side effects)
_safety.get_environment()  # fail fast if ENVIRONMENT is not properly set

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

    rls_is_admin reflects the user's REAL admin authority (independent of
    is_simulating). Tier-preview scoping for reads is handled by the app-layer
    visible_select; RLS must remain permissive for real admins so that admin
    WRITE routes keep working during a tier-preview session.

    # Cyclomatic complexity: 7
    # Algorithmic complexity: O(T) where T is number of active tiers
    """
    import uuid as _uuid
    from sqlalchemy import select as _select

    request.state.active_tier = None
    request.state.is_simulating = False
    request.state.all_tiers = []
    request.state.user_id = None
    request.state.rls_is_admin = False

    user_id_str: str | None = request.session.get("user_id")
    if not user_id_str:
        return await call_next(request)

    try:
        user_id = _uuid.UUID(user_id_str)
        # Set AFTER successful UUID parse: guarantees value is a valid uuid string
        # so the RLS predicate's ::uuid cast never receives a malformed input.
        request.state.user_id = user_id_str
        async with async_session_factory() as db:
            user_row = await db.get(User, user_id)
            if user_row and user_row.is_admin:
                # Real admin authority: independent of tier simulation.
                # Simulation is a read-preview scoped by the app-layer visible_select;
                # RLS being permissive for a real admin does NOT break the preview
                # (the app-layer query is the limiting factor for reads) and correctly
                # lets admin WRITE routes (/admin/catalysts/save, /delete, etc.) work
                # even while the admin is previewing a tier.
                request.state.rls_is_admin = True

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
                        # rls_is_admin is already True: simulating admin retains write authority
                        return await call_next(request)

            request.state.active_tier = await get_user_active_tier(db, user_id)
    except Exception:
        logging.getLogger(__name__).warning("RLS identity/tier resolution failed", exc_info=True)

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


def _is_htmx(request: Request) -> bool:
    """Return True if the request was issued by HTMX.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return request.headers.get("hx-request", "").lower() == "true"


def _wants_json(request: Request) -> bool:
    """Return True if the client prefers JSON over HTML.

    Used by /api/v1/* routes and fetch() consumers that send Accept: application/json.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    accept = request.headers.get("accept", "")
    if request.url.path.startswith("/api/"):
        return True
    return "application/json" in accept and "text/html" not in accept


@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception) -> HTMLResponse:
    """Catch unhandled errors. NEVER leak tracebacks or internal structure.

    The full exception (with traceback and a short reference id) is logged via
    ``sanitize_exception``. The response only contains the sanitized message
    and the reference id, so a user can mention it to support.

    Response shape depends on the caller:
    - HTMX request → small alert fragment with status 200 so HTMX swaps it.
    - JSON consumer (/api/* or Accept: application/json) → JSON with status 500.
    - Browser HTML page → full error page with status 500.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    _logger = logging.getLogger(__name__)
    user_message, _ref = sanitize_exception(
        exc, _logger, context={"path": request.url.path, "method": request.method},
    )

    if _is_htmx(request):
        return HTMLResponse(
            content=(
                '<div class="alert alert-danger d-flex align-items-start gap-2" role="alert">'
                '<i class="bi bi-x-circle-fill"></i>'
                f'<div>{user_message}</div></div>'
            ),
            status_code=200,
        )

    if _wants_json(request):
        return JSONResponse({"detail": user_message}, status_code=500)

    return HTMLResponse(
        content=f'''<!DOCTYPE html>
<html><head><title>Error</title>
<link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
</head><body class="bg-light">
<div class="container mt-5">
<div class="card border-danger">
<div class="card-header bg-danger text-white">Something went wrong</div>
<div class="card-body">
<p>{user_message}</p>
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
