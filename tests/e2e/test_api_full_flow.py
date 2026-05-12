"""End-to-end: a full API flow from step1 run to result.

Runs against the live dev container (NOT mocked). Skipped if
CALICAT_E2E_TOKEN is not set. Tear-down deletes the test scenario.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(N)
"""
from __future__ import annotations

import os
import time

import pytest
import requests

TOKEN = os.environ.get("CALICAT_E2E_TOKEN")
BASE = os.environ.get("CALICAT_E2E_BASE_URL", "http://lcoh-web:8000")

pytestmark = pytest.mark.skipif(TOKEN is None, reason="CALICAT_E2E_TOKEN unset")


def _h() -> dict[str, str]:
    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    return {"Authorization": f"Bearer {TOKEN}"}


def test_full_flow_step1_only() -> None:
    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(N) with N bounded by the poll loop (60 iterations)
    s = requests.post(
        f"{BASE}/api/v1/sessions",
        json={"name": "e2e"}, headers=_h(), timeout=10,
    ).json()
    sid = s["id"]
    try:
        r = requests.post(
            f"{BASE}/api/v1/sessions/{sid}/steps/1/run",
            json={"profile_type": "Flat", "plant_design_capacity_kw": 5000},
            headers=_h(), timeout=10,
        )
        assert r.status_code == 202, r.text
        for _ in range(60):
            body = requests.get(
                f"{BASE}/api/v1/sessions/{sid}/steps/1/result",
                headers=_h(), timeout=10,
            ).json()
            if body["status"] == "done":
                assert "result" in body
                return
            if body["status"] == "error":
                pytest.fail(f"engine error: {body.get('error')}")
            time.sleep(1)
        pytest.fail("step1 didn't finish in 60s")
    finally:
        requests.delete(f"{BASE}/api/v1/sessions/{sid}", headers=_h())
