import asyncio
import time
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.core.config import Settings, get_settings
from app.db.session import DatabaseManager, get_db_manager
from app.queue.redis_client import RedisManager, get_redis_manager
from app.schemas.health import (
    AdapterStatus,
    DependencyCheck,
    HealthSummaryResponse,
    LivenessResponse,
    ReadinessDependencies,
    ReadinessResponse,
)

router = APIRouter(prefix="/health", tags=["Health"])

_STARTED_AT = time.monotonic()


def _build_adapter_statuses(settings: Settings) -> dict[str, AdapterStatus]:
    return {
        "ai_intelligence": AdapterStatus(
            name="GeminiIntelligenceProvider"
            if settings.ai_provider_mode == "production"
            else "DevelopmentIntelligenceAdapter",
            mode=settings.ai_provider_mode,
            configured=settings.gemini_configured
            if settings.ai_provider_mode == "production"
            else True,
            note=(
                f"Gemini model '{settings.gemini_model}' configured."
                if settings.ai_provider_mode == "production" and settings.gemini_configured
                else "Development adapter active (no live Gemini API calls)."
            ),
        ),
        "review_ingestion": AdapterStatus(
            name="DevelopmentReviewIngestionAdapter"
            if settings.ingestion_adapter_mode == "dev_adapter"
            else "LiveReviewConnectors",
            mode=settings.ingestion_adapter_mode,
            configured=True,
            note="Development adapter returning synthetic sample records until Phase 1 connectors.",
        ),
        "notifications": AdapterStatus(
            name="DevelopmentNotificationAdapter"
            if settings.notification_adapter_mode == "dev_adapter"
            else "ProductionNotificationDispatcher",
            mode=settings.notification_adapter_mode,
            configured=True,
            note="Development adapter capturing alerts locally (no external email/webhook sends).",
        ),
        "authentication": AdapterStatus(
            name="JWT+SessionVerifier"
            if settings.auth_mode == "jwt"
            else "DevelopmentAuthAdapter",
            mode="production" if settings.auth_mode == "jwt" else "dev_adapter",
            configured=True,
            note=(
                "Database-verified JWT sessions and granular RBAC active."
                if settings.auth_mode == "jwt"
                else "JWT sessions + development auth adapter active for local testing."
            ),
        ),
        "google_signin_oauth": AdapterStatus(
            name="GoogleSignInOAuth (Identity Only)",
            mode=settings.google_signin_mode,
            configured=settings.google_signin_configured
            if settings.google_signin_mode == "production"
            else True,
            note="Separate identity OAuth (openid email profile only).",
        ),
        "google_business_profile_oauth": AdapterStatus(
            name="GoogleBusinessProfileOAuth (Integration Only)",
            mode=settings.google_gbp_mode,
            configured=settings.google_gbp_configured
            if settings.google_gbp_mode == "production"
            else True,
            note="Separate GBP consent flow (business.manage scope, encrypted token storage).",
        ),
    }


@router.get("", response_model=HealthSummaryResponse, summary="Service health summary")
async def health_summary(
    settings: Annotated[Settings, Depends(get_settings)],
) -> HealthSummaryResponse:
    return HealthSummaryResponse(
        service=settings.app_name,
        organization=settings.organization_name,
        version=settings.app_version,
        environment=settings.app_env,
        api_version="v1",
        status="healthy",
        uptime_seconds=round(time.monotonic() - _STARTED_AT, 2),
        timestamp=datetime.now(UTC).isoformat(),
    )


@router.get("/live", response_model=LivenessResponse, summary="Container liveness probe")
async def health_live() -> LivenessResponse:
    return LivenessResponse(
        status="alive",
        timestamp=datetime.now(UTC).isoformat(),
    )


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Dependency readiness probe (PostgreSQL + Redis + Adapters)",
)
async def health_ready(
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    db_manager: Annotated[DatabaseManager, Depends(get_db_manager)],
    redis_manager: Annotated[RedisManager, Depends(get_redis_manager)],
) -> ReadinessResponse:
    (db_ok, db_latency_ms, db_detail), (redis_ok, redis_latency_ms, redis_detail) = (
        await asyncio.gather(
            db_manager.check_health(),
            redis_manager.check_health(),
        )
    )

    overall_status = "healthy" if (db_ok and redis_ok) else "degraded" if (db_ok or redis_ok) else "unhealthy"
    if not (db_ok and redis_ok):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE

    return ReadinessResponse(
        status=overall_status,
        service=settings.app_name,
        version=settings.app_version,
        environment=settings.app_env,
        timestamp=datetime.now(UTC).isoformat(),
        dependencies=ReadinessDependencies(
            database=DependencyCheck(
                status="ok" if db_ok else "unavailable",
                latency_ms=db_latency_ms,
                detail=db_detail,
            ),
            redis=DependencyCheck(
                status="ok" if redis_ok else "unavailable",
                latency_ms=redis_latency_ms,
                detail=redis_detail,
            ),
        ),
        adapters=_build_adapter_statuses(settings),
    )
