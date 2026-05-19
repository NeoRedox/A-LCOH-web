"""EFTDD §3.4 — `curl` layer: no-500 floor for authenticated GET routes.

Sets up a logged-in admin user with a real scenario + session, then walks
every GET route with path params and asserts status < 500. Non-existent
UUIDs (run_id, session_run_id) deliberately route through their handler
and should surface as 404, not 500.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(R) where R is the number of routes
"""
from __future__ import annotations

import uuid
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.config import get_settings
from app.db import async_session_factory, get_db
from app.main import app
from app.models.catalyst import Catalyst
from app.models.membrane import Membrane
from app.models.scenario import Scenario
from app.models.scenario_step import ScenarioStep
from app.models.session import Session
from app.models.tier import Tier
from app.models.user import User


pytestmark = pytest.mark.curl


@pytest.fixture
async def db_session():
    """Async DB session backed by the production `async_session_factory`.

    Reusing the production factory avoids per-test engines whose
    connection pools become bound to a stale event loop after teardown
    (would break downstream tests like e2e/test_no_500.py).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.rollback()


@pytest.fixture
def client_with_db(db_session):
    """ASGI client whose `get_db` resolves to the rolled-back test session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    async def _override_get_db():
        yield db_session
    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    yield transport
    app.dependency_overrides.clear()


async def _signed_in_admin(db) -> tuple[User, Session, Scenario, ScenarioStep]:
    """Create an admin user + session + scenario + step-1 row (committed).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user = User(
        email=f"curl-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=True,
    )
    db.add(user)
    await db.flush()

    wiz_session = Session(user_id=user.id, name="curl-session")
    db.add(wiz_session)
    await db.flush()

    scenario = Scenario(user_id=user.id, session_id=wiz_session.id, name="curl-scenario")
    db.add(scenario)
    await db.flush()

    step = ScenarioStep(scenario_id=scenario.id, step_number=1, status="locked")
    db.add(step)
    await db.flush()
    await db.commit()
    return user, wiz_session, scenario, step


async def _first_or_none(db, model: Any) -> Any:
    """# Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    res = await db.execute(select(model).limit(1))
    return res.scalar_one_or_none()


# ---------------------------------------------------------------------------
# All routes with path params get exercised here.
# ---------------------------------------------------------------------------

async def test_authed_get_routes_with_path_params_return_no_500(
    db_session, client_with_db,
) -> None:
    """Walk every GET route that takes path params; substitute real IDs
    from the test fixtures (or random UUIDs for resources that we expect
    to 404). Assert status < 500 for ALL of them.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(R) where R is the number of routes
    """
    _user, wiz_session, scenario, _step = await _signed_in_admin(db_session)
    # Best-effort lookups for admin edit pages — if the DB has none,
    # substitute a UUID that's guaranteed to 404 (still <500).
    catalyst = await _first_or_none(db_session, Catalyst)
    membrane = await _first_or_none(db_session, Membrane)
    tier = await _first_or_none(db_session, Tier)

    substitutions: dict[str, str] = {
        "{scenario_id}": str(scenario.id),
        "{session_id}": str(wiz_session.id),
        "{step_number}": "1",
        "{run_id}": str(uuid.uuid4()),                  # 404 expected
        "{session_run_id}": str(uuid.uuid4()),          # 404 expected
        "{chart_name}": "lcoh",                          # may 404 if no opt run
        "{catalyst_id}": str(catalyst.id) if catalyst else str(uuid.uuid4()),
        "{membrane_id}": str(membrane.id) if membrane else str(uuid.uuid4()),
        "{tier_id}": str(tier.id) if tier else str(uuid.uuid4()),
    }

    routes: list[str] = sorted({
        getattr(r, "path", "")
        for r in app.routes
        if "GET" in (getattr(r, "methods", set()) or set())
        and "{" in getattr(r, "path", "")
    })

    failures: list[tuple[str, int, str]] = []
    async with AsyncClient(transport=client_with_db, base_url="http://t",
                           cookies={"session": _build_session_cookie(_user.id)}) as c:
        for path in routes:
            concrete = path
            for placeholder, value in substitutions.items():
                concrete = concrete.replace(placeholder, value)
            r = await c.get(concrete, follow_redirects=False)
            if r.status_code >= 500:
                failures.append((path, r.status_code, r.text[:200]))

    assert not failures, (
        "Authenticated GET routes returned 5xx:\n  "
        + "\n  ".join(f"{p}: {sc} → {body!r}" for p, sc, body in failures)
    )


def _build_session_cookie(user_id) -> str:
    """Build a SessionMiddleware-compatible signed cookie value.

    Uses the same itsdangerous serializer that starlette uses internally
    so the ASGI request sees `request.session["user_id"]` populated.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import json
    import base64
    import itsdangerous

    settings = get_settings()
    signer = itsdangerous.TimestampSigner(str(settings.secret_key))
    data = base64.b64encode(
        json.dumps({"user_id": str(user_id)}).encode("utf-8")
    )
    return signer.sign(data).decode("utf-8")
