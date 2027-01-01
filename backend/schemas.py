"""Pydantic schemas for MempoolSentinel REST and WebSocket API contracts."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class AnalystActionRequest(BaseModel):
    action: Literal["flag_suspicious", "dismiss_false_positive", "reopen"]
    note: str = Field(default="", max_length=500)


class ReplayTriggerRequest(BaseModel):
    burst_size: int = Field(default=12, ge=1, le=30)


class ModeSwitchRequest(BaseModel):
    mode: Literal["live", "replay"]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=128)
    remember_me: bool = False


class AuthUser(BaseModel):
    username: str
    display_name: str
    role: str
    created_at: float
    last_login_at: float | None = None


class LoginResponse(BaseModel):
    ok: bool = True
    user: AuthUser
    expires_at: int
    token_type: str = "bearer"
    access_token: str


class SessionStatusResponse(BaseModel):
    authenticated: bool
    user: AuthUser | None = None
    expires_at: int | None = None
    demo_username: str | None = None
    read_only_telemetry: bool = True


class HealthResponse(BaseModel):
    status: str
    service: str
    read_only_telemetry: bool
    mode: str
    kafka_transport: str
    graph_backend: str
    models_loaded: bool
    processed_transactions: int
    version: str = "2.4.0"


class TelemetrySummary(BaseModel):
    tps: float
    active_unconfirmed_tx: int
    avg_latency_ms: float
    p95_latency_ms: float
    under_1s_ratio: float
    total_scored: int
    high_risk_count: int
    medium_risk_count: int
    flagged_count: int
    mode: str
    live_connected: bool
    read_only_telemetry: bool
    kafka_transport: str
    graph_backend: str
    drift: dict[str, Any]
    model_metrics: dict[str, Any]
