"""Seed masivo para tests de volumen — A_LCOH.

Genera ~1M registros sintéticos en db-test para validar comportamiento bajo
cantidades grandes. Cadencia: mensual antes del test_volume.

NO se incluye en runs normales del kit — se invoca explícitamente:
  docker compose -f docker-compose.dev.yml --profile test run --rm test-runner \\
    python tests/volume/seed_massive.py

Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §6.1 #11

# Cyclomatic complexity: por función.
"""
from __future__ import annotations

import asyncio
import sys

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.config import get_settings


async def seed_users(session, count: int) -> None:
    """Inserta `count` usuarios sintéticos en batches de 1000.

    Para que esto funcione, necesita el modelo User real de A_LCOH.
    Si los nombres de campos cambian, ajustar.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(count)
    """
    from faker import Faker
    from app.models.user import User

    fake = Faker()
    batch = []
    for i in range(count):
        batch.append(User(
            email=f"vol_user_{i}@test.local",
            hashed_password="x" * 60,  # placeholder, no autentica
            full_name=fake.name(),
        ))
        if len(batch) == 1000:
            session.add_all(batch)
            await session.commit()
            batch = []
            if (i + 1) % 100_000 == 0:
                print(f"[seed_massive] insertados {i + 1} usuarios", file=sys.stderr)
    if batch:
        session.add_all(batch)
        await session.commit()


async def main() -> None:
    """# Cyclomatic complexity: 1"""
    settings = get_settings()
    print(f"[seed_massive] DB target: {settings.database_url}", file=sys.stderr)
    engine = create_async_engine(settings.database_url, echo=False)
    Sess = async_sessionmaker(engine, expire_on_commit=False)
    async with Sess() as s:
        await seed_users(s, 1_000_000)
    print("[seed_massive] completado.", file=sys.stderr)


if __name__ == "__main__":
    asyncio.run(main())
