"""Conftest for ground-of-truth tests.

Registers the refcode v2 path (/app/refcode_v2) in sys.path so tests can
import from it. Cleans up after each test to avoid cross-contamination.
"""
from __future__ import annotations

import sys

import pytest

_V2_PATH = "/app/refcode_v2"
_V1_PATH = "/app/base_refcode"


@pytest.fixture(autouse=True)
def _clean_modules_cache():
    """Remove any cached `modules.*` imports before and after each test."""
    _purge()
    yield
    _purge()


def _purge() -> None:
    for key in list(sys.modules.keys()):
        if key.startswith("modules"):
            del sys.modules[key]


def import_v2(module_path: str):
    """Import a module from refcode v2. Adds v2 path first so v2 wins."""
    _purge()
    if _V2_PATH in sys.path:
        sys.path.remove(_V2_PATH)
    sys.path.insert(0, _V2_PATH)
    import importlib
    mod = importlib.import_module(module_path)
    return mod


def import_v1(module_path: str):
    """Import a module from refcode v1 (base_refcode)."""
    _purge()
    if _V1_PATH in sys.path:
        sys.path.remove(_V1_PATH)
    sys.path.insert(0, _V1_PATH)
    import importlib
    mod = importlib.import_module(module_path)
    return mod
