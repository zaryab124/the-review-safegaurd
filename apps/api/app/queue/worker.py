"""ARQ async background worker for AI ReviewGuard with mandatory tenant context.

Security guarantee:
- Every background job MUST receive an explicit, valid UUID `tenant_id`.
- `tenant_job_scope()` binds `tenant_id` into structured log contextvars.
- `open_tenant_worker_session()` opens a transaction and executes PostgreSQL
  `SET LOCAL app.current_tenant_id = :tenant_id` so RLS policies remain enforced
  inside asynchronous worker processes.
"""
from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass
from typing import Any, ClassVar
from urllib.parse import urlparse
from uuid import UUID

import structlog
from arq import cron
from arq.connections import RedisSettings
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.logging import configure_logging, get_logger
from app.db.base import utcnow
from app.db.models import AnalyticsReportSchedule, Integration, Location
from app.db.session import get_db_manager, set_rls_tenant_context

logger = get_logger(__name__)

DLQ_REDIS_KEY = "reviewguard:dlq:jobs"
_IN_MEMORY_DLQ: list[dict[str, Any]] = []


@dataclass(frozen=True)
class DeadLetterJobRecord:
    job_name: str
    tenant_id: str
    attempts: int
    error_type: str
    error_message: str
    payload_summary: dict[str, Any]
    failed_at: str


async def record_dead_letter_job(
    *,
    job_name: str,
    tenant_id: str,
    attempts: int,
    exc: Exception,
    payload_summary: dict[str, Any] | None = None,
    redis_client: Any | None = None,
) -> DeadLetterJobRecord:
    """Persist permanently failed background job metadata to Redis DLQ (never raw secrets)."""
    record = DeadLetterJobRecord(
        job_name=job_name,
        tenant_id=str(tenant_id),
        attempts=attempts,
        error_type=type(exc).__name__,
        error_message=str(exc)[:500],
        payload_summary=payload_summary or {},
        failed_at=utcnow().isoformat(),
    )
    serialized = asdict(record)
    _IN_MEMORY_DLQ.append(serialized)
    if redis_client is not None:
        try:
            await redis_client.lpush(DLQ_REDIS_KEY, json.dumps(serialized))
        except Exception as redis_exc:  # noqa: BLE001
            logger.warning("dlq_redis_push_failed", error=str(redis_exc))
    logger.error(
        "background_job_dead_lettered",
        job_name=job_name,
        tenant_id=str(tenant_id),
        attempts=attempts,
        error_type=record.error_type,
        error_message=record.error_message,
    )
    return record


async def run_with_retry_and_dlq(
    *,
    job_name: str,
    tenant_id: str,
    operation: Callable[[], Awaitable[Any]],
    max_attempts: int = 3,
    base_backoff_seconds: float = 0.05,
    payload_summary: dict[str, Any] | None = None,
    redis_client: Any | None = None,
) -> Any:
    """Execute an async worker operation with exponential backoff retries & DLQ archival."""
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await operation()
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt < max_attempts:
                await asyncio.sleep(base_backoff_seconds * (2 ** (attempt - 1)))
    assert last_exc is not None
    await record_dead_letter_job(
        job_name=job_name,
        tenant_id=tenant_id,
        attempts=max_attempts,
        exc=last_exc,
        payload_summary=payload_summary,
        redis_client=redis_client,
    )
    raise last_exc


def get_in_memory_dlq() -> list[dict[str, Any]]:
    return list(_IN_MEMORY_DLQ)


def parse_redis_settings(redis_url: str) -> RedisSettings:
    parsed = urlparse(redis_url)
    db_path = parsed.path.lstrip("/")
    database = int(db_path) if db_path.isdigit() else 0
    return RedisSettings(
        host=parsed.hostname or "localhost",
        port=parsed.port or 6379,
        database=database,
        password=parsed.password,
        ssl=parsed.scheme == "rediss",
    )


