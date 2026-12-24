import httpx
import pytest

from tests.conftest import StubHealthTarget


@pytest.mark.asyncio
async def test_root_metadata(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/")
    assert resp.status_code == 200
    body = resp.json()
    assert body["organization"] == "IMPACT Enterprise"
    assert body["api_v1"] == "/api/v1"
    assert resp.headers["X-API-Version"] == "v1"
    assert "X-Request-ID" in resp.headers


@pytest.mark.asyncio
async def test_health_summary_and_liveness(api_client: httpx.AsyncClient) -> None:
    summary = await api_client.get("/api/v1/health", headers={"X-Request-ID": "smoke-req-001"})
    assert summary.status_code == 200
    assert summary.headers["X-Request-ID"] == "smoke-req-001"
    payload = summary.json()
    assert payload["status"] == "healthy"
    assert payload["api_version"] == "v1"
    assert payload["organization"] == "IMPACT Enterprise"

    live = await api_client.get("/api/v1/health/live")
    assert live.status_code == 200
    assert live.json()["status"] == "alive"


@pytest.mark.asyncio
async def test_health_ready_healthy(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/api/v1/health/ready")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "healthy"
    assert data["dependencies"]["database"]["status"] == "ok"
    assert data["dependencies"]["redis"]["status"] == "ok"
    assert data["adapters"]["ai_intelligence"]["mode"] == "dev_adapter"
    assert data["adapters"]["review_ingestion"]["mode"] == "dev_adapter"


@pytest.mark.asyncio
async def test_health_ready_degraded_returns_503(
    api_client: httpx.AsyncClient, stub_redis: StubHealthTarget
) -> None:
    stub_redis.ok = False
    stub_redis.detail = "Redis unavailable: ConnectionError"

    resp = await api_client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    data = resp.json()
    assert data["status"] == "degraded"
    assert data["dependencies"]["database"]["status"] == "ok"
    assert data["dependencies"]["redis"]["status"] == "unavailable"


@pytest.mark.asyncio
async def test_health_ready_unhealthy_returns_503(
    api_client: httpx.AsyncClient,
    stub_db: StubHealthTarget,
    stub_redis: StubHealthTarget,
) -> None:
    stub_db.ok = False
    stub_redis.ok = False

    resp = await api_client.get("/api/v1/health/ready")
    assert resp.status_code == 503
    assert resp.json()["status"] == "unhealthy"
