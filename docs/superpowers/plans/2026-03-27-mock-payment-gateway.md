# Mock Payment Gateway Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an independent mock payment gateway app at `/srv/docker/admin/mock_payments/` that simulates real webhook flows with HMAC signing, a "bank" confirmation UI, and an admin panel for triggering state changes.

**Architecture:** FastAPI + SQLAlchemy async + PostgreSQL in its own Docker Compose stack (port 6011). Exposes a REST API identical in shape to what Stripe/MercadoPago would expose. Signs outbound webhooks with HMAC-SHA256. Admin panel protected by HTTP Basic Auth.

**Tech Stack:** Python 3.12, FastAPI 0.115, SQLAlchemy 2.0 async, asyncpg, Alembic, Jinja2, Bootstrap 5, httpx, pytest

**Spec:** `docs/superpowers/specs/2026-03-27-payment-system-design.md`

---

## File Map

| File | Responsibility |
|---|---|
| `Dockerfile` | Python 3.12-slim, install requirements |
| `docker-compose.yml` | mock-web (6011) + mock-db (postgres), neoredox_net |
| `requirements.txt` | FastAPI, SQLAlchemy, asyncpg, Alembic, Jinja2, httpx, pytest |
| `.env.example` | Template for MOCK_* env vars |
| `alembic.ini` + `alembic/env.py` | Async Alembic wired to MOCK_DATABASE_URL |
| `app/config.py` | Settings dataclass from env vars |
| `app/db.py` | Async session factory + `get_db` dependency |
| `app/models/base.py` | Base + TimestampMixin + UUIDPrimaryKeyMixin |
| `app/models/payment_intent.py` | PaymentIntent ORM model |
| `app/models/webhook_log.py` | WebhookLog ORM model |
| `app/services/hmac_signer.py` | `sign_payload()` + `verify_signature()` |
| `app/services/webhook_dispatcher.py` | `dispatch_webhook()` — HTTP POST + save log |
| `app/routers/api.py` | `POST /api/v1/checkout/sessions`, `GET /api/v1/checkout/sessions/{id}` |
| `app/routers/checkout.py` | `GET /checkout/{id}`, `POST /checkout/{id}/confirm`, `POST /checkout/{id}/cancel` |
| `app/routers/admin.py` | Admin panel (Basic Auth): list, detail, approve/fail/cancel actions |
| `app/templates/base.html` | Bootstrap 5 base layout |
| `app/templates/checkout/show.html` | "Bank" payment confirmation UI |
| `app/templates/admin/dashboard.html` | List all payment intents |
| `app/templates/admin/intent_detail.html` | Intent detail + action buttons + webhook logs |
| `app/main.py` | FastAPI app, routers, exception handlers |
| `tests/test_hmac_signer.py` | Unit tests for sign/verify |
| `tests/test_mock_api.py` | Unit tests for API router |
| `tests/test_mock_admin.py` | Unit tests for admin auth |

---

## Task 1: Project scaffold

**Files:**
- Create: `/srv/docker/admin/mock_payments/Dockerfile`
- Create: `/srv/docker/admin/mock_payments/docker-compose.yml`
- Create: `/srv/docker/admin/mock_payments/requirements.txt`
- Create: `/srv/docker/admin/mock_payments/.env.example`

- [ ] **Step 1: Create the directory structure**

```bash
mkdir -p /srv/docker/admin/mock_payments/app/{models,services,routers,templates/{checkout,admin}}
mkdir -p /srv/docker/admin/mock_payments/tests
mkdir -p /srv/docker/admin/mock_payments/alembic/versions
touch /srv/docker/admin/mock_payments/app/__init__.py
touch /srv/docker/admin/mock_payments/app/models/__init__.py
touch /srv/docker/admin/mock_payments/app/services/__init__.py
touch /srv/docker/admin/mock_payments/app/routers/__init__.py
touch /srv/docker/admin/mock_payments/tests/__init__.py
```

- [ ] **Step 2: Write `requirements.txt`**

```
fastapi==0.115.*
uvicorn[standard]==0.34.*
sqlalchemy[asyncio]==2.0.*
asyncpg==0.30.*
psycopg2-binary==2.9.*
alembic==1.14.*
jinja2==3.1.*
python-multipart==0.0.*
httpx==0.28.*
pytest==8.3.*
pytest-asyncio==0.24.*
```

- [ ] **Step 3: Write `Dockerfile`**

```dockerfile
FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

- [ ] **Step 4: Write `docker-compose.yml`**

```yaml
services:
  mock-web:
    build: .
    command: uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --reload-dir /app/app
    ports:
      - "6011:8000"
    environment:
      - MOCK_DATABASE_URL=postgresql+asyncpg://mock_user:mock_pass@mock-db:5432/mock_db
      - MOCK_SECRET_KEY=dev-mock-secret-change-me
      - MOCK_GATEWAY_WEBHOOK_SECRET=whsec_dev_secret_here
      - MOCK_ADMIN_USER=admin
      - MOCK_ADMIN_PASSWORD=devpassword
      - MOCK_DEBUG=true
      - MOCK_BASE_URL=http://10.27.43.53:6011
    volumes:
      - ./app:/app/app
      - ./alembic:/app/alembic
    networks:
      - mock_net
      - neoredox_net
    depends_on:
      - mock-db

  mock-db:
    image: postgres:16-alpine
    environment:
      - POSTGRES_DB=mock_db
      - POSTGRES_USER=mock_user
      - POSTGRES_PASSWORD=mock_pass
    volumes:
      - mock_payments_postgres_data:/var/lib/postgresql/data
    networks:
      - mock_net

