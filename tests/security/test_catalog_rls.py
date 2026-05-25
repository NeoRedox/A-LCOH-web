"""Security: Postgres RLS isolates private catalog items across users.

Seeds via the owner connection; reads via a non-owner lcoh_app connection
with app.user_id / app.is_admin GUCs set, asserting the policy.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import os
import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.models.catalyst import Catalyst
from app.models.user import User

pytestmark = pytest.mark.security

_APP_URL = os.environ.get("LCOH_APP_DATABASE_URL", "")


@pytest.fixture
async def owner_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as s:
        yield s
        await s.rollback()
    await engine.dispose()


async def _seed(owner_session) -> tuple[uuid.UUID, uuid.UUID, str]:
    """Seed two users (A, B) and three catalysts (system, A-private, B-private).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    tag = uuid.uuid4().hex[:8]
    a = User(email=f"a-{tag}@t.local", password_hash="x" * 60, is_active=True, is_admin=False)
    b = User(email=f"b-{tag}@t.local", password_hash="x" * 60, is_active=True, is_admin=False)
    owner_session.add_all([a, b])
    await owner_session.flush()

    def _cat(name, owner_id, is_system):
        return Catalyst(name=name, exchange_current_298k=1e-10, hfr_growth_constant=4e-7,
                        initial_loading=1.5, peak_dissolution=6.4e-4, contact_resistance=0.03,
                        exchange_current_inf_60c=4e-8, potential_step_dissolution=0.001,
                        shutdown_degradation_factor=0.99, owner_id=owner_id, is_system=is_system)
    owner_session.add_all([
        _cat(f"sys-{tag}", None, True),
        _cat(f"mine-{tag}", a.id, False),
        _cat(f"theirs-{tag}", b.id, False),
    ])
    await owner_session.commit()
    return a.id, b.id, tag


