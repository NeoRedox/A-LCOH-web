"""CaliCat REST client — single-file Python SDK.

Only depends on the ``requests`` library. Copy this file into your project.

# Cyclomatic complexity: see per-method annotations
# Algorithmic complexity: O(1) per call (plus user-controlled wait loop)
"""
from __future__ import annotations

import time
from typing import Any, Optional

import requests


# ── Exceptions ──────────────────────────────────────────────────────────────

class CaliCatError(Exception):
    """Base exception."""


class CaliCatAuthError(CaliCatError):
    """401 or 403 from the API (bad key / not premium)."""


class CaliCatRateLimitError(CaliCatError):
    """429 — monthly run limit reached."""


class CaliCatTimeoutError(CaliCatError):
    """``.wait()`` exceeded the user's timeout."""


class CaliCatStepError(CaliCatError):
    """Step finished with status=error. ``.engine_error`` carries the message."""

    def __init__(self, msg: str, engine_error: str) -> None:
        super().__init__(msg)
        self.engine_error = engine_error


# ── HTTP transport ──────────────────────────────────────────────────────────

class _HttpTransport:
    """Thin wrapper around requests.Session with auth + error mapping.

    # Cyclomatic complexity: see per-method
    # Algorithmic complexity: O(1)
    """

    def __init__(self, token: str, base_url: str, timeout: float) -> None:
        self._s = requests.Session()
        self._s.headers["Authorization"] = f"Bearer {token}"
        self._base = base_url.rstrip("/")
        self._timeout = timeout

    def _raise_for(self, r: requests.Response) -> None:
        """# Cyclomatic complexity: 4
        # Algorithmic complexity: O(1)
        """
        if r.status_code in (401, 403):
            raise CaliCatAuthError(r.text)
        if r.status_code == 429:
            raise CaliCatRateLimitError(r.text)
        if r.status_code >= 400:
            raise CaliCatError(f"HTTP {r.status_code}: {r.text}")

    def request(
        self, method: str, path: str, *,
        json: Optional[dict] = None, files: Optional[dict] = None,
    ) -> Any:
        """# Cyclomatic complexity: 3
        # Algorithmic complexity: O(1)
        """
        r = self._s.request(
            method, f"{self._base}{path}",
            json=json, files=files, timeout=self._timeout,
        )
        self._raise_for(r)
        if r.status_code == 204 or not r.content:
            return None
        return r.json()


# ── Resources ───────────────────────────────────────────────────────────────

class _SessionsResource:
    """Implements .create() and .list()."""

    def __init__(self, t: _HttpTransport) -> None:
        self._t = t

    def list(self) -> list[dict]:
        """# Cyclomatic complexity: 1
        # Algorithmic complexity: O(N)
        """
        return self._t.request("GET", "/api/v1/sessions") or []

    def create(self, *, name: Optional[str] = None) -> "Session":
        """# Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        body = self._t.request("POST", "/api/v1/sessions",
                               json={"name": name})
        return Session(self._t, body)


class _StepsResource:
    """Implements .run() / .commit() / .result() / .upload_csv() on a session."""

    def __init__(self, t: _HttpTransport, session_id: str) -> None:
        self._t = t
        self._sid = session_id

    def run(self, step_number: int, **inputs) -> "Job":
        """# Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        self._t.request(
            "POST",
            f"/api/v1/sessions/{self._sid}/steps/{step_number}/run",
            json=inputs,
        )
        return Job(self._t, self._sid, step_number)

    def commit(self, step_number: int) -> dict:
        """# Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        return self._t.request(
            "POST",
            f"/api/v1/sessions/{self._sid}/steps/{step_number}/commit",
            json={},
        )

    def result(self, step_number: int) -> Optional[dict]:
        """# Cyclomatic complexity: 2
        # Algorithmic complexity: O(1)
        """
        body = self._t.request(
            "GET",
            f"/api/v1/sessions/{self._sid}/steps/{step_number}/result",
        )
        return body.get("result") if body and body.get("status") == "done" else None

    def upload_csv(self, step_number: int, file_path: str) -> dict:
        """# Cyclomatic complexity: 1
        # Algorithmic complexity: O(N) (file bytes)
        """
        with open(file_path, "rb") as f:
            filename = file_path.split("/")[-1]
            return self._t.request(
                "POST",
                f"/api/v1/sessions/{self._sid}/steps/{step_number}/profile-csv",
                files={"file": (filename, f, "text/csv")},
            )


class Job:
    """Handle to a running step. ``.wait()`` blocks until done/error/timeout.

    # Cyclomatic complexity: see per-method
    # Algorithmic complexity: O(N) polls
    """

    def __init__(self, t: _HttpTransport, sid: str, step_number: int) -> None:
        self._t = t
        self._sid = sid
        self._n = step_number

    def wait(self, *, timeout: float = 600.0, poll_every: float = 2.0) -> dict:
        """# Cyclomatic complexity: 5
        # Algorithmic complexity: O(N)
        """
        deadline = time.time() + timeout
        while time.time() < deadline:
            body = self._t.request(
                "GET",
                f"/api/v1/sessions/{self._sid}/steps/{self._n}/result",
            )
            status = body.get("status") if body else "pending"
            if status == "done":
                return body.get("result") or {}
            if status == "error":
                raise CaliCatStepError(
                    f"step {self._n} failed", body.get("error") or "",
                )
            time.sleep(poll_every)
        raise CaliCatTimeoutError(
            f"step {self._n} did not finish within {timeout}s"
        )


class Session:
    """Lazy proxy to a remote session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    def __init__(self, t: _HttpTransport, data: dict) -> None:
        self._t = t
        self._data = data
        self.id = data["id"]
        self.name = data.get("name")
        self.steps = _StepsResource(t, self.id)

    def delete(self) -> None:
        """# Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        self._t.request("DELETE", f"/api/v1/sessions/{self.id}")

    def run_and_commit(self, step_number: int, **inputs) -> dict:
        """Run + wait + commit in one call.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(N)
        """
        job = self.steps.run(step_number, **inputs)
        out = job.wait()
        self.steps.commit(step_number)
        return out


# ── Top-level client ────────────────────────────────────────────────────────

class CaliCatClient:
    """Top-level client. Exposes ``.sessions`` resource.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    def __init__(
        self, *, token: str, base_url: str, timeout: float = 30.0,
    ) -> None:
        self._t = _HttpTransport(token=token, base_url=base_url, timeout=timeout)
        self.sessions = _SessionsResource(self._t)
