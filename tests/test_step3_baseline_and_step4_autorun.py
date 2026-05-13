"""Tests for step 3 baseline hint + step 4 autorun on commit (2026-04-28).

Spec: docs/superpowers/specs/2026-04-28-step3-baseline-step4-autorun-design.md

These are structural tests (source inspection) following the pattern of
test_session_start_fsm.py. They verify the orchestration wiring without
spinning up a full DB+HTTP integration fixture, which is overkill for the
small amount of code being added.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(N) where N = length of source string per test
"""
from __future__ import annotations

import inspect


# ---------------------------------------------------------------------------
# Feature 2: Step 3 baseline hint
# ---------------------------------------------------------------------------

def test_view_step_computes_baseline_suggestions_for_step3() -> None:
    """view_step must compute baseline_suggestions for step 3 independently of draft.

    The pre-existing pre-fill (lines 400-413) only fires when draft is empty.
    The new baseline_suggestions block must compute the suggestion every time
    step 3 is rendered AND step 1 has max_power_kw, regardless of draft.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.view_step)
    assert "baseline_suggestions" in source, (
        "view_step must compute and pass `baseline_suggestions` to template ctx."
    )
    assert "compute_geometry_baseline_defaults" in source, (
        "view_step must call compute_geometry_baseline_defaults to build the suggestions."
    )


def test_view_step_baseline_suggestions_in_ctx() -> None:
    """The ctx dict assigned in view_step must include `baseline_suggestions`.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.view_step)
    # The ctx assignment may be 'ctx["baseline_suggestions"] = ...' or include
    # baseline_suggestions in a dict literal — accept either form.
    assert (
        'ctx["baseline_suggestions"]' in source
        or '"baseline_suggestions":' in source
    ), "ctx must include baseline_suggestions key for the template."


def test_step3_template_renders_system_suggested_value_under_each_input() -> None:
    """step3.html must render a 'System representative value:' hint under each of the
    five geometry inputs (electrode_area_cm2, n_cells_per_stack, n_stacks_per_train,
    n_trains, plant_pressure_target_bar).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is template length
    """
    template_path = "/app/app/templates/wizard/step3.html"
    with open(template_path) as f:
        content = f.read()

    # The five inputs that get baseline hints
    expected_fields = [
        "electrode_area_cm2",
        "n_cells_per_stack",
        "n_stacks_per_train",
        "n_trains",
        "plant_pressure_target_bar",
    ]

    # Count occurrences of "System representative value:" — must be at least 5
    n_hints = content.count("System representative value:")
    assert n_hints >= 5, (
        f"step3.html must contain 'System representative value:' hint at least 5 times "
        f"(one per geometry input). Found {n_hints}."
    )

    # Each hint must reference baseline_suggestions
    assert "baseline_suggestions" in content, (
        "step3.html must reference baseline_suggestions in template logic."
    )

    # Each input field must have its baseline_suggestions key referenced
    for field in expected_fields:
        # Check for either dict-access or attribute-access patterns:
        #   baseline_suggestions['<field>']
        #   baseline_suggestions.<field>
        #   baseline_suggestions.get('<field>')
        patterns = [
            f"baseline_suggestions['{field}']",
            f'baseline_suggestions["{field}"]',
            f"baseline_suggestions.{field}",
            f"baseline_suggestions.get('{field}')",
            f'baseline_suggestions.get("{field}")',
        ]
        assert any(p in content for p in patterns), (
            f"step3.html must reference baseline_suggestions for field '{field}' "
            f"in one of these patterns: {patterns}"
        )


# ---------------------------------------------------------------------------
# Feature 1: Step 4 autorun on step 3 commit
# ---------------------------------------------------------------------------

