from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx
import pytest
import pytest_asyncio

from app.core.config import Settings, get_settings
from app.db.session import get_db_manager
from app.main import create_app
from app.queue.redis_client import get_redis_manager


@dataclass
class StubHealthTarget:
    ok: bool = True
    latency_ms: float = 1.25
    detail: str = "Stub dependency healthy"

    async def check_health(self) -> tuple[bool, float, str]:
        return self.ok, self.latency_ms, self.detail


@pytest.fixture
def test_settings() -> Settings:
    return Settings(
        app_env="test",
        log_format="json",
        auth_mode="dev_adapter",
        auth_jwt_secret="test-signing-secret-at-least-32-chars-long",
        ai_provider_mode="dev_adapter",
        ingestion_adapter_mode="dev_adapter",
        notification_adapter_mode="dev_adapter",
    )


@pytest.fixture
def stub_db() -> StubHealthTarget:
    return StubHealthTarget(ok=True, latency_ms=1.1, detail="PostgreSQL reachable (test stub)")


@pytest.fixture
def stub_redis() -> StubHealthTarget:
    return StubHealthTarget(ok=True, latency_ms=0.6, detail="Redis PING acknowledged (test stub)")


@pytest_asyncio.fixture
async def api_client(
    test_settings: Settings,
    stub_db: StubHealthTarget,
    stub_redis: StubHealthTarget,
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings=test_settings)
    app.dependency_overrides[get_settings] = lambda: test_settings
    app.dependency_overrides[get_db_manager] = lambda: stub_db
    app.dependency_overrides[get_redis_manager] = lambda: stub_redis

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client
