"""Daily Celery task: send expiry reminder emails for subscriptions expiring in 5 days.

Runs at 09:00 UTC daily. Checks a ±1h window around the 5-day mark to avoid
double-sending if the task fires slightly early or late.

Cyclomatic complexity: send_expiry_reminders=3, _send_emails=2
Algorithmic complexity: O(N) where N = subscriptions expiring in window
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from app.models.subscription import Subscription
from app.models.tier import Tier
from app.models.user import User
from app.tasks._sync_db import _get_sync_session
from app.worker import celery_app

_logger = logging.getLogger(__name__)

_REMINDER_DAYS_BEFORE = 5
_WINDOW_HOURS = 1


@celery_app.task(name="send_expiry_reminders")
def send_expiry_reminders() -> None:
    """Find subscriptions expiring in ~5 days and send reminder emails.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(N) where N = matching subscriptions
    """
    now = datetime.now(tz=timezone.utc)
    window_start = now + timedelta(days=_REMINDER_DAYS_BEFORE) - timedelta(hours=_WINDOW_HOURS)
    window_end = now + timedelta(days=_REMINDER_DAYS_BEFORE) + timedelta(hours=_WINDOW_HOURS)

    session = _get_sync_session()
    try:
        rows = (
            session.query(Subscription, User, Tier)
            .join(User, User.id == Subscription.user_id)
            .join(Tier, Tier.id == Subscription.tier_id)
            .filter(
                Subscription.status.in_(["active", "cancelling"]),
                Subscription.current_period_end >= window_start,
                Subscription.current_period_end <= window_end,
            )
            .all()
        )
    finally:
        session.close()

    _logger.info("send_expiry_reminders: %d subscriptions in window", len(rows))
    asyncio.run(_send_emails(rows))


async def _send_emails(
    rows: list[tuple[Subscription, User, Tier]],
) -> None:
    """Send reminder emails for each expiring subscription.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N = len(rows)
    """
    from app.services.email_service import send_expiry_reminder_email

    for subscription, user, tier in rows:
        try:
            await send_expiry_reminder_email(
                to=user.email,
                tier_name=tier.name,
                expires_at=subscription.current_period_end,
            )
        except Exception as exc:
            _logger.error(
                "send_expiry_reminders: email to %s failed: %s", user.email, exc
            )
