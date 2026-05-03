"""Tests de volumen — A_LCOH.

Marker `@pytest.mark.volume` — NO corren con `pytest tests/` normal.
Se invocan explícitamente: `pytest tests/volume/ -m volume`.
Pre-requisito: seed_massive.py ejecutado para tener ~1M usuarios.

Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §6.1 #11

# Cyclomatic complexity: por test.
"""
from __future__ import annotations

import time

import pytest


@pytest.mark.volume
@pytest.mark.asyncio
async def test_listado_usuarios_responde_bajo_volumen():
    """Con ~1M de usuarios sembrados, count y listado paginado deben ser <3s.

    # Cyclomatic complexity: 1
    """
    from sqlalchemy import func, select
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from app.config import get_settings
    from app.models.user import User

    settings = get_settings()
    engine = create_async_engine(settings.database_url, echo=False)
    Sess = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with Sess() as s:
            start = time.monotonic()
            result = await s.execute(select(func.count(User.id)))
            count = result.scalar() or 0
            elapsed_count = time.monotonic() - start

            start = time.monotonic()
            await s.execute(select(User).limit(50).offset(500_000))
            elapsed_page = time.monotonic() - start

            assert count > 100_000, (
                f"Esperaba >100k usuarios sembrados, hay {count}. "
                "Correr seed_massive.py primero."
            )
            assert elapsed_count < 3.0, f"COUNT(*) tardó {elapsed_count:.2f}s"
            assert elapsed_page < 3.0, f"Listado paginado tardó {elapsed_page:.2f}s"
    finally:
        await engine.dispose()