volumes:
  mock_payments_postgres_data:

networks:
  mock_net:
    driver: bridge
  neoredox_net:
    external: true
```

- [ ] **Step 5: Write `.env.example`**

```
MOCK_DATABASE_URL=postgresql+asyncpg://mock_user:mock_pass@mock-db:5432/mock_db
MOCK_SECRET_KEY=change-me-in-production
MOCK_GATEWAY_WEBHOOK_SECRET=whsec_change_me
MOCK_BASE_URL=http://10.27.43.53:6011
MOCK_ADMIN_USER=admin
MOCK_ADMIN_PASSWORD=change-me-in-production
MOCK_DEBUG=false
```

- [ ] **Step 6: Commit**

```bash
git add /srv/docker/admin/mock_payments/
git commit -m "feat(mock-gateway): scaffold project structure"
```

---

## Task 2: Config, DB base, and models

**Files:**
- Create: `app/config.py`
- Create: `app/db.py`
- Create: `app/models/base.py`
- Create: `app/models/payment_intent.py`
- Create: `app/models/webhook_log.py`
- Modify: `app/models/__init__.py`

- [ ] **Step 1: Write `app/config.py`**

```python
"""Application configuration.

All settings read from environment variables. Never hardcode credentials.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass(frozen=True)
class Settings:
    """Immutable settings from environment variables.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    database_url: str = field(
        default_factory=lambda: os.environ.get(
            "MOCK_DATABASE_URL",
            "postgresql+asyncpg://mock_user:mock_pass@mock-db:5432/mock_db",
        )
    )
    secret_key: str = field(
        default_factory=lambda: os.environ.get("MOCK_SECRET_KEY", "change-me")
    )
    gateway_webhook_secret: str = field(
        default_factory=lambda: os.environ.get(
            "MOCK_GATEWAY_WEBHOOK_SECRET", "whsec_dev"
        )
    )
    base_url: str = field(
        default_factory=lambda: os.environ.get(
            "MOCK_BASE_URL", "http://10.27.43.53:6011"
        )
    )
    admin_user: str = field(
        default_factory=lambda: os.environ.get("MOCK_ADMIN_USER", "admin")
    )
    admin_password: str = field(
        default_factory=lambda: os.environ.get("MOCK_ADMIN_PASSWORD", "devpassword")
    )
    debug: bool = field(
        default_factory=lambda: os.environ.get("MOCK_DEBUG", "false").lower()
        in ("true", "1", "yes")
    )


def get_settings() -> Settings:
    """Return Settings from environment.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return Settings()
```

- [ ] **Step 2: Write `app/db.py`**

```python
"""Async database session factory.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import get_settings

settings = get_settings()

