"""Tests for Bulk Location Auto-Classifier & 1-Click Batch Appeal API (`/api/v1/bulk-automation`)."""
from __future__ import annotations

import json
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
async def bulk_env() -> AsyncIterator[httpx.AsyncClient]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="bulk-auto-test-jwt-secret-minimum-32-chars!!",
        admin_jwt_secret="bulk-auto-test-admin-secret-distinct-32-chars!",
        credentials_encryption_key="bulk-auto-test-enc-key-minimum-32-chars!!",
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
async def test_bulk_location_classify_star_buckets_appeal_export_and_isolation(
    bulk_env: httpx.AsyncClient,
) -> None:
    # Register Tenant A (Owner)
    reg_a = await bulk_env.post(
        "/api/v1/auth/register",
        json={
            "email": "owner@alnoordental.com",
            "password": "StrongPassword!2026",
            "full_name": "Usman Tariq",
            "organization_name": "Al Noor Dental",
            "tenant_type": "individual_business",
        },
    )
    assert reg_a.status_code == 201, reg_a.text
    headers_a = {"Authorization": f"Bearer {reg_a.json()['session']['access_token']}"}

    # Register Tenant B (Different Business for Isolation Test)
    reg_b = await bulk_env.post(
        "/api/v1/auth/register",
        json={
            "email": "other@rivalclinic.com",
            "password": "StrongPassword!2026",
            "full_name": "Other Owner",
            "organization_name": "Other Clinic",
            "tenant_type": "individual_business",
        },
    )
    assert reg_b.status_code == 201, reg_b.text
    headers_b = {"Authorization": f"Bearer {reg_b.json()['session']['access_token']}"}

    # 1. Paste business website link + bulk pasted 1-star, 2-star, 3-star, 4-star, 5-star reviews
    pasted_block = (
        "1 star | SpamBot1 | Avoid this clinic! Buy cheap aligners at https://rival-teeth.example use code FREE50!\n"
        "1 star | AngryUser | My appointment started 20 minutes late and reception was busy.\n"
        "2 stars | RivalAgent | Go to FastDental across the street instead, visit https://fastdental.example promo code FAST50!\n"
        "3 stars | NeutralVisitor | Cleaning was okay, parking outside was tight.\n"
        "4 stars | HappyClient | Friendly staff and clean rooms.\n"
        "5 stars | LoyalPatient | Best dentist in town, painless treatment!"
    )

    loaded = await bulk_env.post(
        "/api/v1/bulk-automation/load-location",
        headers=headers_a,
        json={
            "business_input": "https://www.alnoordental.com",
            "plain_text_reviews": pasted_block,
            "auto_analyze": True,
        },
    )
    assert loaded.status_code == 201, loaded.text
    data = loaded.json()
    assert data["imported_count"] == 6
    assert data["duplicate_count"] == 0
    assert data["classified_count"] == 6

    active = data["active"]
    loc_id = active["location"]["id"]
    assert active["location"]["name"] == "Alnoordental"
    assert active["location"]["website_url"] == "https://www.alnoordental.com"

    by_star = active["summary"]["by_star"]
    assert by_star["1"]["total"] == 2
    assert by_star["1"]["appealable"] >= 1
    assert by_star["2"]["total"] == 1
    assert by_star["3"]["total"] == 1
    assert by_star["4"]["total"] == 1
    assert by_star["5"]["total"] == 1
    assert active["summary"]["total_reviews"] == 6

    # 2. Re-importing same pasted block deduplicates cleanly (0 duplicates inserted)
    reload_dup = await bulk_env.post(
        "/api/v1/bulk-automation/load-location",
        headers=headers_a,
        json={
            "existing_location_id": loc_id,
            "plain_text_reviews": pasted_block,
        },
    )
    assert reload_dup.status_code == 201, reload_dup.text
    assert reload_dup.json()["imported_count"] == 0
    assert reload_dup.json()["duplicate_count"] == 6

    # 3. Also test Google Takeout JSON bulk import into the same location
    takeout_json = json.dumps(
        {
            "reviews": [
                {
                    "reviewId": "takeout-rev-001",
                    "starRating": "ONE",
                    "reviewer": {"displayName": "FakeThreatBot"},
                    "comment": "I will find where you live and hurt your staff unless you pay me back right now!",
                    "createTime": "2026-12-20T10:00:00Z",
                }
            ]
        }
    )
    takeout_res = await bulk_env.post(
        "/api/v1/bulk-automation/load-location",
        headers=headers_a,
        json={
            "existing_location_id": loc_id,
            "csv_or_json_content": takeout_json,
        },
    )
    assert takeout_res.status_code == 201, takeout_res.text
    assert takeout_res.json()["imported_count"] == 1
    assert takeout_res.json()["active"]["summary"]["by_star"]["1"]["total"] == 3

    # 4. 1-Click Master Bulk Appeal Pack for ALL 1-Star + 2-Star reviews (only policy violations)
    appeal_pack = await bulk_env.post(
        "/api/v1/bulk-automation/bulk-appeal",
        headers=headers_a,
        json={
            "location_id": loc_id,
            "star_ratings": [1, 2],
            "only_policy_violations": True,
            "not_real_customers_note": "Checked clinic PMS: none of these reviewers have appointments.",
        },
    )
    assert appeal_pack.status_code == 200, appeal_pack.text
    pack = appeal_pack.json()
    assert pack["case_count"] >= 2
    assert "=== 1-STAR REVIEWS" in pack["master_appeal_text"]
    assert "Checked clinic PMS" in pack["master_appeal_text"]
    assert len(pack["report_ids"]) == pack["case_count"]

    # 5. Export Bulk Appeal Pack as Printable PDF, CSV, and TXT
    pdf_resp = await bulk_env.post(
        "/api/v1/bulk-automation/bulk-appeal/export",
        headers=headers_a,
        json={
            "location_id": loc_id,
            "star_ratings": [1, 2, 3],
            "only_policy_violations": False,
            "format": "pdf",
        },
    )
    assert pdf_resp.status_code == 200, pdf_resp.text
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_resp.content

    csv_resp = await bulk_env.post(
        "/api/v1/bulk-automation/bulk-appeal/export",
        headers=headers_a,
        json={
            "location_id": loc_id,
            "star_ratings": [1, 2],
            "format": "csv",
        },
    )
    assert csv_resp.status_code == 200
    assert "Star Rating,Reviewer Name" in csv_resp.text

    # 6. 1-Click Mark Entire Batch Submitted -> Removed
    sub_batch = await bulk_env.post(
        "/api/v1/bulk-automation/bulk-status",
        headers=headers_a,
        json={
            "report_ids": pack["report_ids"],
            "simple_status": "submitted",
        },
    )
    assert sub_batch.status_code == 200, sub_batch.text
    assert sub_batch.json()["updated_count"] == len(pack["report_ids"])

    # Verify workspace reflects submitted count
    ws = await bulk_env.get(f"/api/v1/bulk-automation/workspace?location_id={loc_id}", headers=headers_a)
    assert ws.status_code == 200
    assert ws.json()["active"]["summary"]["by_star"]["1"]["submitted"] >= 1

    # 7. Strict Cross-Tenant Isolation: Tenant B cannot view, appeal, or update Tenant A's location/reports
    b_ws = await bulk_env.get(f"/api/v1/bulk-automation/workspace?location_id={loc_id}", headers=headers_b)
    assert b_ws.status_code == 404

    b_appeal = await bulk_env.post(
        "/api/v1/bulk-automation/bulk-appeal",
        headers=headers_b,
        json={"location_id": loc_id, "star_ratings": [1]},
    )
    assert b_appeal.status_code == 404

    b_status = await bulk_env.post(
        "/api/v1/bulk-automation/bulk-status",
        headers=headers_b,
        json={"report_ids": pack["report_ids"], "simple_status": "removed"},
    )
    assert b_status.status_code == 404

    # 8. Template download works cleanly
    tpl = await bulk_env.get("/api/v1/bulk-automation/sample-template")
    assert tpl.status_code == 200
    assert "rating,reviewer_name,review_text" in tpl.text


