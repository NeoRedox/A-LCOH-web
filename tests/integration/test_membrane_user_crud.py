"""Integration tests for user-facing membrane CRUD (private items).

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings
from app.db import get_db
from app.dependencies.auth import get_current_user
from app.dependencies.billing import require_paid
from app.main import app
from app.models.membrane import Membrane
from app.models.user import User

# httpx 0.28+ requires data= to be a Mapping; repeated keys use list values.
# encode_urlencoded_data expands list values into multiple key=value pairs.
_MEM_FORM: dict[str, str | list[str]] = {
    "name": "PrivMem",
    "initial_thickness_cm": "0.0125",
    "density_g_per_cm3": "1.97",
    "frr_temp": ["333", "343"],
    "frr_cd": ["1", "2"],
    "frr_val": ["3.5e-7", "2.1e-7"],
}


@pytest.fixture
async def db_session():
    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    SessionLocal = async_sessionmaker(engine, expire_on_commit=False)
    async with SessionLocal() as session:
        try:
            yield session
        finally:
            await session.rollback()
    await engine.dispose()


async def _user(db, *, admin: bool = False) -> User:
    u = User(
        email=f"u-{uuid.uuid4()}@test.local",
        password_hash="$2b$12$dummyhashfortestonlynotrealdummyhashfortestonlynotrealab",
        is_active=True, is_admin=admin,
    )
    db.add(u)
    await db.flush()
    return u


def _client(db_session, user):
    async def _get_db():
        yield db_session
    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[require_paid] = lambda: user
    return ASGITransport(app=app)


async def test_paid_user_create_membrane_sets_owner(db_session) -> None:
    user = await _user(db_session)
    # Unique per-run name: the save route commits, so a fixed name would collide
    # with prior runs in db-test and break scalar_one() (codebase convention:
    # committing-route tests use unique identifiers).
    unique_name = f"PrivMem-{uuid.uuid4().hex[:8]}"
    mem_form = {**_MEM_FORM, "name": unique_name}
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post("/membranes/save", data=mem_form)
        assert r.status_code == 303
        row = (await db_session.execute(
            select(Membrane).where(Membrane.name == unique_name)
        )).scalar_one()
        assert row.owner_id == user.id
        assert row.is_system is False
        assert len(row.frr_data) == 2
    finally:
        app.dependency_overrides.clear()


async def test_user_cannot_delete_system_membrane(db_session) -> None:
    user = await _user(db_session)
    mem = Membrane(name=f"SysMem-{uuid.uuid4().hex[:8]}", initial_thickness_cm=0.0125, density_g_per_cm3=1.97,
                   frr_data=[{"temperature_k": 333, "current_density": 1, "frr": 3.5e-7}],
                   owner_id=None, is_system=True)
    db_session.add(mem)
    await db_session.flush()
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post(f"/membranes/{mem.id}/delete")
        assert r.status_code == 303
        assert "error=forbidden" in r.headers["location"]
    finally:
        app.dependency_overrides.clear()


async def test_owner_can_delete_own_membrane(db_session) -> None:
    user = await _user(db_session)
    mem = Membrane(name=f"DelMem-{uuid.uuid4().hex[:8]}", initial_thickness_cm=0.0125,
                   density_g_per_cm3=1.97,
                   frr_data=[{"temperature_k": 333, "current_density": 1, "frr": 3.5e-7}],
                   owner_id=user.id, is_system=False)
    db_session.add(mem)
    await db_session.flush()
    mem_id = mem.id
    transport = _client(db_session, user)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post(f"/membranes/{mem_id}/delete")
        assert r.status_code == 303
        assert (await db_session.get(Membrane, mem_id)) is None
    finally:
        app.dependency_overrides.clear()


async def test_user_cannot_edit_other_users_membrane(db_session) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    owner = await _user(db_session)
    other = await _user(db_session)
    mem = Membrane(name=f"TheirsMem-{uuid.uuid4().hex[:8]}", initial_thickness_cm=0.0125,
                   density_g_per_cm3=1.97,
                   frr_data=[{"temperature_k": 333, "current_density": 1, "frr": 3.5e-7}],
                   owner_id=owner.id, is_system=False)
    db_session.add(mem)
    await db_session.flush()
    mem_id = mem.id
    transport = _client(db_session, other)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            data = {**_MEM_FORM, "membrane_id": str(mem_id)}
            r = await c.post("/membranes/save", data=data)
        assert r.status_code == 303
        assert "error=forbidden" in r.headers["location"]
    finally:
        app.dependency_overrides.clear()


async def test_user_cannot_delete_other_users_membrane(db_session) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    owner = await _user(db_session)
    other = await _user(db_session)
    mem = Membrane(name=f"NotYoursMem-{uuid.uuid4().hex[:8]}", initial_thickness_cm=0.0125,
                   density_g_per_cm3=1.97,
                   frr_data=[{"temperature_k": 333, "current_density": 1, "frr": 3.5e-7}],
                   owner_id=owner.id, is_system=False)
    db_session.add(mem)
    await db_session.flush()
    mem_id = mem.id
    transport = _client(db_session, other)
    try:
        async with AsyncClient(transport=transport, base_url="http://t",
                               follow_redirects=False) as c:
            r = await c.post(f"/membranes/{mem_id}/delete")
        assert r.status_code == 303
        assert "error=forbidden" in r.headers["location"]
        assert (await db_session.get(Membrane, mem_id)) is not None  # not deleted
    finally:
        app.dependency_overrides.clear()
