from typing import Literal

from pydantic import BaseModel


class DependencyCheck(BaseModel):
    status: Literal["ok", "degraded", "unavailable"]
    latency_ms: float | None
    detail: str


class AdapterStatus(BaseModel):
    name: str
    mode: Literal["production", "dev_adapter"]
    configured: bool
    note: str


class HealthSummaryResponse(BaseModel):
    service: str
    organization: str
    version: str
    environment: str
    api_version: str
    status: Literal["healthy", "degraded", "unhealthy"]
    uptime_seconds: float
    timestamp: str


class LivenessResponse(BaseModel):
    status: Literal["alive"]
    timestamp: str


class ReadinessDependencies(BaseModel):
    database: DependencyCheck
    redis: DependencyCheck


class ReadinessResponse(BaseModel):
    status: Literal["healthy", "degraded", "unhealthy"]
    service: str
    version: str
    environment: str
    timestamp: str
    dependencies: ReadinessDependencies
    adapters: dict[str, AdapterStatus]
