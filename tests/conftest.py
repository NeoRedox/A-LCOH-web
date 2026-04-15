"""Root conftest.py — configures pytest-asyncio for all tests in this suite.

Sets asyncio_mode=auto so async test functions are discovered automatically
without requiring per-test @pytest.mark.asyncio decorators.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import pytest
import redis as redis_lib

from app.config import get_settings


def pytest_configure(config) -> None:
    """Override asyncio mode to auto at runtime.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    config.option.asyncio_mode = "auto"


@pytest.fixture
def redis_fixture():
    """Provide a Redis client with flushed DB for test isolation.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    settings = get_settings()
    client = redis_lib.Redis.from_url(settings.redis_url)
    client.flushdb()
    yield client
    client.flushdb()