_engine = create_async_engine(settings.database_url, echo=settings.debug)
_session_factory = async_sessionmaker(_engine, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency yielding an async DB session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    async with _session_factory() as session:
        yield session
```

- [ ] **Step 3: Write `app/models/base.py`**

```python
"""SQLAlchemy declarative base and common mixins."""
from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    """Adds created_at and updated_at columns.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class UUIDPrimaryKeyMixin:
    """Adds UUID primary key.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
```

- [ ] **Step 4: Write `app/models/payment_intent.py`**

```python
"""PaymentIntent model."""
from __future__ import annotations

import uuid
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import Numeric, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.webhook_log import WebhookLog


class PaymentIntent(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Represents a payment session created by an external app (e.g. A_LCOH).

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "payment_intents"

    external_ref: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    amount_usd: Mapped[float] = mapped_column(Numeric, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(
        Text, server_default="pending", nullable=False
    )  # pending | approved | failed | cancelled
    webhook_url: Mapped[str] = mapped_column(Text, nullable=False)
    success_url: Mapped[str] = mapped_column(Text, nullable=False)
    cancel_url: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[Optional[dict[str, Any]]] = mapped_column(
        JSONB, nullable=True
    )

    webhook_logs: Mapped[list[WebhookLog]] = relationship(back_populates="intent")
```

- [ ] **Step 5: Write `app/models/webhook_log.py`**

```python
"""WebhookLog model — audit trail of dispatched webhooks."""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.models.payment_intent import PaymentIntent


class WebhookLog(UUIDPrimaryKeyMixin, Base):
    """One row per webhook dispatch attempt.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    __tablename__ = "webhook_logs"

    payment_intent_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("payment_intents.id"), nullable=False
    )
    event_id: Mapped[str] = mapped_column(Text, unique=True, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    http_status: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    error_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    intent: Mapped[PaymentIntent] = relationship(back_populates="webhook_logs")
```

- [ ] **Step 6: Update `app/models/__init__.py`**

```python
from app.models.base import Base
from app.models.payment_intent import PaymentIntent
from app.models.webhook_log import WebhookLog

__all__ = ["Base", "PaymentIntent", "WebhookLog"]
```

- [ ] **Step 7: Commit**

```bash
git add app/config.py app/db.py app/models/
git commit -m "feat(mock-gateway): add config, DB base, and ORM models"
```

---

## Task 3: HMAC signer + tests

**Files:**
- Create: `app/services/hmac_signer.py`
- Create: `tests/test_hmac_signer.py`

- [ ] **Step 1: Write failing tests**

`tests/test_hmac_signer.py`:
```python
"""Unit tests for HMAC signer.

# Cyclomatic complexity: 1 per test
# Algorithmic complexity: O(1) per test
"""
from app.services.hmac_signer import sign_payload, verify_signature


def test_sign_payload_returns_sha256_prefix() -> None:
    """sign_payload always returns 'sha256=<hex>'."""
    sig = sign_payload(b"hello", "secret")
    assert sig.startswith("sha256=")
    assert len(sig) == len("sha256=") + 64  # 32-byte digest = 64 hex chars


def test_verify_signature_valid() -> None:
    """verify_signature accepts a correctly signed payload."""
    payload = b'{"event": "payment.succeeded"}'
    secret = "test-secret"
    sig = sign_payload(payload, secret)
    assert verify_signature(payload, sig, secret) is True


def test_verify_signature_wrong_secret() -> None:
    """verify_signature rejects a signature made with a different secret."""
    payload = b'{"event": "payment.succeeded"}'
    sig = sign_payload(payload, "correct-secret")
    assert verify_signature(payload, sig, "wrong-secret") is False


def test_verify_signature_tampered_payload() -> None:
    """verify_signature rejects a valid signature over different bytes."""
    secret = "secret"
    sig = sign_payload(b"original", secret)
    assert verify_signature(b"tampered", sig, secret) is False


def test_verify_signature_missing_prefix() -> None:
    """verify_signature rejects header without sha256= prefix."""
    payload = b"data"
    assert verify_signature(payload, "abc123", "secret") is False


def test_verify_signature_empty_header() -> None:
    """verify_signature rejects empty header string."""
    assert verify_signature(b"data", "", "secret") is False
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
cd /srv/docker/admin/mock_payments
docker compose run --rm mock-web pytest tests/test_hmac_signer.py -v 2>&1 | tail -20
```

Expected: `ImportError: cannot import name 'sign_payload'`

- [ ] **Step 3: Implement `app/services/hmac_signer.py`**

```python
"""HMAC-SHA256 signing utilities for webhook payloads.

Uses Python's built-in hmac module — no external dependencies.
"""
from __future__ import annotations

import hashlib
import hmac


def sign_payload(payload: bytes, secret: str) -> str:
    """Return HMAC-SHA256 signature as 'sha256=<hex>'.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N = len(payload)
    """
    mac = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256)
    return f"sha256={mac.hexdigest()}"


def verify_signature(payload: bytes, header: str, secret: str) -> bool:
    """Return True if header matches HMAC-SHA256 of payload with secret.

    Uses hmac.compare_digest to prevent timing attacks.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(N) where N = len(payload)
    """
    if not header:
        return False
    expected = sign_payload(payload, secret)
    return hmac.compare_digest(expected, header)
```

- [ ] **Step 4: Run tests — confirm they pass**

```bash
docker compose run --rm mock-web pytest tests/test_hmac_signer.py -v
```

Expected: `6 passed`

- [ ] **Step 5: Commit**

```bash
git add app/services/hmac_signer.py tests/test_hmac_signer.py
git commit -m "feat(mock-gateway): add HMAC signer with tests (TDD)"
```

---

## Task 4: Alembic setup + initial migration

**Files:**
- Create: `alembic.ini`
- Create: `alembic/env.py`
- Create: `alembic/versions/<hash>_initial_schema.py`

- [ ] **Step 1: Write `alembic.ini`**

```ini
[alembic]
script_location = alembic
sqlalchemy.url =

[loggers]
keys = root,sqlalchemy,alembic

[handlers]
keys = console

[formatters]
keys = generic

[logger_root]
level = WARN
handlers = console
qualname =

[logger_sqlalchemy]
level = WARN
handlers =
qualname = sqlalchemy.engine

[logger_alembic]
level = INFO
handlers =
qualname = alembic

[handler_console]
class = StreamHandler
args = (sys.stderr,)
level = NOTSET
formatter = generic

[formatter_generic]
format = %(levelname)-5.5s [%(name)s] %(message)s
datefmt = %H:%M:%S
```

- [ ] **Step 2: Write `alembic/env.py`**

```python
"""Alembic async migration environment for mock_payments."""
from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy.ext.asyncio import async_engine_from_config
from sqlalchemy import pool

from app.config import get_settings

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

from app.models import Base  # noqa: E402

target_metadata = Base.metadata

settings = get_settings()
config.set_main_option("sqlalchemy.url", settings.database_url)


def run_migrations_offline() -> None:
    """Run migrations in offline mode.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    url = config.get_main_option("sqlalchemy.url", "")
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    """Execute migrations synchronously within an async connection.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(M) where M = number of migrations
    """
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Run migrations using async engine.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(M) where M = number of migrations
    """
    cfg = config.get_section(config.config_ini_section, {})
    cfg["sqlalchemy.url"] = settings.database_url
    connectable = async_engine_from_config(
        cfg, prefix="sqlalchemy.", poolclass=pool.NullPool
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    """Entry point for online migration mode.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(M)
    """
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
```

- [ ] **Step 3: Build the container and generate the migration**

```bash
cd /srv/docker/admin/mock_payments
docker compose build mock-web
docker compose up -d mock-db
sleep 3  # wait for postgres to be ready
docker compose run --rm mock-web alembic revision --autogenerate -m "initial schema"
```

Expected: a new file in `alembic/versions/`

- [ ] **Step 4: Apply the migration**

```bash
docker compose run --rm mock-web alembic upgrade head
```

Expected: `Running upgrade  -> <hash>, initial schema`

- [ ] **Step 5: Commit**

```bash
git add alembic.ini alembic/
git commit -m "feat(mock-gateway): add Alembic setup and initial schema migration"
```

---

## Task 5: Webhook dispatcher + tests

**Files:**
- Create: `app/services/webhook_dispatcher.py`
- Create: `tests/test_webhook_dispatcher.py`

- [ ] **Step 1: Write failing tests**

`tests/test_webhook_dispatcher.py`:
```python
"""Unit tests for webhook dispatcher.

Tests the dispatch logic using a mock HTTP client.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.webhook_dispatcher import build_event_payload, dispatch_webhook


def test_build_event_payload_structure() -> None:
    """build_event_payload returns required fields."""
    intent_id = str(uuid.uuid4())
    external_ref = str(uuid.uuid4())
    payload = build_event_payload(
        event_type="payment.succeeded",
        session_id=intent_id,
        external_ref=external_ref,
        metadata={"user_id": "abc"},
    )
    assert payload["event"] == "payment.succeeded"
    assert payload["session_id"] == intent_id
    assert payload["external_ref"] == external_ref
    assert payload["metadata"]["user_id"] == "abc"
    assert payload["id"].startswith("evt_")
    assert "timestamp" in payload


def test_build_event_payload_unique_ids() -> None:
    """Each call to build_event_payload generates a unique event id."""
    p1 = build_event_payload("payment.succeeded", "s1", "r1", {})
    p2 = build_event_payload("payment.succeeded", "s1", "r1", {})
    assert p1["id"] != p2["id"]
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose run --rm mock-web pytest tests/test_webhook_dispatcher.py -v 2>&1 | tail -10
```

Expected: `ImportError`

- [ ] **Step 3: Implement `app/services/webhook_dispatcher.py`**

```python
"""Webhook dispatcher — sends signed webhook events to external apps.

Single attempt per call. Timeout: 5 seconds. No automatic retry.
Results are persisted to webhook_logs regardless of success/failure.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.webhook_log import WebhookLog
from app.models.payment_intent import PaymentIntent
from app.services.hmac_signer import sign_payload


_DISPATCH_TIMEOUT_S = 5.0


def build_event_payload(
    event_type: str,
    session_id: str,
    external_ref: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Build a webhook event payload dict.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return {
        "id": f"evt_{uuid.uuid4().hex}",
        "event": event_type,
        "session_id": session_id,
        "external_ref": external_ref,
        "metadata": metadata,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


async def dispatch_webhook(
    db: AsyncSession,
    intent: PaymentIntent,
    event_type: str,
    webhook_secret: str,
) -> WebhookLog:
    """Send a signed webhook to intent.webhook_url and persist the log entry.

    Makes a single HTTP POST with a 5-second timeout. Records the result
    (http_status or error_detail) in webhook_logs regardless of outcome.

    # Cyclomatic complexity: 3
    # Algorithmic complexity: O(1)
    """
    payload_dict = build_event_payload(
        event_type=event_type,
        session_id=str(intent.id),
        external_ref=intent.external_ref,
        metadata=intent.metadata_json or {},
    )
    body_bytes = json.dumps(payload_dict, separators=(",", ":")).encode("utf-8")
    signature = sign_payload(body_bytes, webhook_secret)

    http_status: int | None = None
    error_detail: str | None = None

    try:
        async with httpx.AsyncClient(timeout=_DISPATCH_TIMEOUT_S) as client:
            response = await client.post(
                intent.webhook_url,
                content=body_bytes,
                headers={
                    "Content-Type": "application/json",
                    "X-Gateway-Signature": signature,
                },
            )
            http_status = response.status_code
    except httpx.TimeoutException:
        error_detail = "Request timed out after 5 seconds"
    except httpx.RequestError as exc:
        error_detail = f"HTTP request failed: {exc}"

    log = WebhookLog(
        payment_intent_id=intent.id,
        event_id=payload_dict["id"],
        event_type=event_type,
        payload=payload_dict,
        http_status=http_status,
        error_detail=error_detail,
    )
    db.add(log)
    await db.flush()
    return log
```

- [ ] **Step 4: Run tests — confirm they pass**

```bash
docker compose run --rm mock-web pytest tests/test_webhook_dispatcher.py -v
```

Expected: `2 passed`

- [ ] **Step 5: Commit**

```bash
git add app/services/webhook_dispatcher.py tests/test_webhook_dispatcher.py
git commit -m "feat(mock-gateway): add webhook dispatcher with tests (TDD)"
```

---

## Task 6: REST API router + tests

**Files:**
- Create: `app/routers/api.py`
- Create: `tests/test_mock_api.py`

- [ ] **Step 1: Write failing tests**

`tests/test_mock_api.py`:
```python
"""Unit tests for the REST API router (import-level)."""
from __future__ import annotations

import inspect

from app.routers import api


def test_api_router_has_correct_prefix() -> None:
    """API router uses /api/v1 prefix."""
    assert api.router.prefix == "/api/v1"


def test_checkout_session_route_exists() -> None:
    """POST /api/v1/checkout/sessions route is defined."""
    paths = [r.path for r in api.router.routes]
    assert "/checkout/sessions" in paths


def test_get_session_route_exists() -> None:
    """GET /api/v1/checkout/sessions/{session_id} route is defined."""
    paths = [r.path for r in api.router.routes]
    assert "/checkout/sessions/{session_id}" in paths
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose run --rm mock-web pytest tests/test_mock_api.py -v 2>&1 | tail -10
```

- [ ] **Step 3: Implement `app/routers/api.py`**

```python
"""REST API router — mimics the interface of a real payment gateway.

Exposes:
  POST /api/v1/checkout/sessions   — create a payment session
  GET  /api/v1/checkout/sessions/{session_id} — query session status
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.payment_intent import PaymentIntent

router = APIRouter(prefix="/api/v1", tags=["api"])
settings = get_settings()


class CreateSessionRequest(BaseModel):
    """Body schema for creating a checkout session.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """

    external_ref: str
    amount_usd: float
    description: str
    webhook_url: str
    success_url: str
    cancel_url: str
    metadata: dict[str, str] = {}


@router.post("/checkout/sessions", status_code=201)
async def create_checkout_session(
    body: CreateSessionRequest,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Create a new payment intent and return checkout URL.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    intent = PaymentIntent(
        external_ref=body.external_ref,
        amount_usd=body.amount_usd,
        description=body.description,
        webhook_url=body.webhook_url,
        success_url=body.success_url,
        cancel_url=body.cancel_url,
        metadata_json=body.metadata,
    )
    db.add(intent)
    await db.commit()
    await db.refresh(intent)

    return {
        "session_id": str(intent.id),
        "checkout_url": f"{settings.base_url}/checkout/{intent.id}",
    }


@router.get("/checkout/sessions/{session_id}")
async def get_checkout_session(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Return the status of a payment session.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    intent = await db.get(PaymentIntent, session_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="Session not found")

    return {
        "session_id": str(intent.id),
        "status": intent.status,
        "external_ref": intent.external_ref,
        "metadata": intent.metadata_json or {},
    }
```

- [ ] **Step 4: Run tests — confirm they pass**

```bash
docker compose run --rm mock-web pytest tests/test_mock_api.py -v
```

Expected: `3 passed`

- [ ] **Step 5: Commit**

```bash
git add app/routers/api.py tests/test_mock_api.py
git commit -m "feat(mock-gateway): add REST API router with tests (TDD)"
```

---

## Task 7: Checkout UI (the "bank" page)

**Files:**
- Create: `app/templates/base.html`
- Create: `app/templates/checkout/show.html`
- Create: `app/routers/checkout.py`

- [ ] **Step 1: Write `app/templates/base.html`**

```html
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{% block title %}Mock Payment Gateway{% endblock %}</title>
    <link href="https://cdn.jsdelivr.net/npm/bootstrap@5.3.3/dist/css/bootstrap.min.css" rel="stylesheet">
    <link href="https://cdn.jsdelivr.net/npm/bootstrap-icons@1.11.3/font/bootstrap-icons.min.css" rel="stylesheet">
</head>
<body class="bg-light">
<nav class="navbar navbar-dark bg-dark mb-4">
    <div class="container">
        <span class="navbar-brand"><i class="bi bi-bank"></i> MockBank Gateway</span>
        <small class="text-warning">⚠ Development mock — not a real bank</small>
    </div>
</nav>
<div class="container">
    {% block content %}{% endblock %}
</div>
</body>
</html>
```

- [ ] **Step 2: Write `app/templates/checkout/show.html`**

```html
{% extends "base.html" %}
{% block title %}Confirm Payment — MockBank{% endblock %}
{% block content %}
<div class="row justify-content-center">
    <div class="col-md-6">
        {% if intent.status != 'pending' %}
        <div class="alert alert-secondary">
            This payment is already <strong>{{ intent.status }}</strong>.
        </div>
        {% else %}
        <div class="card shadow-sm">
            <div class="card-header bg-primary text-white">
                <h5 class="mb-0"><i class="bi bi-credit-card"></i> Payment Details</h5>
            </div>
            <div class="card-body">
                <p class="text-muted small mb-1">Description</p>
                <p class="fw-bold">{{ intent.description }}</p>
                <p class="text-muted small mb-1">Amount</p>
                <h3 class="text-success">${{ "%.2f"|format(intent.amount_usd) }} USD</h3>
                <hr>
                <p class="text-muted small">
                    <i class="bi bi-shield-check text-success"></i>
                    This is a development mock. No real money is charged.
                </p>
            </div>
            <div class="card-footer d-flex gap-2 justify-content-end">
                <form method="post" action="/checkout/{{ intent.id }}/cancel">
                    <button type="submit" class="btn btn-outline-danger">
                        <i class="bi bi-x-circle"></i> Cancel
                    </button>
                </form>
                <form method="post" action="/checkout/{{ intent.id }}/confirm">
                    <button type="submit" class="btn btn-success">
                        <i class="bi bi-check-circle"></i> Confirm Payment
                    </button>
                </form>
            </div>
        </div>
        {% endif %}
    </div>
</div>
{% endblock %}
```

- [ ] **Step 3: Write `app/routers/checkout.py`**

```python
"""Checkout UI router — the 'bank' confirmation pages shown to payers."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.payment_intent import PaymentIntent
from app.services.webhook_dispatcher import dispatch_webhook

router = APIRouter(tags=["checkout"])
templates = Jinja2Templates(directory="app/templates")
settings = get_settings()


@router.get("/checkout/{session_id}", response_class=HTMLResponse)
async def show_checkout(
    request: Request,
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Display the 'bank' payment confirmation page.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    intent = await db.get(PaymentIntent, session_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="Payment session not found")
    return templates.TemplateResponse(
        "checkout/show.html", {"request": request, "intent": intent}
    )


@router.post("/checkout/{session_id}/confirm")
async def confirm_payment(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Mark payment as approved, dispatch webhook, redirect to success_url.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    intent = await db.get(PaymentIntent, session_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if intent.status != "pending":
        return RedirectResponse(url=intent.success_url, status_code=303)

    intent.status = "approved"
    await db.flush()
    await dispatch_webhook(db, intent, "payment.succeeded", settings.gateway_webhook_secret)
    await db.commit()
    return RedirectResponse(url=intent.success_url, status_code=303)


@router.post("/checkout/{session_id}/cancel")
async def cancel_payment(
    session_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Mark payment as cancelled, dispatch webhook, redirect to cancel_url.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    intent = await db.get(PaymentIntent, session_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="Session not found")
    if intent.status != "pending":
        return RedirectResponse(url=intent.cancel_url, status_code=303)

    intent.status = "cancelled"
    await db.flush()
    await dispatch_webhook(db, intent, "payment.cancelled", settings.gateway_webhook_secret)
    await db.commit()
    return RedirectResponse(url=intent.cancel_url, status_code=303)
```

- [ ] **Step 4: Commit**

```bash
git add app/routers/checkout.py app/templates/
git commit -m "feat(mock-gateway): add checkout confirmation UI"
```

---

## Task 8: Admin panel

**Files:**
- Create: `app/routers/admin.py`
- Create: `app/templates/admin/dashboard.html`
- Create: `app/templates/admin/intent_detail.html`
- Create: `tests/test_mock_admin.py`

- [ ] **Step 1: Write failing tests**

`tests/test_mock_admin.py`:
```python
"""Unit tests for admin router structure."""
from __future__ import annotations

from app.routers import admin


def test_admin_router_prefix() -> None:
    """Admin router uses /admin prefix."""
    assert admin.router.prefix == "/admin"


def test_admin_routes_defined() -> None:
    """All expected admin routes are declared."""
    paths = [r.path for r in admin.router.routes]
    assert "/" in paths
    assert "/intents/{intent_id}" in paths
    assert "/intents/{intent_id}/approve" in paths
    assert "/intents/{intent_id}/fail" in paths
    assert "/intents/{intent_id}/cancel" in paths
```

- [ ] **Step 2: Run tests — confirm they fail**

```bash
docker compose run --rm mock-web pytest tests/test_mock_admin.py -v 2>&1 | tail -10
```

- [ ] **Step 3: Write `app/templates/admin/dashboard.html`**

```html
{% extends "base.html" %}
{% block title %}Admin — Payment Intents{% endblock %}
{% block content %}
<div class="d-flex justify-content-between align-items-center mb-3">
    <h4>Payment Intents</h4>
    <span class="badge bg-secondary">{{ intents|length }} total</span>
</div>
<table class="table table-hover bg-white shadow-sm rounded">
    <thead class="table-dark">
        <tr>
            <th>External Ref</th>
            <th>Description</th>
            <th>Amount</th>
            <th>Status</th>
            <th>Created</th>
            <th></th>
        </tr>
    </thead>
    <tbody>
    {% for intent in intents %}
    <tr>
        <td class="font-monospace small">{{ intent.external_ref[:8] }}…</td>
        <td>{{ intent.description }}</td>
        <td>${{ "%.2f"|format(intent.amount_usd) }}</td>
        <td>
            {% if intent.status == 'approved' %}<span class="badge bg-success">approved</span>
            {% elif intent.status == 'failed' %}<span class="badge bg-danger">failed</span>
            {% elif intent.status == 'cancelled' %}<span class="badge bg-secondary">cancelled</span>
            {% else %}<span class="badge bg-warning text-dark">pending</span>{% endif %}
        </td>
        <td class="small text-muted">{{ intent.created_at.strftime('%Y-%m-%d %H:%M') }}</td>
        <td><a href="/admin/intents/{{ intent.id }}" class="btn btn-sm btn-outline-primary">Detail</a></td>
    </tr>
    {% else %}
    <tr><td colspan="6" class="text-center text-muted">No payment intents yet.</td></tr>
    {% endfor %}
    </tbody>
</table>
{% endblock %}
```

- [ ] **Step 4: Write `app/templates/admin/intent_detail.html`**

```html
{% extends "base.html" %}
{% block title %}Intent {{ intent.id }} — Admin{% endblock %}
{% block content %}
<a href="/admin/" class="btn btn-sm btn-outline-secondary mb-3">← Back</a>

<div class="card mb-3">
    <div class="card-header d-flex justify-content-between">
        <span>Intent <code>{{ intent.id }}</code></span>
        {% if intent.status == 'approved' %}<span class="badge bg-success">approved</span>
        {% elif intent.status == 'failed' %}<span class="badge bg-danger">failed</span>
        {% elif intent.status == 'cancelled' %}<span class="badge bg-secondary">cancelled</span>
        {% else %}<span class="badge bg-warning text-dark">pending</span>{% endif %}
    </div>
    <div class="card-body">
        <p><strong>Description:</strong> {{ intent.description }}</p>
        <p><strong>Amount:</strong> ${{ "%.2f"|format(intent.amount_usd) }}</p>
        <p><strong>External Ref:</strong> <code>{{ intent.external_ref }}</code></p>
        <p><strong>Webhook URL:</strong> {{ intent.webhook_url }}</p>
    </div>
    {% if intent.status == 'pending' %}
    <div class="card-footer d-flex gap-2">
        <form method="post" action="/admin/intents/{{ intent.id }}/approve">
            <button class="btn btn-success btn-sm">✓ Approve (fire payment.succeeded)</button>
        </form>
        <form method="post" action="/admin/intents/{{ intent.id }}/fail">
            <button class="btn btn-danger btn-sm">✗ Fail (fire payment.failed)</button>
        </form>
        <form method="post" action="/admin/intents/{{ intent.id }}/cancel">
            <button class="btn btn-secondary btn-sm">Cancel (fire payment.cancelled)</button>
        </form>
    </div>
    {% endif %}
</div>

<h5>Webhook Logs ({{ logs|length }})</h5>
<table class="table table-sm bg-white shadow-sm">
    <thead><tr><th>Event ID</th><th>Type</th><th>HTTP Status</th><th>Error</th><th>Sent At</th></tr></thead>
    <tbody>
    {% for log in logs %}
    <tr>
        <td class="font-monospace small">{{ log.event_id[:12] }}…</td>
        <td>{{ log.event_type }}</td>
        <td>{% if log.http_status %}<span class="badge bg-{{ 'success' if log.http_status == 200 else 'danger' }}">{{ log.http_status }}</span>{% else %}—{% endif %}</td>
        <td class="small text-danger">{{ log.error_detail or '' }}</td>
        <td class="small text-muted">{{ log.sent_at.strftime('%H:%M:%S') }}</td>
    </tr>
    {% else %}
    <tr><td colspan="5" class="text-center text-muted">No webhooks dispatched yet.</td></tr>
    {% endfor %}
    </tbody>
</table>
{% endblock %}
```

- [ ] **Step 5: Write `app/routers/admin.py`**

```python
"""Admin panel router — protected by HTTP Basic Auth.

Allows triggering payment state changes (approve/fail/cancel) for testing.
All routes require valid MOCK_ADMIN_USER / MOCK_ADMIN_PASSWORD credentials.
"""
from __future__ import annotations

import secrets
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.requests import Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import get_db
from app.models.payment_intent import PaymentIntent
from app.models.webhook_log import WebhookLog
from app.services.webhook_dispatcher import dispatch_webhook

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="app/templates")
_http_basic = HTTPBasic()
settings = get_settings()


def require_admin(
    credentials: Annotated[HTTPBasicCredentials, Depends(_http_basic)],
) -> None:
    """Enforce HTTP Basic Auth using env-configured credentials.

    Uses secrets.compare_digest to prevent timing attacks.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    ok_user = secrets.compare_digest(credentials.username, settings.admin_user)
    ok_pass = secrets.compare_digest(credentials.password, settings.admin_password)
    if not (ok_user and ok_pass):
        raise HTTPException(
            status_code=401,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Basic"},
        )


@router.get("/", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    _: None = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """List all payment intents.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(N) where N = number of intents
    """
    stmt = select(PaymentIntent).order_by(PaymentIntent.created_at.desc())
    intents = (await db.execute(stmt)).scalars().all()
    return templates.TemplateResponse(
        "admin/dashboard.html", {"request": request, "intents": intents}
    )


@router.get("/intents/{intent_id}", response_class=HTMLResponse)
async def intent_detail(
    request: Request,
    intent_id: uuid.UUID,
    _: None = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show intent detail with webhook logs and action buttons.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(L) where L = number of logs
    """
    intent = await db.get(PaymentIntent, intent_id)
    if intent is None:
        raise HTTPException(status_code=404, detail="Intent not found")
    stmt = select(WebhookLog).where(
        WebhookLog.payment_intent_id == intent_id
    ).order_by(WebhookLog.sent_at.desc())
    logs = (await db.execute(stmt)).scalars().all()
    return templates.TemplateResponse(
        "admin/intent_detail.html", {"request": request, "intent": intent, "logs": logs}
    )


def _admin_action(event_type: str, new_status: str):
    """Factory for approve/fail/cancel route handlers.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    async def _handler(
        intent_id: uuid.UUID,
        _: None = Depends(require_admin),
        db: AsyncSession = Depends(get_db),
    ) -> RedirectResponse:
        """Trigger a state transition and dispatch the corresponding webhook.

        # Cyclomatic complexity: 2
        # Algorithmic complexity: O(1)
        """
        intent = await db.get(PaymentIntent, intent_id)
        if intent is None:
            raise HTTPException(status_code=404, detail="Intent not found")
        intent.status = new_status
        await db.flush()
        await dispatch_webhook(db, intent, event_type, settings.gateway_webhook_secret)
        await db.commit()
        return RedirectResponse(url=f"/admin/intents/{intent_id}", status_code=303)
    return _handler


router.add_api_route(
    "/intents/{intent_id}/approve",
    _admin_action("payment.succeeded", "approved"),
    methods=["POST"],
)
router.add_api_route(
    "/intents/{intent_id}/fail",
    _admin_action("payment.failed", "failed"),
    methods=["POST"],
)
router.add_api_route(
    "/intents/{intent_id}/cancel",
    _admin_action("payment.cancelled", "cancelled"),
    methods=["POST"],
)
```

- [ ] **Step 6: Run tests — confirm they pass**

```bash
docker compose run --rm mock-web pytest tests/test_mock_admin.py -v
```

Expected: `2 passed`

- [ ] **Step 7: Commit**

```bash
git add app/routers/admin.py app/templates/admin/ tests/test_mock_admin.py
git commit -m "feat(mock-gateway): add admin panel with Basic Auth"
```

---

## Task 9: Wire app together and smoke test

**Files:**
- Create: `app/main.py`

- [ ] **Step 1: Write `app/main.py`**

```python
"""Mock Payment Gateway — FastAPI application entry point."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.templating import Jinja2Templates

from app.config import get_settings
from app.routers.admin import router as admin_router
from app.routers.api import router as api_router
from app.routers.checkout import router as checkout_router

settings = get_settings()

app = FastAPI(
    title="Mock Payment Gateway",
    debug=settings.debug,
)

app.include_router(api_router)
app.include_router(checkout_router)
app.include_router(admin_router)


@app.get("/health")
async def health() -> dict:
    """Health check endpoint.

    # Cyclomatic complexity: 1
    # Algorithmic complexity: O(1)
    """
    return {"status": "ok", "service": "mock-payment-gateway"}
```

- [ ] **Step 2: Start the full stack**

```bash
cd /srv/docker/admin/mock_payments
docker compose up -d
docker compose run --rm mock-web alembic upgrade head
```

- [ ] **Step 3: Run all tests**

```bash
docker compose run --rm mock-web pytest tests/ -v
```

Expected: all tests pass

- [ ] **Step 4: Smoke test the API**

```bash
# Create a session (webhook_url points at A_LCOH's webhook endpoint)
curl -s -X POST http://10.27.43.53:6011/api/v1/checkout/sessions \
  -H "Content-Type: application/json" \
  -d '{"external_ref":"test-001","amount_usd":29.00,"description":"Pro Plan","webhook_url":"http://a_lcoh-lcoh-web-1:8000/billing/webhook","success_url":"http://10.27.43.53:6010/billing/success","cancel_url":"http://10.27.43.53:6010/billing/cancel","metadata":{}}' \
  | grep -o '"session_id":"[^"]*"'
```

Expected: prints `"session_id":"<uuid>"`

Also verify the checkout URL is absolute:
```bash
curl -s -X POST http://10.27.43.53:6011/api/v1/checkout/sessions \
  -H "Content-Type: application/json" \
  -d '{"external_ref":"test-002","amount_usd":0,"description":"Test","webhook_url":"http://a_lcoh-lcoh-web-1:8000/billing/webhook","success_url":"http://10.27.43.53:6010/billing/success","cancel_url":"http://10.27.43.53:6010/billing/cancel","metadata":{}}' \
  | grep -o '"checkout_url":"[^"]*"'
```

Expected: `"checkout_url":"http://10.27.43.53:6011/checkout/<uuid>"` (absolute URL)

- [ ] **Step 5: Commit**

```bash
git add app/main.py
git commit -m "feat(mock-gateway): wire app together — mock gateway complete"
```
