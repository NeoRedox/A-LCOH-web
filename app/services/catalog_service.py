"""Catalog domain service — pure parsing/validation + visibility/ownership rules
for catalysts and membranes shared by admin and user-facing routes.

Pure functions (no I/O): parse_*_form, visible_clause, visible_select, assert_can_mutate.
DB-touching helper: assert_name_available.
"""
from __future__ import annotations

import uuid
from typing import Any, Mapping, Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

CATALYST_FLOAT_FIELDS: tuple[str, ...] = (
    "exchange_current_298k", "hfr_growth_constant", "initial_loading",
    "peak_dissolution", "contact_resistance", "exchange_current_inf_60c",
    "potential_step_dissolution", "shutdown_degradation_factor",
    # Cost fields — required so a catalyst's price always enters the CAPEX/LCOH
    # calculation (see docs/superpowers/specs/2026-05-26-catalyst-pricing-design.md).
    "cost_usd_per_g", "recycling_fraction",
)
CATALYST_OPTIONAL_FLOAT_FIELDS: tuple[str, ...] = (
    "grc_thickness_cm3_per_mg", "grc_kinetic_constant",
)


class CatalogValidationError(Exception):
    """User-correctable input error (bad/missing field). Maps to ?error=code.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class CatalogForbiddenError(Exception):
    """User attempted to mutate an item they do not own. Maps to ?error=forbidden.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """


def _to_float(form: Mapping[str, Any], key: str) -> float:
    """Parse a required float field or raise CatalogValidationError.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    raw = form.get(key, "")
    try:
        return float(raw)
    except (TypeError, ValueError):
        raise CatalogValidationError("invalid_number")


def parse_catalyst_form(form: Mapping[str, Any]) -> dict[str, Any]:
    """Validate + coerce catalyst form fields into a model-ready dict.

    Trims name; rejects empty name and non-numeric floats. Optional GRC fields
    become None when blank. ``recycling_fraction`` must lie within [0, 1].

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(F) where F is number of fields
    """
    name = str(form.get("name", "")).strip()
    if not name:
        raise CatalogValidationError("missing_name")
    data: dict[str, Any] = {"name": name}
    for field in CATALYST_FLOAT_FIELDS:
        data[field] = _to_float(form, field)
    for field in CATALYST_OPTIONAL_FLOAT_FIELDS:
        raw = str(form.get(field, "")).strip()
        data[field] = float(raw) if raw else None
    if not 0.0 <= data["recycling_fraction"] <= 1.0:
        raise CatalogValidationError("bad_recycling")
    return data


def parse_membrane_form(
    form: Mapping[str, Any],
    *,
    frr_temp: Sequence[str],
    frr_cd: Sequence[str],
    frr_val: Sequence[str],
) -> dict[str, Any]:
    """Validate + coerce membrane form fields (incl. FRR grid) into a dict.

    FRR rows where any of the three cells is blank are skipped (mirrors the
    existing admin behaviour). Requires at least one complete FRR row.

    # Cyclomatic complexity: 6
    # Algorithmic complexity: O(R) where R is number of FRR rows
    """
    name = str(form.get("name", "")).strip()
    if not name:
        raise CatalogValidationError("missing_name")
    frr_data: list[dict[str, float]] = []
    for t, cd, f in zip(frr_temp, frr_cd, frr_val):
        if t and cd and f:
            try:
                frr_data.append({
                    "temperature_k": float(t),
                    "current_density": float(cd),
                    "frr": float(f),
                })
            except ValueError:
                raise CatalogValidationError("invalid_number")
    if not frr_data:
        raise CatalogValidationError("missing_frr")
    return {
        "name": name,
        "initial_thickness_cm": _to_float(form, "initial_thickness_cm"),
        "density_g_per_cm3": _to_float(form, "density_g_per_cm3"),
        "frr_data": frr_data,
    }


def visible_clause(
    model: Any, *, owner_id: uuid.UUID, allowed_slugs: Sequence[str]
) -> ColumnElement[bool]:
    """Boolean clause: system items allowed by tier OR the user's own private items.

    Use for non-admin (or admin-simulating) listing/lookup. Admins bypass this.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return or_(
        and_(
            model.is_system.is_(True),
            or_(model.min_tier_slug.is_(None), model.min_tier_slug.in_(allowed_slugs)),
        ),
        model.owner_id == owner_id,
    )


def visible_select(
    model: Any,
    *,
    user: Any,
    request: Any,
    allowed_slugs: Sequence[str] | None = None,
) -> Any:
    """Build an ownership-scoped SELECT over `model` for list/dropdown use.

    Admin (non-simulating) → unfiltered (ordered by name). Otherwise →
    visible_clause(model, owner_id=user.id, allowed_slugs=allowed_slugs). Tier
    gating stays caller-provided. Centralizes the admin-bypass + visible_clause
    pattern previously duplicated across the catalysts/membranes list routes and
    the wizard step-2 block.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    is_simulating = getattr(request.state, "is_simulating", False)
    if getattr(user, "is_admin", False) and not is_simulating:
        return select(model).order_by(model.name)
    slugs = allowed_slugs or []
    return select(model).where(
        visible_clause(model, owner_id=user.id, allowed_slugs=slugs)
    ).order_by(model.name)


