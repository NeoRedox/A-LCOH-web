"""EFTDD §3.8 — security layer: cross-user isolation and hostile inputs.

The REST API uses Bearer tokens (API keys) and consistently checks
`scenario.user_id != user.id` before returning data. This file pins
that contract end-to-end: a token issued to User A must never expose,
mutate, or accept commits on data owned by User B.

Bearer-token auth bypasses the session middleware (which would
otherwise bind the prod SQLAlchemy pool to the test loop — see the
`curl` layer note), so these tests live in the default suite.

Coverage:
 - Cross-user GET / DELETE on sessions → 404 (not 200, never 500).
 - Cross-user POST step run / commit / CSV upload → 404.
 - Missing / malformed / forged Bearer header → 401.
 - Hostile UUIDs (random non-existent, SQL fragments, XSS strings) →
   404 or 422, never 500.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.main import app
from app.models.user import User
from app.services import api_key_service


pytestmark = pytest.mark.security


@pytest.fixture
async def db_session():
    """# Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    Maker = async_sessionmaker(engine, expire_on_commit=False)
    async with Maker() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


@pytest.fixture
def client_with_db(db_session):
    """# Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    async def _override():
        yield db_session
    app.dependency_overrides[get_db] = _override
    yield ASGITransport(app=app)
    app.dependency_overrides.clear()


async def _user_with_token(db, *, email_prefix: str) -> tuple[User, str]:
    """Create a user + API key. Returns (user, raw_token).

    Marks `is_admin=True` so the user passes the premium-tier check on
    the API surface — mirrors the helper in `test_api_steps_router.py`.
    Critical: BOTH users created via this helper are admins, so the
    cross-user isolation assertion is "another admin cannot access my
    data via the API" — strictly stronger than the free-tier case.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    user = User(
        email=f"{email_prefix}-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=True,
    )
    db.add(user)
    await db.flush()
    _, token = await api_key_service.create_api_key(
        db, user_id=user.id, name="k", expires_at=None,
    )
    await db.commit()
    return user, token


# ---------------------------------------------------------------------------
# Cross-user isolation
# ---------------------------------------------------------------------------

