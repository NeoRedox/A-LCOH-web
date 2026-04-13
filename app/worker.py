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
)

celery_app.autodiscover_tasks(["app.tasks"])