def assert_can_mutate(record: Any, user: Any) -> None:
    """Raise CatalogForbiddenError unless user may edit/delete this record.

    Admin may mutate anything. A non-admin may only mutate their own private item.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    if getattr(user, "is_admin", False):
        return
    if (not record.is_system) and record.owner_id == user.id:
        return
    raise CatalogForbiddenError()


async def assert_name_available(
    db: AsyncSession,
    model: Any,
    *,
    name: str,
    owner_id: uuid.UUID,
    exclude_id: uuid.UUID | None,
) -> None:
    """Raise CatalogValidationError('name_taken') if a private create/edit would
    collide with a system item's name or the user's own existing private item.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(log N) where N = total catalog rows (partial-index lookup, short-circuits via LIMIT 1)
    """
    stmt = select(model.id).where(
        model.name == name,
        or_(model.is_system.is_(True), model.owner_id == owner_id),
    )
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    if (await db.execute(stmt)).first() is not None:
        raise CatalogValidationError("name_taken")


# --- DB->engine resolution (shared by wizard async + optimization sync) -------
#
# The query statement and the dict-building/validation are pure helpers so the
# async and sync resolvers differ only in how they execute the statement. This
# keeps the DB->engine mapping in exactly one place (was inlined in wizard.py).


def _catalyst_visible_stmt(name: str, owner_id: uuid.UUID):
    """Select a catalyst visible to ``owner_id`` (system or own private; private
    wins on a name clash via is_system ascending).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) (builds a statement)
    """
    from app.models.catalyst import Catalyst
    return select(Catalyst).where(
        Catalyst.name == name,
        or_(Catalyst.is_system.is_(True), Catalyst.owner_id == owner_id),
    ).order_by(Catalyst.is_system.asc())


def _membrane_visible_stmt(name: str, owner_id: uuid.UUID):
    """Select a membrane visible to ``owner_id`` (same rule as catalysts).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1) (builds a statement)
    """
    from app.models.membrane import Membrane
    return select(Membrane).where(
        Membrane.name == name,
        or_(Membrane.is_system.is_(True), Membrane.owner_id == owner_id),
    ).order_by(Membrane.is_system.asc())


def _build_catalyst_engine_data(name: str, row: Any) -> dict[str, Any]:
    """Build ``_catalyst_db_data`` from a Catalyst row, failing closed.

    Raises UserFacingError when the catalyst is missing/not visible, or has no
    price defined — never lets a priceless catalyst silently reach the cost
    calculation.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    from app.core.errors import UserFacingError
    if row is None:
        raise UserFacingError(
            f"Catalyst '{name}' was not found or is not available to you."
        )
    if row.cost_usd_per_g is None or row.recycling_fraction is None:
        raise UserFacingError(
            f"Catalyst '{name}' has no price defined. Edit it to set a cost "
            f"(USD/g) and recycling fraction before running."
        )
    return {
        "name": row.name,
        "exchange_current_298k": row.exchange_current_298k,
        "hfr_growth_constant": row.hfr_growth_constant,
        "initial_loading": row.initial_loading,
        "peak_dissolution": row.peak_dissolution,
        "contact_resistance": row.contact_resistance,
        "exchange_current_inf_60c": row.exchange_current_inf_60c,
        "potential_step_dissolution": row.potential_step_dissolution,
        "shutdown_degradation_factor": row.shutdown_degradation_factor,
        "grc_thickness_cm3_per_mg": row.grc_thickness_cm3_per_mg,
        "grc_kinetic_constant": row.grc_kinetic_constant,
        "cost_usd_per_g": row.cost_usd_per_g,
        "recycling_fraction": row.recycling_fraction,
    }


def _build_membrane_engine_data(name: str, row: Any) -> dict[str, Any]:
    """Build ``_membrane_db_data`` from a Membrane row, failing closed when
    missing/not visible. Membranes carry no cost (refcode does not price them).

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    from app.core.errors import UserFacingError
    if row is None:
        raise UserFacingError(
            f"Membrane '{name}' was not found or is not available to you."
        )
    return {
        "name": row.name,
        "initial_thickness_cm": row.initial_thickness_cm,
        "density_g_per_cm3": row.density_g_per_cm3,
        "frr_data": row.frr_data,
        "f_mass_fraction": row.f_mass_fraction,
        "water_content_lambda": row.water_content_lambda,
    }


async def resolve_catalyst_engine_data(
    db: AsyncSession, name: str, owner_id: uuid.UUID,
) -> dict[str, Any]:
    """Async: resolve a catalyst by name into the engine ``_catalyst_db_data`` dict.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(log N) (partial-index lookup, LIMIT 1)
    """
    row = (await db.execute(_catalyst_visible_stmt(name, owner_id))).scalars().first()
    return _build_catalyst_engine_data(name, row)


def resolve_catalyst_engine_data_sync(
    db: Any, name: str, owner_id: uuid.UUID,
) -> dict[str, Any]:
    """Sync (Celery): resolve a catalyst into ``_catalyst_db_data``.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(log N)
    """
    row = db.execute(_catalyst_visible_stmt(name, owner_id)).scalars().first()
    return _build_catalyst_engine_data(name, row)


async def resolve_membrane_engine_data(
    db: AsyncSession, name: str, owner_id: uuid.UUID,
) -> dict[str, Any]:
    """Async: resolve a membrane by name into the engine ``_membrane_db_data`` dict.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(log N)
    """
    row = (await db.execute(_membrane_visible_stmt(name, owner_id))).scalars().first()
    return _build_membrane_engine_data(name, row)


def resolve_membrane_engine_data_sync(
    db: Any, name: str, owner_id: uuid.UUID,
) -> dict[str, Any]:
    """Sync (Celery): resolve a membrane into ``_membrane_db_data``.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(log N)
    """
    row = db.execute(_membrane_visible_stmt(name, owner_id)).scalars().first()
    return _build_membrane_engine_data(name, row)
