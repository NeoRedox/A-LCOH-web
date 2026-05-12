"""Integration tests for /api/v1/sessions/{id}/steps/*.

# Cyclomatic complexity: 1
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


@pytest.fixture
def client_with_db(db_session):
    async def _override_get_db():
        yield db_session
    app.dependency_overrides[get_db] = _override_get_db
    yield ASGITransport(app=app)
    app.dependency_overrides.clear()


async def _premium_user_with_token(db) -> tuple[User, str]:
    user = User(
        email=f"prem-{uuid.uuid4()}@test.local",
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


async def test_run_step1_returns_202_and_marks_running(
    db_session, client_with_db, monkeypatch,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    monkeypatch.setattr(
        "app.routers.api.steps._launch_engine",
        lambda *a, **k: None,
    )
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        created = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()
        sid = created["id"]
        r = await c.post(
            f"/api/v1/sessions/{sid}/steps/1/run",
            json={"profile_type": "Flat",
                  "plant_design_capacity_kw": 5000},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 202, r.text
    body = r.json()
    assert body["status"] == "running"
    assert body["step_number"] == 1


async def test_run_step2_without_step1_committed_returns_409(
    db_session, client_with_db, monkeypatch,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    monkeypatch.setattr(
        "app.routers.api.steps._launch_engine", lambda *a, **k: None,
    )
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()["id"]
        r = await c.post(
            f"/api/v1/sessions/{sid}/steps/2/run",
            json={"membrane_name": "M", "catalyst_name": "C"},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 409, r.text


# ── Task 8: result poll ─────────────────────────────────────────────────────

async def test_result_pending_when_never_run(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()["id"]
        r = await c.get(
            f"/api/v1/sessions/{sid}/steps/1/result",
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "pending"
    assert body["result"] is None


async def test_result_done_returns_output_summary(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()["id"]

    # Mark step1 done with synthetic output_summary via direct DB write
    from app.models.scenario_step import ScenarioStep
    from sqlalchemy import select
    import uuid as _uuid

    res = await db_session.execute(
        select(ScenarioStep).where(
            ScenarioStep.scenario_id == _uuid.UUID(sid),
            ScenarioStep.step_number == 1,
        )
    )
    step = res.scalar_one()
    step.status = "done"
    step.output_summary = {"avg_power_kw": 4200}
    await db_session.commit()

    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        r = await c.get(
            f"/api/v1/sessions/{sid}/steps/1/result",
            headers={"Authorization": f"Bearer {token}"},
        )
    body = r.json()
    assert body["status"] == "done"
    assert body["result"]["avg_power_kw"] == 4200


# ── Task 9: commit ──────────────────────────────────────────────────────────

async def test_commit_locks_step(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()["id"]

    # Mark step1 done with synthetic input_draft + output_summary
    from app.models.scenario_step import ScenarioStep
    from sqlalchemy import select
    import uuid as _uuid
    res = await db_session.execute(
        select(ScenarioStep).where(
            ScenarioStep.scenario_id == _uuid.UUID(sid),
            ScenarioStep.step_number == 1,
        )
    )
    step = res.scalar_one()
    step.status = "done"
    step.input_draft = {"profile_type": "Flat",
                        "plant_design_capacity_kw": 1000}
    step.output_summary = {"x": 1}
    await db_session.commit()

    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        r = await c.post(
            f"/api/v1/sessions/{sid}/steps/1/commit", json={},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "locked"


async def test_commit_rejects_non_done_step(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()["id"]
        r = await c.post(
            f"/api/v1/sessions/{sid}/steps/1/commit", json={},
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 409, r.text


# ── Task 10: CSV upload ─────────────────────────────────────────────────────

async def test_csv_upload_attaches_artifact(
    db_session, client_with_db,
) -> None:
    user, token = await _premium_user_with_token(db_session)
    async with AsyncClient(transport=client_with_db, base_url="http://t") as c:
        sid = (await c.post(
            "/api/v1/sessions", json={"name": "s"},
            headers={"Authorization": f"Bearer {token}"},
        )).json()["id"]
        files = {"file": ("p.csv", b"hour,power_kw\n0,100\n1,200\n", "text/csv")}
        r = await c.post(
            f"/api/v1/sessions/{sid}/steps/1/profile-csv",
            files=files,
            headers={"Authorization": f"Bearer {token}"},
        )
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "uploaded", "filename": "p.csv"}
