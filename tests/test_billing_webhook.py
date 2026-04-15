"""Tests for the billing webhook endpoint and billing index page.

Uses FastAPI dependency_overrides to inject mock DB and settings.
Tests follow the TDD pattern used throughout the codebase.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from collections.abc import AsyncGenerator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.db import get_db
from app.models.processed_webhook_event import ProcessedWebhookEvent
from app.routers.billing import router as billing_router

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_TEST_WEBHOOK_SECRET = "whsec_test_secret"

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_signature(payload: bytes, secret: str) -> str:
    """Compute the HMAC-SHA256 header value for a given payload and secret.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N = len(payload)
    """
    mac = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def _webhook_payload(
    event: str = "payment.succeeded",
    session_id: str | None = None,
    event_id: str | None = None,
) -> dict[str, Any]:
    """Build a minimal webhook payload dict matching mock_payments format.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return {
        "id": event_id or f"evt_{uuid.uuid4().hex}",
        "event": event,
        "session_id": session_id or f"pi_{uuid.uuid4().hex}",
        "external_ref": str(uuid.uuid4()),
        "metadata": {"user_id": str(uuid.uuid4()), "tier_slug": "pro"},
        "timestamp": "2026-01-01T00:00:00Z",
    }


def _make_app_with_db_override(mock_db: AsyncMock) -> FastAPI:
    """Build a minimal FastAPI app with billing router and a DB dependency override.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    test_app = FastAPI()
    test_app.add_middleware(SessionMiddleware, secret_key="test-secret-key")
    test_app.include_router(billing_router)

    async def _override_get_db() -> AsyncGenerator[AsyncMock, None]:
        """Yield the mock db session instead of a real one.

        # Cyclomatic complexity: 1
        # Algorithmic complexity: O(1)
        """
        yield mock_db

    test_app.dependency_overrides[get_db] = _override_get_db
    return test_app


# ---------------------------------------------------------------------------
# test_webhook_valid_signature_payment_succeeded
# ---------------------------------------------------------------------------


def test_webhook_valid_signature_payment_succeeded() -> None:
    """POST with valid HMAC sig and payment.succeeded → 200, subscription activated.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    session_id = f"pi_{uuid.uuid4().hex}"
    event_id = f"evt_{uuid.uuid4().hex}"
    payload_dict = _webhook_payload(
        event="payment.succeeded",
        session_id=session_id,
        event_id=event_id,
    )
    payload_bytes = json.dumps(payload_dict).encode("utf-8")
    sig_header = _make_signature(payload_bytes, _TEST_WEBHOOK_SECRET)

    mock_subscription = MagicMock()
    mock_subscription.status = "pending"
    mock_subscription.gateway_ref = session_id

    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # db.add is synchronous in SQLAlchemy
    # First execute: idempotency check → no existing event
    idempotency_result = MagicMock()
    idempotency_result.scalar_one_or_none.return_value = None
    # Second execute: fetch subscription by gateway_ref → returns subscription
    subscription_result = MagicMock()
    subscription_result.scalar_one_or_none.return_value = mock_subscription
    # Third execute: fetch Tier to determine access duration → not a $1 trial
    tier_result = MagicMock()
    tier_result.scalar_one_or_none.return_value = None  # treat as standard 30-day tier
    mock_db.execute.side_effect = [idempotency_result, subscription_result, tier_result]

    mock_settings = MagicMock()
    mock_settings.gateway_webhook_secret = _TEST_WEBHOOK_SECRET
    mock_settings.gateway_base_url = "http://mock-web:8000"

    app = _make_app_with_db_override(mock_db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_settings", return_value=mock_settings),
    ):
        response = client.post(
            "/billing/webhook",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Gateway-Signature": sig_header,
            },
        )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert mock_subscription.status == "active"
    assert mock_subscription.current_period_end is not None
    mock_db.commit.assert_awaited_once()
    add_calls = mock_db.add.call_args_list
    assert any(
        isinstance(call.args[0], ProcessedWebhookEvent)
        for call in add_calls
    ), "ProcessedWebhookEvent should be staged via db.add"


