# app/services/optimization_preflight.py
"""Synchronous preflight validation for optimization start.

Catches predictable errors in <200ms so we never create OptimizationRun
rows just to have them fail silently 10 minutes later.

# Cyclomatic complexity: per-function documented
# Algorithmic complexity: O(S) where S=len(scenario_ids)
"""
from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.core.errors import UserFacingError, sanitize_exception
from app.models.enums import OptimizationErrorCode

_logger = logging.getLogger(__name__)
from app.models.artifact import Artifact
from app.models.scenario import Scenario
from app.models.user import User
from app.services.concurrency_service import user_active_optimization
from app.services.mesh_generator import OptimizationConfig


@dataclass(frozen=True)
class PreflightReport:
    is_valid: bool
    error_code: Optional[OptimizationErrorCode]
    error_details: dict[str, Any]
    estimated_cases: int
    estimated_seconds: int


async def run_preflight(
    session_id: uuid.UUID,
    user: User,
    scenario_ids: list[uuid.UUID],
    config: OptimizationConfig,
    db: AsyncSession,
) -> PreflightReport:
    """Validate everything before creating any DB rows.

    Fails fast on the first error.

    # Cyclomatic complexity: 8
    # Algorithmic complexity: O(S) where S = len(scenario_ids)
    """
    # 1. User lock
    active = await user_active_optimization(db, user.id)
    if active is not None:
        return _fail(OptimizationErrorCode.USER_LOCK_ACTIVE, {"active_run_id": str(active.get("id", ""))})

    # 2. Tier cap (user.active_tier is set by caller; None means unlimited)
    active_tier = getattr(user, "active_tier", None)
    max_s = getattr(active_tier, "max_scenarios", None) if active_tier else None
    if max_s is not None and len(scenario_ids) > max_s:
        tier_slug = getattr(active_tier, "slug", "unknown")
        return _fail(OptimizationErrorCode.TIER_CAP_EXCEEDED, {
            "tier_slug": tier_slug,
            "max_allowed": max_s,
            "requested": len(scenario_ids),
            "upgrade_url": "/account",
        })

    # 3-5. Scenario-level checks
    code, details = await _check_scenarios(db, user.id, session_id, scenario_ids)
    if code is not None:
        return _fail(code, details)

    # 6. Config validation
    try:
        if hasattr(config, 'validate'):
            config.validate()
    except Exception as exc:
        # Only let UserFacingError messages reach the user verbatim; everything
        # else gets a generic message + reference id so internals don't leak.
        reason = (
            exc.message if isinstance(exc, UserFacingError)
            else sanitize_exception(exc, _logger, context={"op": "preflight_config"})[0]
        )
        return _fail(OptimizationErrorCode.INVALID_STEP_CONFIG, {"reason": reason})

    # 7. Cases cap
    per_scenario = _estimate_per_scenario(config)
    total_cases = per_scenario * len(scenario_ids)
    settings = get_settings()
    if total_cases > settings.max_cases_per_session:
        return _fail(OptimizationErrorCode.CASES_CAP_EXCEEDED, {
            "estimated_cases": total_cases, "hard_cap": settings.max_cases_per_session,
        })

    avg_secs = getattr(settings, "avg_case_seconds", 5) or 5
    return PreflightReport(
        is_valid=True, error_code=None, error_details={},
        estimated_cases=total_cases,
        estimated_seconds=total_cases * int(avg_secs),
    )


async def _check_scenarios(
    db: AsyncSession,
    user_id: uuid.UUID,
    session_id: uuid.UUID,
    scenario_ids: list[uuid.UUID],
) -> tuple[Optional[OptimizationErrorCode], dict[str, Any]]:
    """Check ownership, step completion, and CSV presence.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(S) one query loads all scenarios + their steps
    """
    stmt = (
        select(Scenario)
        .where(
            Scenario.id.in_(scenario_ids),
            Scenario.user_id == user_id,
            Scenario.session_id == session_id,
            Scenario.deleted_at.is_(None),
        )
        .options(selectinload(Scenario.steps))
    )
    res = await db.execute(stmt)
    scenarios = {s.id: s for s in res.scalars().all()}
    for sid in scenario_ids:
        sc = scenarios.get(sid)
        if sc is None:
            # Always include scenario_name so get_error_message's .format(**details)
            # doesn't raise KeyError and leak the raw "{scenario_name}" placeholder.
            return OptimizationErrorCode.SCENARIO_NOT_READY, {
                "scenario_id": str(sid),
                "scenario_name": f"(unknown / {sid})",
                "reason": "not found or not owned",
            }
        # App has 6 wizard steps; all must be finalized.
        # Source of truth: scenario.status == "finished" (set only by the
        # wizard's commit-step-6 path or by the optimization promoter). If
        # that flag is set, trust it — step rows may carry transient states
        # like "ready_to_commit" from earlier wizard interactions without
        # invalidating the sealed scenario. Otherwise fall back to the
        # per-step check ("locked" for user commits, "committed" for legacy
        # derived scenarios from before the locked/committed unification).
        if sc.status != "finished":
            _step_done = {"locked", "committed"}
            if len(sc.steps) < 6 or not all(s.status in _step_done for s in sc.steps):
                return OptimizationErrorCode.SCENARIO_NOT_READY, {
                    "scenario_id": str(sid), "scenario_name": sc.name,
                }
        step1 = next((s for s in sc.steps if s.step_number == 1), None)
        if step1 and (step1.input_snapshot or {}).get("profile_kind") == "customized":
            csv = await _get_csv_artifact(db, sid)
            if csv is None:
                return OptimizationErrorCode.MISSING_CSV_PROFILE, {
                    "scenario_id": str(sid), "scenario_name": sc.name,
                }
    return None, {}


async def _get_csv_artifact(
    db: AsyncSession, scenario_id: uuid.UUID,
) -> Optional[Artifact]:
    """Load the CSV profile artifact for a scenario, or None if missing.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    stmt = select(Artifact).where(
        Artifact.scenario_id == scenario_id,
        Artifact.artifact_type == "csv",  # actual column name in Artifact model
    ).limit(1)
    res = await db.execute(stmt)
    return res.scalar_one_or_none()


def _estimate_per_scenario(config: OptimizationConfig) -> int:
    """Estimate number of cases per scenario based on config.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    membrane_count = len(getattr(config, "membrane_candidates", [1]))
    pressure_count = len(getattr(config, "pressure_range_bar", [1]))
    mesh = getattr(config, "mesh_points", 1)
    return membrane_count * pressure_count * mesh


def _fail(
    code: OptimizationErrorCode, details: dict[str, Any],
) -> PreflightReport:
    """Build a failed PreflightReport.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return PreflightReport(
        is_valid=False, error_code=code, error_details=details,
        estimated_cases=0, estimated_seconds=0,
    )
