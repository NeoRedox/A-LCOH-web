"""Test integration mínimo — verifica que la DB de tests es alcanzable.

Esto valida el aislamiento físico Postgres: db-test (tmpfs en a_lcoh_test_net)
debe ser accesible desde test-runner via LCOH_DATABASE_URL configurada en compose.

# Cyclomatic complexity: por test
"""
from __future__ import annotations

import os

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine


@pytest.mark.asyncio
async def test_db_test_alcanzable_y_responde():
    """Conecta a db-test y ejecuta SELECT 1.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db_url = os.environ.get("LCOH_DATABASE_URL", "")
    assert db_url, "LCOH_DATABASE_URL no está seteada en el entorno de tests"
    assert "db-test" in db_url or "lcoh_test" in db_url, (
        f"DATABASE_URL no apunta a la DB de tests: {db_url}. "
        "Verificar que test-runner del compose use db-test, no db-dev."
    )

    engine = create_async_engine(db_url, echo=False)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(text("SELECT 1"))
            row = result.first()
            assert row is not None
            assert row[0] == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_environment_es_dev_en_tests():
    """ENVIRONMENT debe ser 'dev' dentro del test-runner (no hml/prod).

    # Cyclomatic complexity: 1
    """
    from app.safety import get_environment
    assert get_environment() == "dev"
