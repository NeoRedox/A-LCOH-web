"""Regression test: page render must show polling UI when step.status == 'running'.

Bug: when step 4's autorun fires after step 3 commit, the user lands on the
step 4 page with step.status='running'. The template only includes
step_results_full.html, which shows nothing while output_summary is None,
and there's no HTMX polling element so the page never updates. The Run
button is also rendered as clickable (since 'running' is not in the excluded
set), allowing the user to launch a competing engine run.

The same pattern applies to any manual run if the user navigates to another
page and back during execution.

Fix:
1. step1-5 templates render step_running_partial.html when step.status=='running'
   so the page polls /progress every 2s.
2. The Run button is disabled and shows 'Processing…' when status=='running'.
3. view_step ctx exposes elapsed_seconds and stage_labels for the running partial.

Cyclomatic complexity: each test = 1
Algorithmic complexity: O(N) where N = template length
"""
from __future__ import annotations

import inspect


def test_step4_template_renders_running_partial_when_status_running() -> None:
    """step4.html must include step_running_partial.html when step.status=='running'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    with open("/app/app/templates/wizard/step4.html") as f:
        content = f.read()
    # Look for a conditional include of the running partial
    assert "step_running_partial.html" in content, (
        "step4.html must include components/step_running_partial.html so the "
        "page polls /progress when the engine is running (e.g. after step-3 autorun)."
    )
    assert "step.status == 'running'" in content or 'step.status == "running"' in content, (
        "step4.html must conditionally render based on step.status == 'running'."
    )


def test_step4_template_disables_run_button_when_running() -> None:
    """Run button must be disabled with 'Processing…' label when status=='running'.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    # The run-controls markup was extracted to components/_step4_run_controls.html
    # so it can be returned as an HTMX OOB swap from /progress. step4.html
    # includes that partial, so we read both to verify the rendered surface.
    with open("/app/app/templates/wizard/step4.html") as f:
        step4 = f.read()
    with open("/app/app/templates/components/_step4_run_controls.html") as f:
        run_controls = f.read()
    assert "components/_step4_run_controls.html" in step4, (
        "step4.html must include the run-controls partial."
    )
    combined = step4 + run_controls
    has_running_branch = (
        "step.status == 'running'" in combined
        or 'step.status == "running"' in combined
    )
    assert has_running_branch, (
        "step4 surface must have a branch for step.status == 'running' that shows "
        "a disabled 'Processing…' button to prevent double-execution."
    )
    assert "Processing" in combined, (
        "step4 surface must show 'Processing…' label when status is 'running'."
    )


def test_view_step_ctx_includes_running_state_data() -> None:
    """view_step must expose elapsed_seconds and stage_labels in ctx when
    step.status == 'running' so the running partial template can render them.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    from app.routers import wizard

    source = inspect.getsource(wizard.view_step)
    assert "elapsed_seconds" in source, (
        "view_step must compute and expose elapsed_seconds in ctx for running steps."
    )
    assert "stage_labels" in source, (
        "view_step must compute and expose stage_labels in ctx for running steps."
    )


def test_step3_template_also_handles_running_state() -> None:
    """step3.html must follow the same pattern as step4 — render the polling
    partial when status=='running'. This covers the manual-run + navigate-away case.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N)
    """
    with open("/app/app/templates/wizard/step3.html") as f:
        content = f.read()
    assert "step_running_partial.html" in content, (
        "step3.html must include components/step_running_partial.html for consistency "
        "with the running-state UI fix on step 4."
    )
