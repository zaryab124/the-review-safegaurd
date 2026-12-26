"""Tests for the non-technical 1-click Quick Review Checker & Google Appeal Builder."""
from __future__ import annotations

from collections.abc import AsyncIterator

import httpx
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def quick_env() -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="quick-check-test-jwt-secret-minimum-32-chars!!",
        admin_jwt_secret="quick-check-test-admin-secret-distinct-32-chars!",
        credentials_encryption_key="quick-check-test-enc-key-minimum-32-chars!!",
        ai_provider_mode="dev_adapter",
    )
    db_manager = DatabaseManager(settings)
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app(settings=settings)

    async def _override_db_session() -> AsyncIterator[AsyncSession]:
        async with db_manager.session_factory() as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db_manager] = lambda: db_manager
    app.dependency_overrides[get_db_session] = _override_db_session
    app.dependency_overrides[get_redis_manager] = lambda: StubHealthTarget()

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        yield client

    await db_manager.dispose()


@pytest.mark.asyncio
async def test_one_click_paste_google_link_analyze_appeal_and_track(
    quick_env: httpx.AsyncClient,
) -> None:
    reg = await quick_env.post(
        "/api/v1/auth/register",
        json={
            "email": "shopowner@simplebakery.com",
            "password": "SimpleOwnerPassword!2026",
            "full_name": "Sara Khan",
            "organization_name": "Simple Bakery",
            "tenant_type": "individual_business",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['session']['access_token']}"}

    # 1. Paste Google Maps link + 1-star spam review — NO prior location setup required!
    qc = await quick_env.post(
        "/api/v1/quick-check",
        headers=headers,
        json={
            "google_review_url": "https://www.google.com/maps/place/Sunrise+Bakery/@31.5,74.3,17z",
            "rating": 1,
            "reviewer_name": "SpamBot99",
            "review_text": "Avoid this place! Go to https://rival-deals.example and use code SAVE50!",
            "was_real_customer": "no",
        },
    )
    assert qc.status_code == 201, qc.text
    body = qc.json()
    assert body["business_name"] == "Sunrise Bakery"
    assert body["verdict_level"] == "strong_removal_case"
    assert "Sunrise Bakery" in body["appeal_letter"]
    assert "https://www.google.com/maps/place/Sunrise+Bakery" in body["appeal_letter"]
    assert body["official_google_appeal_url"].startswith("https://support.google.com/business/")
    assert len(body["customer_reply"]) > 20
    report_id = body["report_id"]

    # 2. Genuine 1-star complaint -> honestly recommends polite reply instead of fake removal
    genuine = await quick_env.post(
        "/api/v1/quick-check",
        headers=headers,
        json={
            "rating": 1,
            "reviewer_name": "Ali R.",
            "review_text": "My coffee was cold and I waited 25 minutes at the counter.",
            "was_real_customer": "yes",
        },
    )
    assert genuine.status_code == 201, genuine.text
    assert genuine.json()["verdict_level"] == "reply_recommended"
    assert len(genuine.json()["customer_reply"]) > 20

    # 3. Reject unsafe javascript: URLs
    bad_url = await quick_env.post(
        "/api/v1/quick-check",
        headers=headers,
        json={
            "google_review_url": "javascript:alert(1)",
            "rating": 1,
            "review_text": "Test review text.",
        },
    )
    assert bad_url.status_code == 422

    # 4. List saved cases & update status with 1 click (submitted -> removed)
    cases = await quick_env.get("/api/v1/quick-check/cases", headers=headers)
    assert cases.status_code == 200
    assert len(cases.json()["items"]) == 2

    sub = await quick_env.post(
        f"/api/v1/quick-check/cases/{report_id}/status",
        headers=headers,
        json={"simple_status": "submitted"},
    )
    assert sub.status_code == 200, sub.text
    assert sub.json()["status"] == "SUBMITTED_EXTERNALLY"

    rem = await quick_env.post(
        f"/api/v1/quick-check/cases/{report_id}/status",
        headers=headers,
        json={"simple_status": "removed"},
    )
    assert rem.status_code == 200, rem.text
    assert rem.json()["status"] == "REMOVED"
