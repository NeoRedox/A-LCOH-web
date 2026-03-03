"""LCOH Web Platform — FastAPI application entry point."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

from fastapi.responses import RedirectResponse

from app.config import get_settings
from app.dependencies.auth import AuthRedirectError
from app.routers.auth import router as auth_router
from app.routers.dashboard import router as dashboard_router
from app.routers.wizard import router as wizard_router

BASE_DIR = Path(__file__).resolve().parent

settings = get_settings()

app = FastAPI(
    title="LCOH Web Platform",
    debug=settings.debug,
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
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
    """
    return RedirectResponse(url="/auth/login", status_code=303)


# ---------------------------------------------------------------------------
# Routers
# ---------------------------------------------------------------------------
app.include_router(auth_router)
app.include_router(dashboard_router)
app.include_router(wizard_router)


# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health")
async def health(request: Request) -> JSONResponse:
    """Return service health status.

    # Cyclomatic complexity: 1
    """
    return JSONResponse({"status": "ok"})
