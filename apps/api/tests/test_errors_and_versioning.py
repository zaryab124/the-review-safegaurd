import httpx
import pytest
from pydantic import ValidationError

from app.core.config import Settings


@pytest.mark.asyncio
async def test_not_found_returns_standard_error_envelope(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/api/v1/does-not-exist", headers={"X-Request-ID": "err-404"})
    assert resp.status_code == 404
    body = resp.json()
    assert body["error"]["code"] == "NOT_FOUND"
    assert body["error"]["status_code"] == 404
    assert body["error"]["request_id"] == "err-404"
    assert "timestamp" in body["error"]


@pytest.mark.asyncio
async def test_platform_modules_endpoint(api_client: httpx.AsyncClient) -> None:
    resp = await api_client.get("/api/v1/platform/modules")
    assert resp.status_code == 200
    body = resp.json()
    assert body["product"] == "AI ReviewGuard"
    assert body["api_version"] == "v1"
    module_ids = {m["id"] for m in body["modules"]}
    assert module_ids == {"review-ingestion", "ai-intelligence", "reporting", "notifications"}


def test_production_forbids_dev_auth_adapter() -> None:
    with pytest.raises(ValidationError, match="AUTH_MODE=dev_adapter is strictly forbidden"):
        Settings(app_env="production", auth_mode="dev_adapter")


def test_cloud_postgres_url_normalization_for_render_and_neon() -> None:
    s = Settings(
        database_url="postgres://user:pass@ep-cool-db.neon.tech/reviewguard?sslmode=require&channel_binding=require",
        database_migration_url="postgresql+asyncpg://reviewguard_migrator:CHANGE_ME_MIGRATOR_PASSWORD@localhost:5432/reviewguard",
    )
    assert (
        s.database_url
        == "postgresql+asyncpg://user:pass@ep-cool-db.neon.tech/reviewguard?ssl=require"
    )
    assert s.database_migration_url == s.database_url
