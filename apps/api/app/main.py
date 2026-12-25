import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.middleware import (
    CsrfOriginMiddleware,
    RateLimitMiddleware,
    RequestContextMiddleware,
)
from app.db.base import Base
from app.db.session import close_db_manager, init_db_manager
from app.queue.redis_client import close_redis_manager, init_redis_manager
from app.services import billing_service

logger = get_logger(__name__)


def _init_optional_error_monitoring(app_settings: Settings) -> None:
    """Initialize Sentry error monitoring if SENTRY_DSN is configured."""
    if not app_settings.sentry_dsn:
        return
    try:
        import sentry_sdk  # type: ignore[import-not-found]

        sentry_sdk.init(
            dsn=app_settings.sentry_dsn,
            environment=app_settings.app_env,
            release=app_settings.app_version,
            traces_sample_rate=app_settings.sentry_traces_sample_rate,
            send_default_pii=False,
        )
        logger.info("sentry_monitoring_initialized", environment=app_settings.app_env)
    except ImportError:
        logger.warning(
            "sentry_sdk_not_installed",
            message="SENTRY_DSN is set but sentry-sdk is not installed in this environment.",
        )


def create_app(settings: Settings | None = None) -> FastAPI:
    app_settings = settings or get_settings()
    configure_logging(app_settings)
    _init_optional_error_monitoring(app_settings)

    if (
        os.environ.get("VERCEL")
        and app_settings.evidence_storage_backend == "local"
        and app_settings.evidence_storage_dir == "./storage/evidence"
    ):
        app_settings.evidence_storage_dir = "/tmp/reviewguard_evidence"

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        db_mgr = init_db_manager(app_settings)
        auto_init_db = (
            app_settings.database_url.startswith("sqlite")
            or bool(os.environ.get("VERCEL"))
            or os.environ.get("AUTO_INIT_DB_TABLES", "").lower() == "true"
        )
        if auto_init_db:
            try:
                async with db_mgr.engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
            except Exception as exc:  # noqa: BLE001 - DB may be offline during degraded startup
                logger.warning(
                    "startup_schema_init_skipped",
                    reason=exc.__class__.__name__,
                )
        try:
            async with db_mgr.session_factory() as session:
                await billing_service.ensure_default_plans_seeded(session)
                await session.commit()
        except Exception as exc:  # noqa: BLE001 - DB may be offline during degraded startup
            logger.warning(
                "startup_plan_seed_skipped",
                reason=exc.__class__.__name__,
            )
        init_redis_manager(app_settings)
        logger.info(
            "api_startup_complete",
            app_name=app_settings.app_name,
            version=app_settings.app_version,
            environment=app_settings.app_env,
            auth_mode=app_settings.auth_mode,
            ai_provider_mode=app_settings.ai_provider_mode,
            evidence_storage_backend=app_settings.evidence_storage_backend,
            billing_provider_mode=app_settings.billing_provider_mode,
        )
        try:
            yield
        finally:
            await close_redis_manager()
            await close_db_manager()
            logger.info("api_shutdown_complete")

    expose_docs = (not app_settings.is_production) or app_settings.enable_production_docs
    app = FastAPI(
        title=app_settings.app_name,
        description=(
            "AI ReviewGuard by IMPACT Enterprise — Multi-tenant AI reputation "
            "intelligence API."
        ),
        version=app_settings.app_version,
        openapi_url=f"{app_settings.api_v1_prefix}/openapi.json" if expose_docs else None,
        docs_url=f"{app_settings.api_v1_prefix}/docs" if expose_docs else None,
        redoc_url=f"{app_settings.api_v1_prefix}/redoc" if expose_docs else None,
        lifespan=lifespan,
    )

    allowed_headers = [
        "Authorization",
        "X-Admin-Authorization",
        "Content-Type",
        "X-Request-ID",
        "Idempotency-Key",
        "X-Billing-Signature",
        "Stripe-Signature",
    ]
    if not app_settings.is_production:
        allowed_headers.extend(
            ["X-Dev-Tenant-ID", "X-Dev-User-ID", "X-Dev-User-Email", "X-Dev-Role"]
        )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=allowed_headers,
    )
    app.add_middleware(CsrfOriginMiddleware, allowed_origins=app_settings.cors_origin_list)
    app.add_middleware(RateLimitMiddleware, settings=app_settings)
    app.add_middleware(
        RequestContextMiddleware, is_production=app_settings.is_production
    )

    register_exception_handlers(app)

    app.include_router(api_v1_router, prefix=app_settings.api_v1_prefix)

    @app.get("/", tags=["Root"], include_in_schema=False)
    async def root() -> dict[str, str]:
        return {
            "service": app_settings.app_name,
            "organization": app_settings.organization_name,
            "version": app_settings.app_version,
            "api_v1": app_settings.api_v1_prefix,
            "health": f"{app_settings.api_v1_prefix}/health",
            "readiness": f"{app_settings.api_v1_prefix}/health/ready",
        }

    return app


app = create_app()
