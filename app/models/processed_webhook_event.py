"""ProcessedWebhookEvent model — idempotency store for incoming webhooks."""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ProcessedWebhookEvent(Base):
    """One row per processed webhook event_id.

    Prevents duplicate processing when the same event is delivered twice.
    Primary key is the event_id string (e.g. 'evt_abc123').

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "processed_webhook_events"

    event_id: Mapped[str] = mapped_column(Text, primary_key=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
