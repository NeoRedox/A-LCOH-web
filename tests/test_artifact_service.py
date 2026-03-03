"""Tests for artifact service structure.

Structural tests only — verifies that service functions are async
coroutines with the expected signatures. No live database required.
"""
from __future__ import annotations

import inspect

from app.services import artifact_service


def test_save_artifact_is_async() -> None:
    """save_artifact must be an async function."""
    assert inspect.iscoroutinefunction(artifact_service.save_artifact)


def test_load_artifact_is_async() -> None:
    """load_artifact must be an async function."""
    assert inspect.iscoroutinefunction(artifact_service.load_artifact)


def test_invalidate_artifacts_is_async() -> None:
    """invalidate_artifacts must be an async function."""
    assert inspect.iscoroutinefunction(artifact_service.invalidate_artifacts)


def test_load_artifact_by_type_is_async() -> None:
    """load_artifact_by_type must be an async function."""
    assert inspect.iscoroutinefunction(artifact_service.load_artifact_by_type)
