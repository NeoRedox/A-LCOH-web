"""Unit tests for catalog_service pure helpers.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from __future__ import annotations

import uuid

import pytest

from app.services import catalog_service as cs


def _valid_catalyst_form() -> dict[str, str]:
    """A complete, valid catalyst form including required cost fields.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return {
        "name": " Foo ", "exchange_current_298k": "1e-10",
        "hfr_growth_constant": "4e-7", "initial_loading": "1.5",
        "peak_dissolution": "6.4e-4", "contact_resistance": "0.03",
        "exchange_current_inf_60c": "4e-8", "potential_step_dissolution": "0.001",
        "shutdown_degradation_factor": "0.99",
        "cost_usd_per_g": "204", "recycling_fraction": "0.85",
    }


def test_parse_catalyst_form_ok() -> None:
    data = cs.parse_catalyst_form(_valid_catalyst_form())
    assert data["name"] == "Foo"  # trimmed
    assert data["initial_loading"] == 1.5
    assert data["cost_usd_per_g"] == 204.0
    assert data["recycling_fraction"] == 0.85


def test_parse_catalyst_form_missing_cost_raises() -> None:
    form = _valid_catalyst_form()
    del form["cost_usd_per_g"]
    with pytest.raises(cs.CatalogValidationError):
        cs.parse_catalyst_form(form)


def test_parse_catalyst_form_recycling_out_of_range_raises() -> None:
    form = _valid_catalyst_form()
    form["recycling_fraction"] = "1.5"  # must be within [0, 1]
    with pytest.raises(cs.CatalogValidationError):
        cs.parse_catalyst_form(form)


def test_parse_catalyst_form_missing_name_raises() -> None:
    with pytest.raises(cs.CatalogValidationError):
        cs.parse_catalyst_form({"name": "   "})


def test_parse_catalyst_form_bad_float_raises() -> None:
    base = {k: "1" for k in cs.CATALYST_FLOAT_FIELDS}
    base["name"] = "Foo"
    base["initial_loading"] = "not-a-number"
    with pytest.raises(cs.CatalogValidationError):
        cs.parse_catalyst_form(base)


def test_parse_membrane_form_ok() -> None:
    form_lists = {"frr_temp": ["333", "343"], "frr_cd": ["1", "2"], "frr_val": ["3.5e-7", "2.1e-7"]}
    data = cs.parse_membrane_form(
        {"name": "Naf", "initial_thickness_cm": "0.0125", "density_g_per_cm3": "1.97"},
        frr_temp=form_lists["frr_temp"], frr_cd=form_lists["frr_cd"], frr_val=form_lists["frr_val"],
    )
    assert data["name"] == "Naf"
    assert data["frr_data"] == [
        {"temperature_k": 333.0, "current_density": 1.0, "frr": 3.5e-7},
        {"temperature_k": 343.0, "current_density": 2.0, "frr": 2.1e-7},
    ]


def test_build_catalyst_engine_data_includes_cost() -> None:
    from types import SimpleNamespace
    row = SimpleNamespace(
        name="Foo", exchange_current_298k=6.7e-7, hfr_growth_constant=1.2e-6,
        initial_loading=3.0, peak_dissolution=7.8e-3, contact_resistance=0.04,
        exchange_current_inf_60c=1.8e-4, potential_step_dissolution=7.8e-3,
        shutdown_degradation_factor=0.993, grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None, cost_usd_per_g=204.0, recycling_fraction=0.85,
    )
    data = cs._build_catalyst_engine_data("Foo", row)
    assert data["cost_usd_per_g"] == 204.0
    assert data["recycling_fraction"] == 0.85


def test_build_catalyst_engine_data_none_row_fails_closed() -> None:
    from app.core.errors import UserFacingError
    with pytest.raises(UserFacingError):
        cs._build_catalyst_engine_data("Ghost", None)


def test_build_catalyst_engine_data_missing_price_fails_closed() -> None:
    from types import SimpleNamespace
    from app.core.errors import UserFacingError
    row = SimpleNamespace(
        name="Ru", exchange_current_298k=1e-9, hfr_growth_constant=6e-7,
        initial_loading=2.0, peak_dissolution=7.8e-3, contact_resistance=20,
        exchange_current_inf_60c=5e-4, potential_step_dissolution=7.8e-2,
        shutdown_degradation_factor=0.99, grc_thickness_cm3_per_mg=None,
        grc_kinetic_constant=None, cost_usd_per_g=None, recycling_fraction=None,
    )
    with pytest.raises(UserFacingError):
        cs._build_catalyst_engine_data("Ru", row)


def test_assert_can_mutate_allows_owner_private() -> None:
    uid = uuid.uuid4()
    record = type("R", (), {"is_system": False, "owner_id": uid})()
    user = type("U", (), {"id": uid, "is_admin": False})()
    cs.assert_can_mutate(record, user)  # no raise


def test_assert_can_mutate_blocks_other_users_item() -> None:
    record = type("R", (), {"is_system": False, "owner_id": uuid.uuid4()})()
    user = type("U", (), {"id": uuid.uuid4(), "is_admin": False})()
    with pytest.raises(cs.CatalogForbiddenError):
        cs.assert_can_mutate(record, user)


def test_assert_can_mutate_blocks_system_item_for_non_admin() -> None:
    record = type("R", (), {"is_system": True, "owner_id": None})()
    user = type("U", (), {"id": uuid.uuid4(), "is_admin": False})()
    with pytest.raises(cs.CatalogForbiddenError):
        cs.assert_can_mutate(record, user)


def test_assert_can_mutate_allows_admin_on_system_item() -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    record = type("R", (), {"is_system": True, "owner_id": None})()
    user = type("U", (), {"id": uuid.uuid4(), "is_admin": True})()
    cs.assert_can_mutate(record, user)  # no raise


def test_visible_select_admin_bypass_returns_unfiltered() -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    import uuid as _uuid
    from types import SimpleNamespace
    from app.models.catalyst import Catalyst
    user = SimpleNamespace(id=_uuid.uuid4(), is_admin=True)
    request = SimpleNamespace(state=SimpleNamespace(is_simulating=False, active_tier=None))
    stmt = cs.visible_select(Catalyst, user=user, request=request)
    assert "WHERE" not in str(stmt)  # admin (non-simulating) → unfiltered


def test_visible_select_non_admin_filters() -> None:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    import uuid as _uuid
    from types import SimpleNamespace
    from app.models.catalyst import Catalyst
    user = SimpleNamespace(id=_uuid.uuid4(), is_admin=False)
    request = SimpleNamespace(state=SimpleNamespace(is_simulating=False, active_tier=None))
    stmt = cs.visible_select(Catalyst, user=user, request=request, allowed_slugs=[])
    assert "WHERE" in str(stmt)  # non-admin → visibility predicate applied