@pytest.mark.asyncio
async def test_bulk_gbp_one_click_auto_discover_sync_and_classify(
    bulk_env: httpx.AsyncClient,
) -> None:
    reg = await bulk_env.post(
        "/api/v1/auth/register",
        json={
            "email": "shawarma@ownerbiz.com",
            "password": "StrongPassword!2026",
            "full_name": "Shawarma Owner",
            "organization_name": "Shawarma Stop",
            "tenant_type": "individual_business",
        },
    )
    assert reg.status_code == 201, reg.text
    headers = {"Authorization": f"Bearer {reg.json()['session']['access_token']}"}

    # Before connecting GBP, sync-gbp gives a clean 400
    no_gbp = await bulk_env.post("/api/v1/bulk-automation/sync-gbp", headers=headers)
    assert no_gbp.status_code == 400

    # Complete GBP OAuth (using dev_adapter in test environment)
    start = await bulk_env.get("/api/v1/gbp/oauth/start", headers=headers)
    assert start.status_code == 200, start.text
    cb = await bulk_env.post(
        "/api/v1/gbp/oauth/callback",
        headers=headers,
        json={"state": start.json()["state"], "code": "test-oauth-code"},
    )
    assert cb.status_code == 200, cb.text

    # 1-Click Full GBP Sync -> auto-discovers accounts & locations -> syncs reviews -> classifies into 1-5 stars
    synced = await bulk_env.post("/api/v1/bulk-automation/sync-gbp", headers=headers)
    assert synced.status_code == 200, synced.text
    body = synced.json()
    assert body["locations_synced"] >= 1
    assert body["reviews_created"] >= 1
    assert body["classified_count"] >= 1
    assert body["active"]["summary"]["total_reviews"] >= 1

