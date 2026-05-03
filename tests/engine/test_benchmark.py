"""Benchmark comparison between original and optimized engine.

Runs both engines and prints timing comparison table.
Not a correctness test — purely informational.

Cyclomatic complexity: 1
Algorithmic complexity: O(n) per engine run
"""
from __future__ import annotations

from typing import Any

import pytest

# Skipped: this suite was designed to compare an "original" vs "optimized"
# engine variant, but `tests/engine/conftest.py` currently runs the same
# variant ("base_refcode") for both fixtures — it compares the engine to
# itself. It also exercises Roberto's `stage_4_capex.py`, which the app
# does not use (the app reimplements stage 4 in `app/engine/stages/`).
# Re-enable when there is a real second engine variant to benchmark.
pytestmark = pytest.mark.skip(
    reason="Benchmark fixture compares engine to itself; not used by app code path"
)


def test_benchmark_comparison(
    original_results: dict[str, Any],
    optimized_results: dict[str, Any],
) -> None:
    """Print benchmark comparison after both engines have run.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    # The fixtures already ran both engines — just confirm they completed
    assert "s5" in original_results
    assert "s5" in optimized_results
    print("\nBenchmark: Both engines completed successfully.")
    print("For detailed timing, add @timer decorators and use print_comparison().")
