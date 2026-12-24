import asyncio
import time
from collections.abc import AsyncIterator
from uuid import UUID

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class DatabaseManager:
    """Manages SQLAlchemy async engine pooling and transaction-scoped RLS context."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        is_sqlite = settings.database_url.startswith("sqlite")
        engine_kwargs: dict[str, object] = {
            "echo": settings.db_echo_sql,
        }
        if not is_sqlite:
            engine_kwargs.update(
                {
                    "pool_size": settings.db_pool_size,
                    "max_overflow": settings.db_max_overflow,
                    "pool_timeout": settings.db_pool_timeout_seconds,
                    "pool_recycle": settings.db_pool_recycle_seconds,
                    "pool_pre_ping": True,
                }
            )
        self.engine: AsyncEngine = create_async_engine(settings.database_url, **engine_kwargs)
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    async def dispose(self) -> None:
        await self.engine.dispose()

    async def check_health(self) -> tuple[bool, float, str]:
        start = time.perf_counter()
        try:
            async with asyncio.timeout(self._settings.db_health_timeout_seconds):
                async with self.engine.connect() as conn:
                    await conn.execute(text("SELECT 1"))
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return True, latency_ms, "PostgreSQL reachable"
        except Exception as exc:  # noqa: BLE001 - health probe reports any connectivity failure
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.warning(
                "database_health_check_failed",
                error_type=exc.__class__.__name__,
                error=str(exc) or repr(exc),
            )
            return False, latency_ms, f"PostgreSQL unavailable: {exc.__class__.__name__}"


_db_manager: DatabaseManager | None = None


def init_db_manager(settings: Settings) -> DatabaseManager:
    global _db_manager
    _db_manager = DatabaseManager(settings)
    return _db_manager


def get_db_manager() -> DatabaseManager:
    global _db_manager
    if _db_manager is None:
        _db_manager = DatabaseManager(get_settings())
    return _db_manager


async def close_db_manager() -> None:
    global _db_manager
    if _db_manager is not None:
        await _db_manager.dispose()
        _db_manager = None


def _is_postgres_session(session: AsyncSession) -> bool:
    bind = session.get_bind()
    return bind is not None and bind.dialect.name == "postgresql"


async def set_rls_tenant_context(
    session: AsyncSession,
    tenant_id: UUID | None,
    *,
    user_id: UUID | None = None,
    is_super_admin: bool = False,
) -> None:
    """Bind tenant_id, user_id, and super_admin flag to the current Postgres transaction.

    Using is_local=true guarantees pooled connections never carry tenant or user
    state across transaction boundaries.
    """
    if not _is_postgres_session(session):
        return
    await session.execute(
        text(
            "SELECT set_config('app.current_tenant_id', :tenant_id, true), "
            "set_config('app.current_user_id', :user_id, true), "
            "set_config('app.is_super_admin', :is_super_admin, true)"
        ),
        {
            "tenant_id": str(tenant_id) if tenant_id else "",
            "user_id": str(user_id) if user_id else "",
            "is_super_admin": "true" if is_super_admin else "false",
        },
    )


async def get_db_session() -> AsyncIterator[AsyncSession]:
    db = get_db_manager()
    async with db.session_factory() as session:
        yield session
