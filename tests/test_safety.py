"""EFTDD coverage for `app/safety.py`.

The safety module is the technical guardrail against destructive operations
in HML/PROD (CLAUDE.md §"alembic downgrade" incident + §"Refuerzo
arquitectónico mayo 2026"). A regression here means a future `drop_all`
or downgrade could run unimpeded on a non-dev environment.

Tests cover:
 - `get_environment`: parses both ENVIRONMENT and LCOH_ENVIRONMENT, rejects
   invalid values, case-insensitive.
 - `assert_dev_only`: passes in dev, raises in hml/prod, includes the
   operation name in the error.
 - `install_sqlalchemy_guard`: wraps `metadata.drop_all` so subsequent
   calls in hml/prod abort before touching the DB.

# Cyclomatic complexity: each test = 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app import safety


# ---------------------------------------------------------------------------
# get_environment
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("env_value", ["dev", "DEV", "Dev"])
def test_get_environment_accepts_dev_case_insensitive(monkeypatch, env_value: str) -> None:
    """Case-insensitive match for 'dev' — locks the lowercasing behaviour.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", env_value)
    monkeypatch.delenv("LCOH_ENVIRONMENT", raising=False)
    assert safety.get_environment() == "dev"


@pytest.mark.parametrize("env_value", ["hml", "prod"])
def test_get_environment_accepts_hml_and_prod(monkeypatch, env_value: str) -> None:
    """# Cyclomatic complexity: 1. Algorithmic complexity: O(1)."""
    monkeypatch.setenv("ENVIRONMENT", env_value)
    monkeypatch.delenv("LCOH_ENVIRONMENT", raising=False)
    assert safety.get_environment() == env_value


def test_get_environment_falls_back_to_lcoh_environment(monkeypatch) -> None:
    """`LCOH_ENVIRONMENT` is honored when `ENVIRONMENT` is unset. Locks
    the dual-key contract from safety.py:24.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.setenv("LCOH_ENVIRONMENT", "prod")
    assert safety.get_environment() == "prod"


def test_get_environment_prefers_environment_over_lcoh_environment(monkeypatch) -> None:
    """When both env vars are set, `ENVIRONMENT` wins (it is read first).
    Documenting this avoids silent surprises in deployments that set both.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", "dev")
    monkeypatch.setenv("LCOH_ENVIRONMENT", "prod")
    assert safety.get_environment() == "dev"


@pytest.mark.parametrize("invalid", ["", "stage", "test", "DEVELOPMENT", "production"])
def test_get_environment_rejects_invalid_values(monkeypatch, invalid: str) -> None:
    """Anything that isn't exactly dev/hml/prod (after lowercasing) raises.
    Critical: a typo like 'prodd' must NOT be silently accepted.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", invalid)
    monkeypatch.delenv("LCOH_ENVIRONMENT", raising=False)
    with pytest.raises(RuntimeError, match="ENVIRONMENT invalid or missing"):
        safety.get_environment()


def test_get_environment_unset_raises(monkeypatch) -> None:
    """Both env vars unset → RuntimeError. Locks the fail-loud contract.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    monkeypatch.delenv("LCOH_ENVIRONMENT", raising=False)
    with pytest.raises(RuntimeError, match="ENVIRONMENT invalid or missing"):
        safety.get_environment()


# ---------------------------------------------------------------------------
# assert_dev_only
# ---------------------------------------------------------------------------

def test_assert_dev_only_passes_in_dev(monkeypatch) -> None:
    """Dev passes without raising. The non-event path.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", "dev")
    safety.assert_dev_only("Base.metadata.drop_all")  # must not raise


@pytest.mark.parametrize("env", ["hml", "prod"])
def test_assert_dev_only_blocks_in_hml_and_prod(monkeypatch, env: str) -> None:
    """The point of the module: non-dev refuses destructive operations,
    naming the operation in the error so the operator knows what was
    blocked. Critical regression target.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", env)
    with pytest.raises(RuntimeError, match=f"(?s)OPERATION BLOCKED.*alembic_downgrade.*{env}"):
        safety.assert_dev_only("alembic_downgrade")


def test_assert_dev_only_error_mentions_authorization_path(monkeypatch) -> None:
    """The error message must point to CLAUDE.md so operators know the
    escape hatch. Locks the documentation contract.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", "prod")
    with pytest.raises(RuntimeError, match="CLAUDE.md"):
        safety.assert_dev_only("DROP TABLE tiers")


# ---------------------------------------------------------------------------
# install_sqlalchemy_guard
# ---------------------------------------------------------------------------

def test_install_sqlalchemy_guard_calls_original_in_dev(monkeypatch) -> None:
    """In dev, the wrapped `drop_all` must still call through to the real
    SQLAlchemy implementation with the original args/kwargs intact.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", "dev")
    original = MagicMock(return_value="ok")
    metadata = SimpleNamespace(drop_all=original)
    safety.install_sqlalchemy_guard(metadata)
    result = metadata.drop_all("bind-arg", checkfirst=True)
    original.assert_called_once_with("bind-arg", checkfirst=True)
    assert result == "ok"


@pytest.mark.parametrize("env", ["hml", "prod"])
def test_install_sqlalchemy_guard_blocks_drop_all_outside_dev(monkeypatch, env: str) -> None:
    """Once installed, `metadata.drop_all()` in hml/prod aborts BEFORE
    the original is invoked. The DB is never touched.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("ENVIRONMENT", env)
    original = MagicMock()
    metadata = SimpleNamespace(drop_all=original)
    safety.install_sqlalchemy_guard(metadata)
    with pytest.raises(RuntimeError, match="OPERATION BLOCKED"):
        metadata.drop_all()
    original.assert_not_called()