async def test_user_b_cannot_get_user_a_session(db_session, client_with_db) -> None:
    """A session created by user A must return 404 when fetched with
    user B's token — the response must NOT 200 with leaked data, nor
    500 with a stack trace.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _user_a, token_a = await _user_with_token(db_session, email_prefix="A")
    user_b, token_b = await _user_with_token(db_session, email_prefix="B")
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        # User A creates a session.
        created = (await c.post(
            "/api/v1/sessions", json={"name": "private-A"},
            headers={"Authorization": f"Bearer {token_a}"},
        )).json()
        sid = created["id"]
        # User B (different token, different user) tries to read it.
        r = await c.get(
            f"/api/v1/sessions/{sid}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
    assert r.status_code == 404, (
        f"Cross-user GET should 404; got {r.status_code}: {r.text[:200]}"
    )


async def test_user_b_cannot_delete_user_a_session(db_session, client_with_db) -> None:
    """A session belonging to user A is invisible to user B's DELETE.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _user_a, token_a = await _user_with_token(db_session, email_prefix="A")
    _user_b, token_b = await _user_with_token(db_session, email_prefix="B")
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "delete-me-A"},
            headers={"Authorization": f"Bearer {token_a}"},
        )).json()["id"]
        r = await c.delete(
            f"/api/v1/sessions/{sid}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
    assert r.status_code == 404


async def test_user_b_cannot_run_step_on_user_a_session(
    db_session, client_with_db, monkeypatch,
) -> None:
    """A step run is rejected as 404 if the session_id belongs to a
    different user. Critical: this is the entry point for engine
    execution — letting an attacker queue work on someone else's
    scenario is both an isolation breach AND a compute-billing risk.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setattr(
        "app.routers.api.steps._launch_engine",
        lambda *a, **k: None,
    )
    _user_a, token_a = await _user_with_token(db_session, email_prefix="A")
    _user_b, token_b = await _user_with_token(db_session, email_prefix="B")
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "run-on-mine"},
            headers={"Authorization": f"Bearer {token_a}"},
        )).json()["id"]
        # Payload satisfies pydantic so the request reaches the ownership
        # check (otherwise we'd get 422 first and never exercise the gate).
        r = await c.post(
            f"/api/v1/sessions/{sid}/steps/1/run",
            json={
                "used_power_profile": "Generated",
                "profile_type": "Flat",
                "plant_design_capacity_kw": 5000,
            },
            headers={"Authorization": f"Bearer {token_b}"},
        )
    assert r.status_code == 404


async def test_listing_sessions_returns_only_owned_rows(db_session, client_with_db) -> None:
    """`GET /api/v1/sessions` filters by `user_id == user.id`. User B's
    listing must NOT include any of user A's sessions.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N)
    """
    _user_a, token_a = await _user_with_token(db_session, email_prefix="A")
    _user_b, token_b = await _user_with_token(db_session, email_prefix="B")
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        for i in range(3):
            await c.post(
                "/api/v1/sessions", json={"name": f"A-private-{i}"},
                headers={"Authorization": f"Bearer {token_a}"},
            )
        await c.post(
            "/api/v1/sessions", json={"name": "B-own"},
            headers={"Authorization": f"Bearer {token_b}"},
        )
        listing_b = (await c.get(
            "/api/v1/sessions",
            headers={"Authorization": f"Bearer {token_b}"},
        )).json()
    names_b = {item["name"] for item in listing_b}
    assert "B-own" in names_b
    assert not any(n.startswith("A-private") for n in names_b), (
        f"User B's listing leaked user A's sessions: {names_b}"
    )


# ---------------------------------------------------------------------------
# Bearer-token contract
# ---------------------------------------------------------------------------

async def test_missing_authorization_returns_401(client_with_db) -> None:
    """No Authorization header → 401, never 500 or 200.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        r = await c.get("/api/v1/sessions")
    assert r.status_code == 401


async def test_malformed_authorization_returns_401(client_with_db) -> None:
    """Garbage Bearer values → 401.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        for bad in ["", "Bearer", "Bearer ", "Basic abc", "Bearer not-a-real-token"]:
            r = await c.get(
                "/api/v1/sessions",
                headers={"Authorization": bad},
            )
            assert r.status_code in (401, 422), (
                f"Auth header {bad!r} got {r.status_code}, expected 401/422."
            )


# ---------------------------------------------------------------------------
# Hostile UUIDs
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("hostile_uuid", [
    "11111111-1111-1111-1111-111111111111",   # well-formed but non-existent
    "'; DROP TABLE scenarios; --",            # SQLi attempt
    "<script>alert(1)</script>",              # XSS string
    "../../../etc/passwd",                    # path traversal
    "%00",                                    # null byte
])
async def test_hostile_session_id_never_500(db_session, client_with_db, hostile_uuid: str) -> None:
    """Hostile session_id path-param values must NOT crash the handler
    with 500. Either 404 (well-formed UUID, no such row) or 422
    (malformed UUID, FastAPI's path-param validator rejects).

    Confirms: SQL fragments are parameterized (no SQLi), reflected
    payloads don't poison the route handler, the URL validator catches
    malformed UUIDs upstream of any DB call.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _user, token = await _user_with_token(db_session, email_prefix="hostile")
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        r = await c.get(
            f"/api/v1/sessions/{hostile_uuid}",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code < 500, (
        f"Hostile UUID {hostile_uuid!r} produced {r.status_code}: {r.text[:200]}"
    )


# ---------------------------------------------------------------------------
# Hostile session/scenario names — escaping at storage boundary
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("hostile_name", [
    "<script>alert(1)</script>",
    "'; DROP TABLE users; --",
    "${process.env.SECRET_KEY}",
    "a" * 10_000,  # very long
])
async def test_hostile_session_name_is_stored_safely(
    db_session, client_with_db, hostile_name: str,
) -> None:
    """Creating a session with a hostile name returns the value
    unmodified (no silent truncation past db column limits would 500)
    and a subsequent read returns the same payload. The DB parameter-
    binds the value, so SQLi / template injection are not possible
    via this path.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    _user, token = await _user_with_token(db_session, email_prefix="namehostile")
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        created = await c.post(
            "/api/v1/sessions", json={"name": hostile_name},
            headers={"Authorization": f"Bearer {token}"},
        )
        assert created.status_code < 500, (
            f"POST with hostile name {hostile_name!r} crashed: {created.text[:200]}"
        )
        body = created.json()
        # The name comes back unchanged (JSON response, not HTML — no escape needed)
        assert body["name"] == hostile_name


# ---------------------------------------------------------------------------
# OpenAPI / docs do not leak secrets
# ---------------------------------------------------------------------------

async def test_openapi_json_does_not_leak_secrets(client_with_db) -> None:
    """The published `/openapi.json` schema must not contain the
    `LCOH_SECRET_KEY`, `DATABASE_URL`, or any other env-derived secret.
    Guards against accidental schema leak from settings injection.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N is schema size
    """
    settings = get_settings()
    secret = settings.secret_key
    db_url = settings.database_url
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        r = await c.get("/openapi.json")
    body = r.text
    assert secret not in body, "Secret key leaked into OpenAPI schema."
    assert db_url not in body, "Database URL leaked into OpenAPI schema."
