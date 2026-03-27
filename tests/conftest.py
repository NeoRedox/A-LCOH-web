"""Root conftest.py — configures pytest-asyncio for all tests in this suite.

Sets asyncio_mode=auto so async test functions are discovered automatically
without requiring per-test @pytest.mark.asyncio decorators.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations


def pytest_configure(config) -> None:
    """Override asyncio mode to auto at runtime.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    config.option.asyncio_mode = "auto"
