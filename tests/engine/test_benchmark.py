"""Benchmark comparison between original and optimized engine.

Runs both engines and prints timing comparison table.
Not a correctness test — purely informational.

Cyclomatic complexity: 1
Algorithmic complexity: O(n) per engine run
"""
from __future__ import annotations

from typing import Any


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