# ---------------------------------------------------------------------------
# test_webhook_invalid_signature_returns_400
# ---------------------------------------------------------------------------


def test_webhook_invalid_signature_returns_400() -> None:
    """POST with wrong HMAC signature → 400 Bad Request.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    payload_dict = _webhook_payload()
    payload_bytes = json.dumps(payload_dict).encode("utf-8")
    bad_sig = "sha256=badhash000"

    mock_db = AsyncMock()
    mock_settings = MagicMock()
    mock_settings.gateway_webhook_secret = _TEST_WEBHOOK_SECRET
    mock_settings.gateway_base_url = "http://mock-web:8000"

    app = _make_app_with_db_override(mock_db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_settings", return_value=mock_settings),
    ):
        response = client.post(
            "/billing/webhook",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Gateway-Signature": bad_sig,
            },
        )

    assert response.status_code == 400


# ---------------------------------------------------------------------------
# test_webhook_idempotent_duplicate_event
# ---------------------------------------------------------------------------


def test_webhook_idempotent_duplicate_event() -> None:
    """Second POST with same event_id → 200 without re-processing subscription.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    payload_dict = _webhook_payload(event="payment.succeeded", event_id=event_id)
    payload_bytes = json.dumps(payload_dict).encode("utf-8")
    sig_header = _make_signature(payload_bytes, _TEST_WEBHOOK_SECRET)

    existing_event = MagicMock()
    existing_event.event_id = event_id

    mock_db = AsyncMock()
    idempotency_result = MagicMock()
    # Idempotency check returns an existing event row → short-circuit
    idempotency_result.scalar_one_or_none.return_value = existing_event
    mock_db.execute.return_value = idempotency_result

    mock_settings = MagicMock()
    mock_settings.gateway_webhook_secret = _TEST_WEBHOOK_SECRET
    mock_settings.gateway_base_url = "http://mock-web:8000"

    app = _make_app_with_db_override(mock_db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_settings", return_value=mock_settings),
    ):
        response = client.post(
            "/billing/webhook",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Gateway-Signature": sig_header,
            },
        )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    # DB commit must NOT have been called (idempotent short-circuit)
    mock_db.commit.assert_not_awaited()


# ---------------------------------------------------------------------------
# test_webhook_payment_cancelled_sets_cancelled
# ---------------------------------------------------------------------------


def test_webhook_payment_cancelled_sets_cancelled() -> None:
    """POST with payment.cancelled → subscription.status = 'cancelled'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    session_id = f"pi_{uuid.uuid4().hex}"
    event_id = f"evt_{uuid.uuid4().hex}"
    payload_dict = _webhook_payload(
        event="payment.cancelled",
        session_id=session_id,
        event_id=event_id,
    )
    payload_bytes = json.dumps(payload_dict).encode("utf-8")
    sig_header = _make_signature(payload_bytes, _TEST_WEBHOOK_SECRET)

    mock_subscription = MagicMock()
    mock_subscription.status = "pending"
    mock_subscription.gateway_ref = session_id

    mock_db = AsyncMock()
    mock_db.add = MagicMock()  # db.add is synchronous in SQLAlchemy
    idempotency_result = MagicMock()
    idempotency_result.scalar_one_or_none.return_value = None
    subscription_result = MagicMock()
    subscription_result.scalar_one_or_none.return_value = mock_subscription
    mock_db.execute.side_effect = [idempotency_result, subscription_result]

    mock_settings = MagicMock()
    mock_settings.gateway_webhook_secret = _TEST_WEBHOOK_SECRET
    mock_settings.gateway_base_url = "http://mock-web:8000"

    app = _make_app_with_db_override(mock_db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_settings", return_value=mock_settings),
    ):
        response = client.post(
            "/billing/webhook",
            content=payload_bytes,
            headers={
                "Content-Type": "application/json",
                "X-Gateway-Signature": sig_header,
            },
        )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert mock_subscription.status == "cancelled"
    mock_db.commit.assert_awaited_once()
    add_calls = mock_db.add.call_args_list
    assert any(
        isinstance(call.args[0], ProcessedWebhookEvent)
        for call in add_calls
    ), "ProcessedWebhookEvent should be staged via db.add"