def require_valid_job_tenant_id(tenant_id: str) -> UUID:
    if not tenant_id:
        raise ValueError("Background jobs require an explicit tenant_id.")
    try:
        return UUID(str(tenant_id))
    except ValueError as exc:
        raise ValueError(f"Invalid tenant_id '{tenant_id}' supplied to background job.") from exc


@asynccontextmanager
async def open_tenant_worker_session(
    tenant_id: str,
    *,
    job_name: str,
    actor_user_id: str | None = None,
) -> AsyncIterator[tuple[UUID, AsyncSession]]:
    """Open a DB transaction inside a worker with PostgreSQL RLS tenant context bound."""
    tenant_uuid = require_valid_job_tenant_id(tenant_id)
    actor_uuid = UUID(actor_user_id) if actor_user_id else None

    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        worker_job=job_name,
        tenant_id=str(tenant_uuid),
        actor_user_id=str(actor_uuid) if actor_uuid else None,
    )

    db = get_db_manager()
    async with db.session_factory() as session, session.begin():
        await set_rls_tenant_context(session, tenant_uuid, user_id=actor_uuid)
        yield tenant_uuid, session


async def worker_startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    configure_logging(settings)
    ctx["settings"] = settings
    logger.info(
        "arq_worker_started",
        environment=settings.app_env,
        ai_provider_mode=settings.ai_provider_mode,
        ingestion_adapter_mode=settings.ingestion_adapter_mode,
    )


async def worker_shutdown(ctx: dict[str, Any]) -> None:
    logger.info("arq_worker_stopped")


async def ingest_location_reviews_job(
    ctx: dict[str, Any],
    *,
    tenant_id: str,
    location_id: str,
    platform: str = "google_business_profile",
    limit: int = 10,
) -> dict[str, Any]:
    """Queue job invoking the modular review-ingestion service within tenant context."""
    from review_ingestion import DevelopmentReviewIngestionAdapter, ReviewPlatform

    tenant_uuid = require_valid_job_tenant_id(tenant_id)
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        worker_job="ingest_location_reviews_job",
        tenant_id=str(tenant_uuid),
    )

    adapter = DevelopmentReviewIngestionAdapter()
    batch = await adapter.fetch_location_reviews(
        tenant_id=tenant_uuid,
        location_id=UUID(location_id),
        platform=ReviewPlatform(platform),
        limit=limit,
    )
    logger.info(
        "review_ingestion_job_completed",
        tenant_id=str(tenant_uuid),
        location_id=location_id,
        fetched_count=batch.fetched_count,
        adapter_mode=batch.adapter_mode,
    )
    return batch.model_dump(mode="json")


async def analyze_review_risk_job(
    ctx: dict[str, Any],
    *,
    tenant_id: str,
    review_id: str,
    platform: str,
    rating: int,
    review_text: str,
    business_industry: str = "general",
    prompt_version: str = "rg-intel-v1.1.0",
) -> dict[str, Any]:
    """Queue job invoking the Phase 4 6-stage AI Intelligence Engine within tenant context."""
    from ai_intelligence import AiReviewIntelligenceEngine, ReviewAnalysisInput

    tenant_uuid = require_valid_job_tenant_id(tenant_id)
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        worker_job="analyze_review_risk_job",
        tenant_id=str(tenant_uuid),
    )

    settings = ctx.get("settings") or get_settings()
    engine = AiReviewIntelligenceEngine(
        mode=settings.ai_provider_mode,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
    )
    result = await engine.analyze(
        ReviewAnalysisInput(
            tenant_id=tenant_uuid,
            review_id=review_id,
            platform=platform,
            business_industry=business_industry,
            rating=rating,
            review_text=review_text,
            prompt_version=prompt_version,
            auto_report_gate_passed=False,
        )
    )
    logger.info(
        "review_analysis_job_completed",
        tenant_id=str(tenant_uuid),
        review_id=review_id,
        primary_classification=result.primary_classification.value,
        recommended_action=result.recommended_action.value,
        adapter_mode=result.adapter_mode,
    )
    return result.model_dump(mode="json")


