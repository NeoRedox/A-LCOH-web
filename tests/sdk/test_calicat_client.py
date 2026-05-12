"""Unit tests for CaliCatClient SDK using the responses library.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest
import responses

# Make the SDK importable
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "sdk" / "python"))

from calicat_client import (  # noqa: E402
    CaliCatAuthError, CaliCatClient, CaliCatError, CaliCatRateLimitError,
    CaliCatStepError, CaliCatTimeoutError,
)


@responses.activate
def test_client_adds_bearer_header() -> None:
    responses.add(
        responses.GET, "http://api.test/api/v1/sessions",
        json=[], status=200,
    )
    c = CaliCatClient(token="alcoh_xx", base_url="http://api.test")
    c.sessions.list()
    assert responses.calls[0].request.headers["Authorization"] == "Bearer alcoh_xx"


@responses.activate
def test_401_raises_auth_error() -> None:
    responses.add(
        responses.GET, "http://api.test/api/v1/sessions",
        json={"detail": "bad"}, status=401,
    )
    c = CaliCatClient(token="alcoh_xx", base_url="http://api.test")
    with pytest.raises(CaliCatAuthError):
        c.sessions.list()


@responses.activate
def test_429_raises_rate_limit_error() -> None:
    responses.add(
        responses.POST, "http://api.test/api/v1/sessions",
        json={"detail": "Monthly run limit reached", "limit": 5}, status=429,
    )
    c = CaliCatClient(token="alcoh_xx", base_url="http://api.test")
    with pytest.raises(CaliCatRateLimitError):
        c.sessions.create(name="x")


@responses.activate
def test_steps_run_returns_job_then_wait_polls_until_done() -> None:
    # Create session
    responses.add(
        responses.POST, "http://api.test/api/v1/sessions",
        json={"id": "s1", "name": "n", "status": "draft",
              "source": "api", "created_at": "2026-05-12T00:00:00", "steps": []},
        status=201,
    )
    # Run step
    responses.add(
        responses.POST,
        "http://api.test/api/v1/sessions/s1/steps/1/run",
        json={"session_id": "s1", "step_number": 1, "status": "running"},
        status=202,
    )
    # First poll → running, second → done
    responses.add(
        responses.GET,
        "http://api.test/api/v1/sessions/s1/steps/1/result",
        json={"status": "running", "step_number": 1,
              "current_stage": 1, "stage_total": 1},
        status=200,
    )
    responses.add(
        responses.GET,
        "http://api.test/api/v1/sessions/s1/steps/1/result",
        json={"status": "done", "step_number": 1,
              "result": {"avg_power_kw": 4000}},
        status=200,
    )
    c = CaliCatClient(token="alcoh_xx", base_url="http://api.test")
    s = c.sessions.create(name="n")
    job = s.steps.run(1, profile_type="Flat", plant_design_capacity_kw=5000)
    out = job.wait(timeout=5, poll_every=0.01)
    assert out["avg_power_kw"] == 4000


@responses.activate
def test_steps_wait_error_status_raises_step_error() -> None:
    responses.add(
        responses.POST, "http://api.test/api/v1/sessions",
        json={"id": "s1", "name": "n", "status": "draft", "source": "api",
              "created_at": "2026-05-12T00:00:00", "steps": []},
        status=201,
    )
    responses.add(
        responses.POST,
        "http://api.test/api/v1/sessions/s1/steps/1/run",
        json={"session_id": "s1", "step_number": 1, "status": "running"},
        status=202,
    )
    responses.add(
        responses.GET,
        "http://api.test/api/v1/sessions/s1/steps/1/result",
        json={"status": "error", "step_number": 1, "error": "engine boom"},
        status=200,
    )
    c = CaliCatClient(token="alcoh_xx", base_url="http://api.test")
    s = c.sessions.create(name="n")
    job = s.steps.run(1, profile_type="Flat", plant_design_capacity_kw=5000)
    with pytest.raises(CaliCatStepError) as exc:
        job.wait(timeout=5, poll_every=0.01)
    assert "boom" in exc.value.engine_error
