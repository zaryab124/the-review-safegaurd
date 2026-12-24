import asyncio
import time

from redis.asyncio import Redis

from app.core.config import Settings, get_settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class RedisManager:
    """Async Redis client wrapper for caching, rate limiting, and ARQ job queueing."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self.client: Redis = Redis.from_url(
            settings.redis_url,
            encoding="utf-8",
            decode_responses=True,
            socket_connect_timeout=settings.redis_health_timeout_seconds,
            socket_timeout=settings.redis_health_timeout_seconds,
        )

    async def close(self) -> None:
        await self.client.aclose()

    async def check_health(self) -> tuple[bool, float, str]:
        start = time.perf_counter()
        try:
            async with asyncio.timeout(self._settings.redis_health_timeout_seconds):
                pong = await self.client.ping()
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            if pong:
                return True, latency_ms, "Redis PING acknowledged"
            return False, latency_ms, "Redis PING returned falsy response"
        except Exception as exc:  # noqa: BLE001 - health probe reports any connectivity failure
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.warning(
                "redis_health_check_failed",
                error_type=exc.__class__.__name__,
                error=str(exc) or repr(exc),
            )
            return False, latency_ms, f"Redis unavailable: {exc.__class__.__name__}"


_redis_manager: RedisManager | None = None


def init_redis_manager(settings: Settings) -> RedisManager:
    global _redis_manager
    _redis_manager = RedisManager(settings)
    return _redis_manager


def get_redis_manager() -> RedisManager:
    global _redis_manager
    if _redis_manager is None:
        _redis_manager = RedisManager(get_settings())
    return _redis_manager


async def close_redis_manager() -> None:
    global _redis_manager
    if _redis_manager is not None:
        await _redis_manager.close()
        _redis_manager = None
