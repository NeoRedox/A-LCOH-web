"""Celery worker configuration.

STATUS: NOT CURRENTLY USED (2026-03-10)
Step execution currently runs synchronously via asyncio.to_thread()
in app/routers/wizard.py. This Celery config is preserved for future
migration to async worker execution.

Configures the Celery app with Redis as broker and result backend.
Tasks are auto-discovered from the ``app.tasks`` package.

Cyclomatic complexity: module-level = 1 (no branching)
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import get_settings

_settings = get_settings()

celery_app = Celery(
    "lcoh_worker",
    broker=_settings.redis_url,
    backend=_settings.redis_url,
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "watchdog-stuck-runs-every-5-min": {
            "task": "watchdog_stuck_runs",
            "schedule": 300.0,  # every 5 minutes
        },
        "recompute-avg-case-seconds": {
            "task": "recompute_avg_case_seconds",
            "schedule": crontab(hour="*", minute="0"),  # every hour on the hour
        },
        "send-expiry-reminders-daily": {
            "task": "send_expiry_reminders",
            "schedule": crontab(hour="9", minute="0"),
        },
    },
)

celery_app.autodiscover_tasks(["app.tasks"])
