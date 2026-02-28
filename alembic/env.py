"""Alembic async migration environment.

Configures Alembic to use the async PostgreSQL engine defined in
app.config.Settings.  The sqlalchemy.url from alembic.ini is intentionally
blank; it is overridden here at runtime so credentials live only in env vars.

# Cyclomatic complexity: see individual functions below.
"""

import asyncio
from logging.config import fileConfig
from typing import Optional

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from app.config import get_settings

# Alembic Config object — provides access to alembic.ini values.
config = context.config

# Set up Python logging from the .ini file.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# TODO 2026-02-28: Import Base.metadata from app.models when models are
# created (Task 9).  Until then target_metadata stays None, which means
# autogenerate will not detect model changes.
target_metadata = None

# ---------------------------------------------------------------------------
# Override sqlalchemy.url with the value from app settings (env var).
# ---------------------------------------------------------------------------
settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Emits SQL to stdout instead of connecting to the database.  Useful for
    generating migration scripts without a live DB.

    # Cyclomatic complexity: 1
    """
    url: str = config.get_main_option("sqlalchemy.url", "")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Execute migrations against the provided *synchronous* connection.

    Called from within the async engine's `run_sync` callback.

    # Cyclomatic complexity: 1
    """
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create an async engine and run migrations inside its connection.

    # Cyclomatic complexity: 1
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode with an async engine.

    # Cyclomatic complexity: 1
    """
    asyncio.run(run_async_migrations())


# ---------------------------------------------------------------------------
# Entrypoint: choose offline or online mode.
# ---------------------------------------------------------------------------
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
