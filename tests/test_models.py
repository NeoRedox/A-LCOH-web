"""Tests for SQLAlchemy models.
Validates model structure without requiring a live database.
"""
import uuid
from datetime import datetime

from app.models import Base, User, Session, Scenario, ScenarioStep, Job, Artifact, Catalyst, Membrane


def test_base_has_all_tables():
    """All declared models are registered in Base.metadata.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    expected = {
        "users", "sessions", "scenarios", "scenario_steps", "jobs", "artifacts",
        "catalysts", "membranes", "tiers", "subscriptions", "processed_webhook_events",
        "optimization_runs", "optimization_cases", "session_optimization_runs",
        "password_reset_tokens", "api_keys",
    }
    actual = set(Base.metadata.tables.keys())
    assert expected == actual


def test_user_model_columns():
    cols = {c.name for c in User.__table__.columns}
    assert "email" in cols
    assert "password_hash" in cols
    assert "plan_type" not in cols, "plan_type column was removed in billing migration"
    assert "is_active" in cols


def test_scenario_step_model_columns():
    cols = {c.name for c in ScenarioStep.__table__.columns}
    assert "step_number" in cols
    assert "input_draft" in cols
    assert "input_snapshot" in cols
    assert "output_summary" in cols
    assert "status" in cols


def test_scenario_model_has_kpi_columns():
    cols = {c.name for c in Scenario.__table__.columns}
    assert "final_lcoh_usd_per_kg" in cols
    assert "final_capex_usd" in cols
    assert "final_h2_kg_per_year" in cols


def test_artifact_model_columns():
    cols = {c.name for c in Artifact.__table__.columns}
    assert "artifact_type" in cols
    assert "file_path" in cols
    assert "is_current" in cols
    assert "sha256" in cols


def test_optimization_case_has_timing_columns():
    """OptimizationCase ORM model exposes started_at and completed_at.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.models.optimization_run import OptimizationCase
    cols = {c.name for c in OptimizationCase.__table__.columns}
    assert "started_at" in cols
    assert "completed_at" in cols


def test_api_key_model_columns_match_migration() -> None:
    """ApiKey ORM model exposes the columns added by the migration.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from app.models.api_key import ApiKey

    cols = {c.name for c in ApiKey.__table__.columns}
    assert cols == {
        "id", "user_id", "name", "key_prefix", "key_hash",
        "created_at", "last_used_at", "expires_at", "revoked_at",
    }