async def analyze_stored_review_job(
    ctx: dict[str, Any],
    *,
    tenant_id: str,
    review_id: str,
    business_industry: str | None = None,
    prompt_version: str = "rg-intel-v1.1.0",
    force_reanalysis: bool = False,
) -> dict[str, Any]:
    """Asynchronous DB-backed Phase 4 review analysis job preserving RLS tenant isolation."""
    from app.services.intelligence_service import analyze_stored_review

    settings = ctx.get("settings") or get_settings()
    async with open_tenant_worker_session(
        tenant_id, job_name="analyze_stored_review_job"
    ) as (tenant_uuid, session):
        result, analysis_id = await analyze_stored_review(
            session,
            tenant_id=tenant_uuid,
            review_id=UUID(review_id),
            settings=settings,
            business_industry=business_industry,
            prompt_version=prompt_version,
            force_reanalysis=force_reanalysis,
        )
        return {
            "analysis_id": str(analysis_id),
            "primary_classification": result.primary_classification.value,
            "recommended_action": result.recommended_action.value,
            "cache_hit": result.cache_hit,
            "total_tokens": result.token_usage.total_tokens,
        }


async def dispatch_notification_job(
    ctx: dict[str, Any],
    *,
    tenant_id: str,
    channel: str,
    recipient: str,
    subject: str,
    body: str,
) -> dict[str, Any]:
    """Queue job invoking notifications service strictly scoped to tenant_id."""
    from notifications import (
        DevelopmentNotificationAdapter,
        NotificationChannel,
        NotificationMessage,
    )

    tenant_uuid = require_valid_job_tenant_id(tenant_id)
    structlog.contextvars.clear_contextvars()
    structlog.contextvars.bind_contextvars(
        worker_job="dispatch_notification_job",
        tenant_id=str(tenant_uuid),
    )

    adapter = DevelopmentNotificationAdapter()
    receipt = await adapter.dispatch(
        NotificationMessage(
            tenant_id=tenant_uuid,
            channel=NotificationChannel(channel),
            recipient=recipient,
            subject=subject,
            body=body,
        )
    )
    logger.info(
        "notification_job_completed",
        tenant_id=str(tenant_uuid),
        channel=channel,
        adapter_mode=receipt.adapter_mode,
        delivered_externally=receipt.delivered_externally,
    )
    return receipt.model_dump(mode="json")


async def sync_gbp_location_job(
    ctx: dict[str, Any],
    *,
    tenant_id: str,
    location_id: str,
    integration_id: str | None = None,
    sync_mode: str = "incremental",
) -> dict[str, Any]:
    """Scheduled/background GBP location synchronization preserving RLS tenant context."""
    from app.services.gbp_sync_service import (
        get_tenant_gbp_integration,
        sync_location_reviews,
    )

    settings = ctx.get("settings") or get_settings()
    async with open_tenant_worker_session(
        tenant_id, job_name="sync_gbp_location_job"
    ) as (tenant_uuid, session):
        location = (
            await session.execute(
                select(Location).where(
                    Location.id == UUID(location_id),
                    Location.tenant_id == tenant_uuid,
                )
            )
        ).scalar_one_or_none()
        if location is None:
            return {"status": "skipped", "reason": "location_not_found"}

        integration = await get_tenant_gbp_integration(
            session,
            tenant_id=tenant_uuid,
            integration_id=UUID(integration_id) if integration_id else location.integration_id,
        )
        run = await sync_location_reviews(
            session,
            tenant_id=tenant_uuid,
            location=location,
            integration=integration,
            settings=settings,
            sync_mode=sync_mode,
        )
        return {
            "sync_run_id": str(run.id),
            "status": run.status,
            "reviews_created": run.reviews_created,
            "reviews_updated": run.reviews_updated,
            "replies_synced": run.replies_synced,
            "pages_fetched": run.pages_fetched,
        }


