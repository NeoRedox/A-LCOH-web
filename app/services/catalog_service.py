"""Catalog domain service — pure parsing/validation + visibility/ownership rules
for catalysts and membranes shared by admin and user-facing routes.

Pure functions (no I/O): parse_*_form, visible_clause, assert_can_mutate.
DB-touching helper: assert_name_available.
"""
from __future__ import annotations

import uuid
from typing import Any, Mapping, Sequence

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.catalyst import Catalyst
from app.models.membrane import Membrane

CATALYST_FLOAT_FIELDS: tuple[str, ...] = (
    "exchange_current_298k", "hfr_growth_constant", "initial_loading",
    "peak_dissolution", "contact_resistance", "exchange_current_inf_60c",
    "potential_step_dissolution", "shutdown_degradation_factor",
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
    become None when blank.

    # Cyclomatic complexity: 5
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
    # Algorithmic complexity: O(N) where N = matching rows
    """
    stmt = select(model.id).where(
        model.name == name,
        or_(model.is_system.is_(True), model.owner_id == owner_id),
    )
    if exclude_id is not None:
        stmt = stmt.where(model.id != exclude_id)
    if (await db.execute(stmt)).first() is not None:
        raise CatalogValidationError("name_taken")