@pytest.fixture
async def seeded(owner_session):
    """Seed users A,B + system/A-private/B-private catalysts; clean both on teardown.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = await _seed(owner_session)
    try:
        yield a_id, b_id, tag
    finally:
        await owner_session.execute(text("DELETE FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"})
        await owner_session.execute(text("DELETE FROM users WHERE email LIKE :p"), {"p": f"%-{tag}@t.local"})
        await owner_session.commit()


async def _names_visible_as(app_url: str, *, user_id: str, is_admin: str, tag: str) -> set[str]:
    """Return the set of catalyst names visible to the given user via lcoh_app connection.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(n) where n = matching catalysts
    """
    engine = create_async_engine(app_url, echo=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT set_config('app.user_id', :u, true), set_config('app.is_admin', :a, true)"),
                {"u": user_id, "a": is_admin},
            )
            rows = (await conn.execute(
                text("SELECT name FROM catalysts WHERE name LIKE :p"), {"p": f"%-{tag}"}
            )).scalars().all()
        return set(rows)
    finally:
        await engine.dispose()


_INSERT_SQL = text(
    "INSERT INTO catalysts (id, name, exchange_current_298k, hfr_growth_constant, "
    "initial_loading, peak_dissolution, contact_resistance, exchange_current_inf_60c, "
    "potential_step_dissolution, shutdown_degradation_factor, is_system, owner_id) "
    "VALUES (gen_random_uuid(), :name, 1e-10, 4e-7, 1.5, 6.4e-4, 0.03, 4e-8, 0.001, 0.99, "
    ":is_system, :owner_id)"
)


async def _run_as(app_url: str, *, user_id: str, is_admin: str, stmt, params: dict) -> int:
    """Execute `stmt` over an lcoh_app connection with GUCs set; commit; return rowcount.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    engine = create_async_engine(app_url, echo=False)
    try:
        async with engine.connect() as conn:
            await conn.execute(
                text("SELECT set_config('app.user_id', :u, true), set_config('app.is_admin', :a, true)"),
                {"u": user_id, "a": is_admin},
            )
            result = await conn.execute(stmt, params)
            await conn.commit()
            return result.rowcount
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# SELECT policy tests
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_user_sees_system_and_own_not_others(seeded) -> None:
    """Regular user A sees system row and own row but not user B's row.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = seeded
    names = await _names_visible_as(_APP_URL, user_id=str(a_id), is_admin="false", tag=tag)
    assert f"sys-{tag}" in names
    assert f"mine-{tag}" in names
    assert f"theirs-{tag}" not in names


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_admin_flag_sees_all(seeded) -> None:
    """Admin-flagged connection sees all three catalysts (system + both private).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = seeded
    names = await _names_visible_as(_APP_URL, user_id=str(a_id), is_admin="true", tag=tag)
    assert {f"sys-{tag}", f"mine-{tag}", f"theirs-{tag}"} <= names


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_no_context_sees_only_system(seeded) -> None:
    """Connection without user context (empty user_id) sees only system rows.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = seeded
    names = await _names_visible_as(_APP_URL, user_id="", is_admin="false", tag=tag)
    assert names == {f"sys-{tag}"}


# ---------------------------------------------------------------------------
# WRITE policy tests
# ---------------------------------------------------------------------------

@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_user_cannot_insert_system_row(seeded) -> None:
    """WITH CHECK: non-admin user may not INSERT a row with is_system=true.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, _b, tag = seeded
    with pytest.raises(DBAPIError):
        await _run_as(_APP_URL, user_id=str(a_id), is_admin="false", stmt=_INSERT_SQL,
                      params={"name": f"evilsys-{tag}", "is_system": True, "owner_id": None})


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_user_cannot_insert_foreign_owner(seeded) -> None:
    """WITH CHECK: owner_id on INSERT must equal app.user_id (cannot impersonate B).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = seeded
    with pytest.raises(DBAPIError):
        await _run_as(_APP_URL, user_id=str(a_id), is_admin="false", stmt=_INSERT_SQL,
                      params={"name": f"evilown-{tag}", "is_system": False, "owner_id": str(b_id)})


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_user_cannot_update_or_delete_others_row(seeded) -> None:
    """USING predicate hides B's row from A's UPDATE/DELETE (0 rows affected; row survives).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = seeded
    upd = await _run_as(_APP_URL, user_id=str(a_id), is_admin="false",
                        stmt=text("UPDATE catalysts SET initial_loading=9.9 WHERE name=:n"),
                        params={"n": f"theirs-{tag}"})
    assert upd == 0
    dele = await _run_as(_APP_URL, user_id=str(a_id), is_admin="false",
                         stmt=text("DELETE FROM catalysts WHERE name=:n"),
                         params={"n": f"theirs-{tag}"})
    assert dele == 0


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_user_cannot_escalate_own_row(seeded) -> None:
    """WITH CHECK blocks flipping own private row to system or reassigning it to another user.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, b_id, tag = seeded
    with pytest.raises(DBAPIError):  # WITH CHECK blocks flipping own row to system
        await _run_as(_APP_URL, user_id=str(a_id), is_admin="false",
                      stmt=text("UPDATE catalysts SET is_system=true, owner_id=NULL WHERE name=:n"),
                      params={"n": f"mine-{tag}"})
    with pytest.raises(DBAPIError):  # WITH CHECK blocks reassigning own row to user B
        await _run_as(_APP_URL, user_id=str(a_id), is_admin="false",
                      stmt=text("UPDATE catalysts SET owner_id=:b WHERE name=:n"),
                      params={"b": str(b_id), "n": f"mine-{tag}"})


@pytest.mark.skipif(not _APP_URL, reason="LCOH_APP_DATABASE_URL not set")
async def test_admin_context_can_write_system_row(seeded) -> None:
    """Admin context (is_admin='true') may INSERT and UPDATE system rows.

    Regression test: a simulating admin must retain RLS write authority
    (rls_is_admin=True) so admin routes keep working during tier-preview.
    The admin arm of the WITH CHECK policy allows is_system=true INSERTs
    and unrestricted UPDATEs.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    a_id, _b, tag = seeded
    # admin context (is_admin='true') may INSERT a system row (WITH CHECK admin arm)
    rc = await _run_as(_APP_URL, user_id=str(a_id), is_admin="true", stmt=_INSERT_SQL,
                       params={"name": f"adminsys-{tag}", "is_system": True, "owner_id": None})
    assert rc == 1
    # and may UPDATE an existing system row (seeded as sys-{tag})
    upd = await _run_as(_APP_URL, user_id=str(a_id), is_admin="true",
                        stmt=text("UPDATE catalysts SET initial_loading=2.2 WHERE name=:n"),
                        params={"n": f"sys-{tag}"})
    assert upd == 1
