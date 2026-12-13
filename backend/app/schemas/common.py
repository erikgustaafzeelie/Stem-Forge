from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class HealthLiveResponse(BaseModel):
    status: str = Field(default="ok")


class HealthCheckComponent(BaseModel):
    ok: bool
    detail: str | None = None


class HealthReadyResponse(BaseModel):
    status: str
    checks: dict[str, HealthCheckComponent]
