"""Celery tasks package for async step execution.

Explicit imports ensure all task modules are registered with the Celery
worker when it starts, regardless of autodiscover_tasks behavior.

Cyclomatic complexity: 1 (module-level, no branching)
Algorithmic complexity: O(1)
"""
from app.tasks.run_optimization_case import run_optimization_case  # noqa: F401
from app.tasks.finalize_optimization import (  # noqa: F401
    finalize_optimization_run,
    finalize_session_optimization_run,
)
from app.tasks.start_optimization import (  # noqa: F401
    start_scenario_optimization_task,
    start_session_optimization_task,
)
from app.tasks.watchdog import watchdog_stuck_runs  # noqa: F401
