"""Response schemas for /api/v1/* endpoints.

# Cyclomatic complexity: 1
# Algorithmic complexity: O(1)
"""
from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel


class StepStatus(str, Enum):
    pending = "pending"
    running = "running"
    done = "done"
    error = "error"


class StepResultResponse(BaseModel):
    status: StepStatus
    step_number: int
    current_stage: Optional[int] = None
    stage_total: Optional[int] = None
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None


class SessionStepSummary(BaseModel):
    step_number: int
    status: str
    has_result: bool


class SessionResponse(BaseModel):
    id: uuid.UUID
    name: Optional[str]
    status: str
    source: str
    created_at: datetime
    steps: list[SessionStepSummary]


class ApiKeyResponse(BaseModel):
    id: uuid.UUID
    name: str
    key_prefix: str
    created_at: datetime
    last_used_at: Optional[datetime]
    expires_at: Optional[datetime]


class ApiKeyCreatedResponse(ApiKeyResponse):
    token: str  # only present on creation