async def scheduled_gbp_polling_cron(ctx: dict[str, Any]) -> dict[str, Any]:
    """Periodic polling across active GBP integrations (Google Reviews API has no webhooks)."""
    settings = ctx.get("settings") or get_settings()
    db = get_db_manager()
    synced_locations = 0
    failed_locations = 0

    async with db.session_factory() as session:
        await set_rls_tenant_context(session, None, is_super_admin=True)
        active_integrations = (
            await session.execute(
                select(Integration).where(
                    Integration.oauth_purpose == "google_business_profile",
                    Integration.status.in_(("connected", "dev_adapter")),
                )
            )
        ).scalars().all()
        targets: list[tuple[str, str, str]] = []
        for integ in active_integrations:
            locs = (
                await session.execute(
                    select(Location).where(
                        Location.tenant_id == integ.tenant_id,
                        Location.integration_id == integ.id,
                        Location.is_active.is_(True),
                        Location.google_location_id.is_not(None),
                    )
                )
            ).scalars().all()
            for loc in locs:
                targets.append((str(integ.tenant_id), str(loc.id), str(integ.id)))

    for tid, loc_id, integ_id in targets:
        try:
            await sync_gbp_location_job(
                {"settings": settings},
                tenant_id=tid,
                location_id=loc_id,
                integration_id=integ_id,
                sync_mode="scheduled",
            )
            synced_locations += 1
        except Exception as exc:  # noqa: BLE001 - isolate failure per location
            failed_locations += 1
            logger.warning(
                "scheduled_gbp_location_sync_failed",
                tenant_id=tid,
                location_id=loc_id,
                error=str(exc),
            )

    return {"synced_locations": synced_locations, "failed_locations": failed_locations}


async def dispatch_scheduled_analytics_cron(ctx: dict[str, Any]) -> dict[str, Any]:
    """Periodic worker dispatching due scheduled analytics summaries within tenant RLS scopes."""
    from app.services.analytics_service import dispatch_scheduled_summary_now

    now = utcnow()
    db = get_db_manager()
    due_targets: list[tuple[str, str]] = []
    async with db.session_factory() as session:
        await set_rls_tenant_context(session, None, is_super_admin=True)
        rows = (
            await session.execute(
                select(AnalyticsReportSchedule).where(
                    AnalyticsReportSchedule.is_active.is_(True),
                    AnalyticsReportSchedule.next_run_at <= now,
                )
            )
        ).scalars().all()
        for r in rows:
            due_targets.append((str(r.tenant_id), str(r.id)))

    dispatched = 0
    for tid, sched_id in due_targets:
        async with open_tenant_worker_session(
            tid, job_name="dispatch_scheduled_analytics_cron"
        ) as (tenant_uuid, session):
            await dispatch_scheduled_summary_now(
                session,
                tenant_id=tenant_uuid,
                schedule_id=UUID(sched_id),
                actor_user_id=None,
            )
            dispatched += 1
    return {"dispatched_schedules": dispatched}


class WorkerSettings:
    functions: ClassVar[list[Callable[..., Any]]] = [
        ingest_location_reviews_job,
        analyze_review_risk_job,
        analyze_stored_review_job,
        dispatch_notification_job,
        sync_gbp_location_job,
    ]
    cron_jobs: ClassVar[list[Any]] = [
        cron(scheduled_gbp_polling_cron, minute={0, 15, 30, 45}),
        cron(dispatch_scheduled_analytics_cron, minute={0}),
    ]
    on_startup = worker_startup
    on_shutdown = worker_shutdown
    redis_settings = parse_redis_settings(get_settings().redis_url)
    max_jobs = 20
    job_timeout = 120
    retry_jobs = True
    max_tries = 5
    keep_result = 3600
