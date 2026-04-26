"""Tests for the billing webhook endpoint and new billing routes.

Uses FastAPI dependency_overrides + patching get_gateway_client.

# Cyclomatic complexity: 1 (module level)
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import json
import uuid
from collections.abc import AsyncGenerator
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.middleware.sessions import SessionMiddleware

from app.db import get_db
from app.models.processed_webhook_event import ProcessedWebhookEvent
from app.routers.billing import router as billing_router
from app.services.gateway_client import NormalizedWebhookEvent


def _make_app(mock_db: AsyncMock) -> FastAPI:
    """Build minimal FastAPI app with billing router and DB override.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    app = FastAPI()
    app.add_middleware(SessionMiddleware, secret_key="test-key")
    app.include_router(billing_router)

    async def _db_override() -> AsyncGenerator[AsyncMock, None]:
        yield mock_db

    app.dependency_overrides[get_db] = _db_override
    return app


def _mock_db_for_webhook(
    subscription: MagicMock | None,
    tier: MagicMock | None = None,
    user: MagicMock | None = None,
) -> AsyncMock:
    """Build mock DB with execute side_effect for webhook handler queries.

    Query order: idempotency check, subscription fetch, tier fetch, user fetch.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    db.add = MagicMock()

    idempotency_result = MagicMock()
    idempotency_result.scalar_one_or_none.return_value = None

    sub_result = MagicMock()
    sub_result.scalar_one_or_none.return_value = subscription

    tier_result = MagicMock()
    tier_result.scalar_one_or_none.return_value = tier

    user_result = MagicMock()
    user_result.scalar_one_or_none.return_value = user

    db.execute.side_effect = [idempotency_result, sub_result, tier_result, user_result]
    return db


def test_webhook_payment_succeeded_activates_subscription() -> None:
    """payment.succeeded → subscription.status = 'active', ProcessedWebhookEvent added.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    session_id = f"cs_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "pending"
    mock_sub.stripe_subscription_id = None

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.succeeded",
        session_id=session_id,
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post(
            "/billing/webhook",
            content=b"payload",
            headers={"Content-Type": "application/json"},
        )

    assert response.status_code == 200
    assert response.json() == {"ok": True}
    assert mock_sub.status == "active"
    assert mock_sub.current_period_end is not None
    add_calls = db.add.call_args_list
    assert any(isinstance(c.args[0], ProcessedWebhookEvent) for c in add_calls)


def test_webhook_invalid_signature_returns_400() -> None:
    """parse_webhook_event raises ValueError → 400 response.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    db = AsyncMock()
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.side_effect = ValueError("bad sig")

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 400
    assert response.json()["detail"] == "invalid signature"


def test_webhook_duplicate_event_returns_200_without_processing() -> None:
    """Duplicate event_id → 200 without touching subscription.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    db = AsyncMock()
    existing_event = MagicMock()
    idempotency_result = MagicMock()
    idempotency_result.scalar_one_or_none.return_value = existing_event
    db.execute.return_value = idempotency_result

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.succeeded",
        session_id="cs_test",
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    db.commit.assert_not_awaited()


def test_webhook_payment_cancelled_sets_cancelled() -> None:
    """payment.cancelled → subscription.status = 'cancelled'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"
    session_id = f"cs_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "pending"

    db = _mock_db_for_webhook(mock_sub)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.cancelled",
        session_id=session_id,
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with patch("app.routers.billing.get_gateway_client", return_value=mock_gateway):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.status == "cancelled"


def test_webhook_payment_failed_sets_past_due() -> None:
    """payment.failed → subscription.status = 'past_due'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    event_id = f"evt_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "active"

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="payment.failed",
        session_id="sub_fail",
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_gateway_client", return_value=mock_gateway),
        patch("app.routers.billing.send_payment_failed_email", new=AsyncMock()),
    ):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.status == "past_due"


def test_webhook_subscription_renewed_updates_period_end() -> None:
    """subscription.renewed → current_period_end updated from event.period_end.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone, timedelta

    event_id = f"evt_{uuid.uuid4().hex}"
    new_end = datetime.now(tz=timezone.utc) + timedelta(days=30)

    mock_sub = MagicMock()
    mock_sub.status = "active"
    mock_sub.current_period_end = datetime.now(tz=timezone.utc)

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="subscription.renewed",
        session_id="sub_abc",
        period_end=new_end,
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_gateway_client", return_value=mock_gateway),
        patch("app.routers.billing.send_subscription_renewed_email", new=AsyncMock()),
    ):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.current_period_end == new_end


def test_webhook_subscription_deleted_sets_cancelled() -> None:
    """subscription.deleted → subscription.status = 'cancelled'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    from datetime import datetime, timezone

    event_id = f"evt_{uuid.uuid4().hex}"

    mock_sub = MagicMock()
    mock_sub.status = "cancelling"
    mock_sub.current_period_end = datetime.now(tz=timezone.utc)

    mock_tier = MagicMock()
    mock_tier.name = "Pro"
    mock_user = MagicMock()
    mock_user.email = "user@test.com"

    db = _mock_db_for_webhook(mock_sub, mock_tier, mock_user)

    mock_event = NormalizedWebhookEvent(
        event_id=event_id,
        event_type="subscription.deleted",
        session_id="sub_del",
    )
    mock_gateway = MagicMock()
    mock_gateway.parse_webhook_event.return_value = mock_event

    app = _make_app(db)
    client = TestClient(app, raise_server_exceptions=True)

    with (
        patch("app.routers.billing.get_gateway_client", return_value=mock_gateway),
        patch("app.routers.billing.send_subscription_cancelled_email", new=AsyncMock()),
    ):
        response = client.post("/billing/webhook", content=b"payload")

    assert response.status_code == 200
    assert mock_sub.status == "cancelled"
