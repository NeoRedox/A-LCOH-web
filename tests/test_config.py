"""Tests for the Settings configuration dataclass.

Unit tests exercising env-var reads and default fallbacks — no I/O or DB.
"""
from __future__ import annotations

from app.config import Settings


def test_settings_reads_performance_env_vars(monkeypatch):
    """avg_case_seconds, worker_concurrency, and caps read from env.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    monkeypatch.setenv("LCOH_AVG_CASE_SECONDS", "11.5")
    monkeypatch.setenv("LCOH_WORKER_CONCURRENCY", "6")
    monkeypatch.setenv("LCOH_MAX_CASES_PER_SCENARIO", "900")
    monkeypatch.setenv("LCOH_MAX_CASES_PER_SESSION", "2700")
    monkeypatch.setenv("LCOH_WARN_CASES_THRESHOLD", "400")
    s = Settings()
    assert s.avg_case_seconds == 11.5
    assert s.worker_concurrency == 6
    assert s.max_cases_per_scenario == 900
    assert s.max_cases_per_session == 2700
    assert s.warn_cases_threshold == 400


def test_settings_defaults_when_env_missing(monkeypatch):
    """Hardcoded defaults are used when env vars are absent.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    for var in ["LCOH_AVG_CASE_SECONDS", "LCOH_WORKER_CONCURRENCY",
                "LCOH_MAX_CASES_PER_SCENARIO", "LCOH_MAX_CASES_PER_SESSION",
                "LCOH_WARN_CASES_THRESHOLD"]:
        monkeypatch.delenv(var, raising=False)
    s = Settings()
    assert s.avg_case_seconds == 13.0
    assert s.worker_concurrency == 8
    assert s.max_cases_per_scenario == 1000
    assert s.max_cases_per_session == 3000
    assert s.warn_cases_threshold == 500


def test_stripe_secret_key_defaults_empty() -> None:
    """LCOH_STRIPE_SECRET_KEY defaults to empty string.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import os
    os.environ.pop("LCOH_STRIPE_SECRET_KEY", None)
    from app.config import get_settings
    assert get_settings().stripe_secret_key == ""


def test_stripe_webhook_secret_defaults_empty() -> None:
    """LCOH_STRIPE_WEBHOOK_SECRET defaults to empty string.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import os
    os.environ.pop("LCOH_STRIPE_WEBHOOK_SECRET", None)
    from app.config import get_settings
    assert get_settings().stripe_webhook_secret == ""


def test_stripe_publishable_key_defaults_empty() -> None:
    """LCOH_STRIPE_PUBLISHABLE_KEY defaults to empty string.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    import os
    os.environ.pop("LCOH_STRIPE_PUBLISHABLE_KEY", None)
    from app.config import get_settings
    assert get_settings().stripe_publishable_key == ""


def test_migration_database_url_falls_back_to_database_url(monkeypatch) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    from app.config import Settings
    monkeypatch.delenv("LCOH_MIGRATION_DATABASE_URL", raising=False)
    monkeypatch.setenv("LCOH_DATABASE_URL", "postgresql+asyncpg://x:y@h/db")
    s = Settings()
    assert s.migration_database_url == s.database_url


def test_migration_database_url_prefers_env(monkeypatch) -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    from app.config import Settings
    monkeypatch.setenv("LCOH_DATABASE_URL", "postgresql+asyncpg://app:app@h/db")
    monkeypatch.setenv("LCOH_MIGRATION_DATABASE_URL", "postgresql+asyncpg://owner:owner@h/db")
    s = Settings()
    assert "owner" in s.migration_database_url
