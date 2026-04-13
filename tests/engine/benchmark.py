"""Benchmark timer for comparing original vs optimized engine.

Cyclomatic complexity: timer = 1
Algorithmic complexity: O(1) per decorated call
"""
from __future__ import annotations

import functools
import time
from typing import Any, Callable

_timings: dict[str, list[float]] = {}


def timer(func: Callable[..., Any]) -> Callable[..., Any]:
    """Decorator that records wall-clock execution time.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    @functools.wraps(func)
    def wrapper(*args: Any, **kwargs: Any) -> Any:
        key = f"{func.__module__}.{func.__qualname__}"
        start = time.perf_counter()
        result = func(*args, **kwargs)
        elapsed = time.perf_counter() - start
        _timings.setdefault(key, []).append(elapsed)
        return result
    return wrapper


def get_timings() -> dict[str, list[float]]:
    """Return collected timings.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return _timings.copy()


def reset_timings() -> None:
    """Clear all collected timings.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    _timings.clear()


def print_comparison(label_original: str, label_optimized: str) -> None:
    """Print side-by-side timing comparison table.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(n) where n is number of timed functions
    """
    from collections import defaultdict

    pairs: dict[str, dict[str, float]] = defaultdict(dict)
    for key, times in _timings.items():
        # Extract function name (last part after last dot)
        func_name = key.rsplit(".", 1)[-1]
        total = sum(times)
        if label_original in key or "doNotModify" in key:
            pairs[func_name]["original"] = total
        else:
            pairs[func_name]["optimized"] = total

    header = f"{'Function':<30} {'Original':>12} {'Optimized':>12} {'Speedup':>10}"
    print(f"\n{'=' * len(header)}")
    print(header)
    print(f"{'-' * len(header)}")

    for func_name, vals in sorted(pairs.items()):
        orig = vals.get("original", 0.0)
        opt = vals.get("optimized", 0.0)
        speedup = orig / opt if opt > 0 else float("inf")
        print(f"{func_name:<30} {orig:>10.4f}s {opt:>10.4f}s {speedup:>9.1f}x")

    print(f"{'=' * len(header)}\n")