def test_commit_step_route_triggers_step4_autorun_on_step3_commit() -> None:
    """commit_step_route must fire _run_engine_background for step 4 after
    a successful step 3 commit (and after invalidate_subsequent_steps if recommit).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.commit_step_route)

    # Must reference _run_engine_background as the autorun mechanism
    assert "_run_engine_background" in source, (
        "commit_step_route must reuse _run_engine_background to autorun step 4."
    )

    # Must conditionally branch on step_number == 3 for the autorun
    assert "step_number == 3" in source, (
        "commit_step_route must condition the autorun on step_number == 3."
    )


def test_commit_step3_autorun_passes_step4_input_draft() -> None:
    """The autorun branch must include step 4's input_draft in inputs_by_step
    so user-set CAPEX overrides survive the autorun.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.commit_step_route)
    # Find the section after the step 3 branch
    # We expect either an inline reference to input_draft OR a helper call.
    # The minimal acceptable evidence: input_draft is mentioned in commit_step_route.
    assert "input_draft" in source, (
        "commit_step_route step 3 autorun must read step 4's input_draft "
        "to preserve user-set CAPEX overrides across the autorun."
    )


def test_commit_step3_autorun_marks_step4_running() -> None:
    """Before launching the background task, the route must mark step 4 as
    `running` so the polling UI shows progress when the user lands on step 4.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.commit_step_route)
    # Must call update_step_status with running for step 4
    assert "update_step_status" in source, (
        "commit_step_route must use update_step_status to set step 4 to running."
    )
    # Must mention 'running' as the target status (string literal)
    assert '"running"' in source or "'running'" in source, (
        "commit_step_route must transition step 4 to 'running' before launching autorun."
    )


def test_commit_step3_autorun_loads_csv_for_customized_step1() -> None:
    """If step 1 used a Customized profile, the autorun must reload the CSV
    bytes from the artifact (same pattern as _load_step1_csv in run_step_route).

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.commit_step_route)
    assert "_load_step1_csv" in source, (
        "commit_step_route step 3 autorun must reload the step 1 CSV via "
        "_load_step1_csv when the profile is Customized."
    )


def test_commit_step3_autorun_uses_asyncio_create_task() -> None:
    """Like run_step_route, the autorun must launch _run_engine_background as
    a background asyncio task so the redirect happens immediately.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.commit_step_route)
    assert "asyncio.create_task" in source, (
        "commit_step_route must use asyncio.create_task to launch the autorun "
        "in the background (mirrors run_step_route)."
    )


# ---------------------------------------------------------------------------
# Functional sanity check: compute_geometry_baseline_defaults
# (verifies the shape of values consumed by the template)
# ---------------------------------------------------------------------------

def test_baseline_defaults_returns_expected_keys_and_types() -> None:
    """compute_geometry_baseline_defaults must return the 5 keys consumed by
    step3.html as system-suggested-value hints.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.services.mesh_generator import compute_geometry_baseline_defaults

    result = compute_geometry_baseline_defaults(max_power_kw=3500.0)
    expected_keys = {
        "electrode_area_cm2",
        "n_cells_per_stack",
        "n_stacks_per_train",
        "n_trains",
        "plant_pressure_target_bar",
    }
    assert set(result.keys()) == expected_keys, (
        f"baseline must return exactly {expected_keys}, got {set(result.keys())}"
    )
    for k in expected_keys:
        assert isinstance(result[k], (int, float)), (
            f"baseline[{k}] must be numeric, got {type(result[k])}"
        )


def test_baseline_defaults_uses_roberto_geometry_formula() -> None:
    """Step 3 baseline must derive area & n_cells from `max_power_kw`, not from
    the old hardcoded 1000/80 pair. Locks the integration to
    `app.engine.geometry.electrode_area.compute_baseline_geometry`.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    from app.engine.geometry.electrode_area import compute_baseline_geometry
    from app.services.mesh_generator import compute_geometry_baseline_defaults

    max_power_kw = 350_000.0
    baseline = compute_geometry_baseline_defaults(max_power_kw)
    geom = compute_baseline_geometry(max_power_kw)

    assert baseline["electrode_area_cm2"] != 1000, (
        "baseline must no longer hardcode area_cm2=1000"
    )
    assert baseline["n_cells_per_stack"] != 80, (
        "baseline must no longer hardcode n_cells=80"
    )
    assert baseline["electrode_area_cm2"] == int(geom["electrode_area_per_cell_cm2"])
    assert baseline["n_cells_per_stack"] == int(geom["n_cells_per_stack"])
    assert baseline["n_stacks_per_train"] == int(geom["n_stacks_per_train"])
    assert baseline["n_trains"] == int(geom["n_trains"])
