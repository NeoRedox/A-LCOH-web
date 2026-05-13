"""Helper to block destructive operations in HML/PROD.

Import at boot in `app/main.py` BEFORE configuring SQLAlchemy or Alembic.
Implements §4.3 of the pipeline spec.

Spec: /srv/docker/admin/docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §4.3

# Cyclomatic complexity: per function.
"""
from __future__ import annotations

import os
from typing import Literal

Environment = Literal["dev", "hml", "prod"]


def get_environment() -> Environment:
    """Read ENVIRONMENT (with LCOH_ENVIRONMENT as fallback) and validate.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    val = (os.environ.get("ENVIRONMENT") or os.environ.get("LCOH_ENVIRONMENT") or "").lower()
    if val not in ("dev", "hml", "prod"):
        raise RuntimeError(
            f"ENVIRONMENT invalid or missing: {val!r}. "
            "Must be 'dev', 'hml' or 'prod'."
        )
    return val  # type: ignore[return-value]


def assert_dev_only(operation: str) -> None:
    """Abort if the operation is attempted outside DEV.

    Use in code that runs drop_all, downgrade, truncate, flushdb, etc. —
    anything irreversible. If the operator really needs to run the
    operation in HML/PROD, they must do it manually with explicit
    authorization per CLAUDE.md.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    env = get_environment()
    if env != "dev":
        raise RuntimeError(
            f"OPERATION BLOCKED: '{operation}' only allowed in ENVIRONMENT=dev "
            f"(current: {env!r}). If you really need to run it in {env}, "
            "do it manually with explicit authorization per CLAUDE.md."
        )


def install_sqlalchemy_guard(metadata) -> None:
    """Monkey-patch Base.metadata.drop_all to block outside dev.

    Call ONCE at boot (typically in app/main.py) passing Base.metadata.
    Any later call to metadata.drop_all() in HML/PROD aborts before
    touching the DB.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    original_drop_all = metadata.drop_all

    def guarded_drop_all(*args, **kwargs):
        """# Cyclomatic complexity: 1"""
        assert_dev_only("Base.metadata.drop_all")
        return original_drop_all(*args, **kwargs)

    metadata.drop_all = guarded_drop_all  # type: ignore[method-assign]
