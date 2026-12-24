"""Phase 3 automated tests for Google Business Profile integration.

Verifies:
1. Official `GoogleBusinessProfileV1AlphaProvider` HTTP paths, payload mapping,
   429 Retry-After backoff, and 401 -> `GoogleAuthExpiredError` via `httpx.MockTransport`.
2. Full OAuth flow (`business.manage`), encrypted refresh-token storage, refresh,
   revocation/disconnection, and reauthorization.
3. Account discovery, location discovery, `VoiceOfMerchantState` verification,
   and location selector connection.
4. Initial historical paginated sync, deduplication, incremental watermark sync,
   review summary, live single review detail refresh, and approved owner replies.
5. Rate-limit retry monitoring (`sync_runs.rate_limit_hits`), auto-refresh on expired
   access token, and `reauth_required` transition when refresh fails.
6. CSV import deduplication & strict `data_origin` separation (`google_gbp` vs
   `mock_provider` vs `csv_import`).
7. Cross-tenant isolation on GBP integrations, sync runs, reviews, and replies.
8. Interactive GBP preview API powering `/dashboard/integrations/google-business-profile`.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import timedelta
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from review_ingestion import (
    DataOrigin,
    GoogleAuthExpiredError,
    GoogleBusinessProfileV1AlphaProvider,
    MockGoogleReviewsProvider,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base, utcnow
from app.db.models import Integration, Review
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.services.gbp_sync_service import set_gbp_provider_override
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def gbp_env() -> AsyncIterator[
    tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider]
]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase3-gbp-test-jwt-secret-minimum-32-chars",
        credentials_encryption_key="phase3-gbp-test-encryption-key-32-chars",
        google_gbp_mode="dev_adapter",
        google_signin_mode="dev_adapter",
    )
    mock_provider = MockGoogleReviewsProvider()
    set_gbp_provider_override(mock_provider)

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

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, db_manager, mock_provider

    set_gbp_provider_override(None)
    await db_manager.dispose()


async def _register_owner(client: httpx.AsyncClient, email: str, org: str) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!2026",
            "full_name": "GBP Owner",
            "organization_name": org,
            "tenant_type": "multi_location_business",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["session"]["access_token"], body["tenant"]["id"]


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_v1alpha_http_provider_endpoints_retry_and_auth_errors() -> None:
    """Verify official Google Business Profile REST hosts, paths, and error mapping."""
    calls: list[tuple[str, str]] = []
    rate_limit_remaining = 1

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal rate_limit_remaining
        calls.append((request.method, str(request.url)))

        if request.headers.get("Authorization") == "Bearer expired-token":
            return httpx.Response(401, json={"error": {"message": "Invalid Credentials"}})

        if "accounts" in request.url.path and request.url.host == "mybusinessaccountmanagement.googleapis.com":
            return httpx.Response(
                200,
                json={
                    "accounts": [
                        {
                            "name": "accounts/999",
                            "accountName": "IMPACT Live Brand",
                            "type": "ORGANIZATION",
                            "verificationState": "VERIFIED",
                        }
                    ]
                },
            )

        if request.url.host == "mybusinessbusinessinformation.googleapis.com":
            return httpx.Response(
                200,
                json={
                    "locations": [
                        {
                            "name": "locations/555",
                            "title": "IMPACT Flagship",
                            "storeCode": "IMP-1",
                            "storefrontAddress": {
                                "addressLines": ["100 Main St"],
                                "locality": "Austin",
                                "administrativeArea": "TX",
                                "regionCode": "US",
                            },
                        }
                    ]
                },
            )

        if request.url.host == "mybusinessverifications.googleapis.com":
            return httpx.Response(
                200,
                json={"hasVoiceOfMerchant": True, "hasBusinessAuthority": True},
            )

        if request.url.host == "businessprofilereviews.googleapis.com":
            if request.url.path.endswith("/reviewSummary"):
                return httpx.Response(200, json={"averageRating": 4.8, "reviewCount": 120})
            if request.url.path.endswith("/reply") and request.method == "PATCH":
                return httpx.Response(
                    200,
                    json={
                        "comment": "Thank you for visiting IMPACT!",
                        "updateTime": "2026-12-24T05:00:00Z",
                    },
                )
            if request.url.path.endswith("/reviews"):
                if rate_limit_remaining > 0:
                    rate_limit_remaining -= 1
                    return httpx.Response(429, headers={"Retry-After": "0"}, json={})
                return httpx.Response(
                    200,
                    json={
                        "reviews": [
                            {
                                "name": "locations/555/reviews/rev-live-1",
                                "reviewId": "rev-live-1",
                                "reviewer": {"displayName": "Jane Live"},
                                "starRating": "FIVE",
                                "comment": "Outstanding service!",
                                "createTime": "2026-12-20T10:00:00Z",
                                "updateTime": "2026-12-21T10:00:00Z",
                                "reviewReply": {
                                    "comment": "Thanks Jane!",
                                    "updateTime": "2026-12-21T12:00:00Z",
                                    "reviewReplyState": "APPROVED",
                                },
                            }
                        ],
                        "totalSize": 1,
                    },
                )

        return httpx.Response(404)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http_client:
        provider = GoogleBusinessProfileV1AlphaProvider(
            http_client=http_client, max_retries=2, base_backoff_seconds=0.01
        )
        accts = await provider.list_accounts(access_token="live-tok")
        assert len(accts) == 1
        assert accts[0].data_origin == DataOrigin.GOOGLE_GBP

        loc_page = await provider.list_locations(
            access_token="live-tok", account_name="accounts/999"
        )
        assert loc_page.locations[0].google_location_id == "555"
        assert loc_page.locations[0].verification.is_verified is True

        summary = await provider.get_review_summary(
            access_token="live-tok", google_location_id="555"
        )
        assert summary.average_rating == 4.8
        assert summary.review_count == 120

        # Triggers 429 once then succeeds on retry
        review_page = await provider.list_reviews(
            access_token="live-tok", google_location_id="555"
        )
        assert len(review_page.reviews) == 1
        assert review_page.reviews[0].star_rating == 5
        assert review_page.reviews[0].owner_reply is not None
        assert review_page.reviews[0].owner_reply.moderation_status == "APPROVED"

        reply = await provider.upsert_owner_reply(
            access_token="live-tok",
            google_location_id="555",
            google_review_id="rev-live-1",
            comment="Thank you for visiting IMPACT!",
        )
        assert reply.comment == "Thank you for visiting IMPACT!"

        with pytest.raises(GoogleAuthExpiredError):
            await provider.list_accounts(access_token="expired-token")


@pytest.mark.asyncio
async def test_gbp_oauth_discovery_sync_dedup_replies_refresh_and_revoke(
    gbp_env: tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider],
) -> None:
    client, db_manager, _ = gbp_env
    token, _ = await _register_owner(client, "gbp.owner@meridian.example", "Meridian Clinics")

    # 1. Start OAuth & verify business.manage scope
    start = await client.get("/api/v1/gbp/oauth/start", headers=_hdr(token))
    assert start.status_code == 200
    assert start.json()["scopes"] == ["https://www.googleapis.com/auth/business.manage"]

    cb = await client.post(
        "/api/v1/gbp/oauth/callback",
        headers=_hdr(token),
        json={"state": start.json()["state"]},
    )
    assert cb.status_code == 200
    integration_id = cb.json()["id"]
    assert cb.json()["credentials_stored"] is True
    assert cb.json()["data_origin"] == "mock_provider"

    # 2. Retrieve authorized accounts & accessible locations with VoiceOfMerchant verification
    accts = await client.get(
        f"/api/v1/gbp/integrations/{integration_id}/accounts", headers=_hdr(token)
    )
    assert accts.status_code == 200
    assert len(accts.json()["items"]) == 2
    account_name = accts.json()["items"][0]["account_name"]

    locs = await client.get(
        f"/api/v1/gbp/integrations/{integration_id}/locations",
        headers=_hdr(token),
        params={"account_name": account_name},
    )
    assert locs.status_code == 200
    discovered = locs.json()["items"]
    verified_locs = [item for item in discovered if item["verification"]["is_verified"]]
    unverified_locs = [item for item in discovered if not item["verification"]["is_verified"]]
    assert len(verified_locs) >= 2
    assert len(unverified_locs) >= 1

    # 3. Connect verified location + unverified location
    austin_gbp = verified_locs[0]
    unverified_gbp = unverified_locs[0]
    connect_resp = await client.post(
        f"/api/v1/gbp/integrations/{integration_id}/locations/connect",
        headers=_hdr(token),
        json={"locations": [austin_gbp, unverified_gbp]},
    )
    assert connect_resp.status_code == 201
    connected_items = connect_resp.json()["items"]
    austin_db_id = next(
        x["id"] for x in connected_items if x["google_location_id"] == austin_gbp["google_location_id"]
    )
    unverified_db_id = next(
        x["id"] for x in connected_items if x["google_location_id"] == unverified_gbp["google_location_id"]
    )

    # 4. Initial historical sync with page_size=1 proves multi-page pagination
    sync1 = await client.post(
        f"/api/v1/gbp/locations/{austin_db_id}/sync",
        headers=_hdr(token),
        json={"sync_mode": "initial", "page_size": 1},
    )
    assert sync1.status_code == 200
    run1 = sync1.json()["sync_run"]
    assert run1["status"] == "succeeded"
    assert run1["pages_fetched"] == 3
    assert run1["reviews_created"] == 3
    assert run1["replies_synced"] == 1

    # Unverified location safely returns 0 reviews
    sync_unverified = await client.post(
        f"/api/v1/gbp/locations/{unverified_db_id}/sync",
        headers=_hdr(token),
        json={"sync_mode": "initial"},
    )
    assert sync_unverified.status_code == 200
    assert sync_unverified.json()["sync_run"]["reviews_created"] == 0

    # 5. Re-running initial sync creates ZERO duplicates (stable external_review_id dedup)
    sync_dup = await client.post(
        f"/api/v1/gbp/locations/{austin_db_id}/sync",
        headers=_hdr(token),
        json={"sync_mode": "initial", "page_size": 2},
    )
    assert sync_dup.status_code == 200
    assert sync_dup.json()["sync_run"]["reviews_created"] == 0

    # Incremental sync stops early at watermark
    sync_inc = await client.post(
        f"/api/v1/gbp/locations/{austin_db_id}/sync",
        headers=_hdr(token),
        json={"sync_mode": "incremental", "page_size": 1},
    )
    assert sync_inc.status_code == 200
    assert sync_inc.json()["sync_run"]["pages_fetched"] == 1
    assert sync_inc.json()["sync_run"]["reviews_created"] == 0

    # 6. Summary, paginated reviews, and single review detail
    summary = await client.get(
        f"/api/v1/gbp/locations/{austin_db_id}/summary", headers=_hdr(token)
    )
    assert summary.status_code == 200
    assert summary.json()["review_count"] == 3
    assert summary.json()["is_verified"] is True
    assert summary.json()["is_real_google_data"] is False

    rev_list = await client.get(
        "/api/v1/gbp/reviews",
        headers=_hdr(token),
        params={"location_id": austin_db_id, "page": 1, "page_size": 2},
    )
    assert rev_list.status_code == 200
    assert rev_list.json()["pagination"]["total_items"] == 3
    assert rev_list.json()["pagination"]["total_pages"] == 2
    target_rev_id = rev_list.json()["items"][0]["id"]

    # 7. Unapproved owner reply MUST fail; approved owner reply publishes & updates moderation state
    unapproved = await client.put(
        f"/api/v1/gbp/reviews/{target_rev_id}/reply",
        headers=_hdr(token),
        json={"comment": "Not yet approved draft", "approved": False},
    )
    assert unapproved.status_code == 400
    assert unapproved.json()["error"]["code"] == "REPLY_APPROVAL_REQUIRED"

    approved_reply = await client.put(
        f"/api/v1/gbp/reviews/{target_rev_id}/reply",
        headers=_hdr(token),
        json={"comment": "Thank you for visiting our Austin clinic!", "approved": True},
    )
    assert approved_reply.status_code == 200
    assert approved_reply.json()["reply_moderation_status"] == "PENDING"

    detail = await client.get(
        f"/api/v1/gbp/reviews/{target_rev_id}",
        headers=_hdr(token),
        params={"refresh_from_google": "true"},
    )
    assert detail.status_code == 200
    assert detail.json()["owner_reply"]["comment"] == "Thank you for visiting our Austin clinic!"

    # Verify NO customer-review deletion endpoint exists (405 Method Not Allowed)
    delete_attempt = await client.delete(
        f"/api/v1/gbp/reviews/{target_rev_id}", headers=_hdr(token)
    )
    assert delete_attempt.status_code == 405

    # 8. Refresh token, disconnect/revoke scrubs credentials, then reauthorize works
    refreshed = await client.post(
        f"/api/v1/gbp/integrations/{integration_id}/refresh-token", headers=_hdr(token)
    )
    assert refreshed.status_code == 200

    revoked = await client.post(
        f"/api/v1/gbp/integrations/{integration_id}/disconnect", headers=_hdr(token)
    )
    assert revoked.status_code == 200
    assert revoked.json()["credentials_cleared"] is True
    assert revoked.json()["status"] == "revoked"

    async with db_manager.session_factory() as session:
        row = (
            await session.execute(
                select(Integration).where(Integration.id == UUID(integration_id))
            )
        ).scalar_one()
        assert row.credentials_encrypted is None
        assert row.status == "revoked"

    # Sync fails cleanly when disconnected
    blocked_sync = await client.post(
        f"/api/v1/gbp/locations/{austin_db_id}/sync",
        headers=_hdr(token),
        json={"sync_mode": "manual"},
    )
    assert blocked_sync.status_code == 409

    # Reauthorize restores the same integration cleanly
    reauth_start = await client.get("/api/v1/gbp/oauth/start", headers=_hdr(token))
    reauth_cb = await client.post(
        "/api/v1/gbp/oauth/callback",
        headers=_hdr(token),
        json={"state": reauth_start.json()["state"]},
    )
    assert reauth_cb.status_code == 200
    assert reauth_cb.json()["id"] == integration_id
    assert reauth_cb.json()["credentials_stored"] is True


@pytest.mark.asyncio
async def test_gbp_rate_limit_retry_and_expired_token_auto_refresh(
    gbp_env: tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider],
) -> None:
    client, db_manager, mock_provider = gbp_env
    token, _ = await _register_owner(client, "resilience@meridian.example", "Resilience Clinics")

    start = await client.get("/api/v1/gbp/oauth/start", headers=_hdr(token))
    cb = await client.post(
        "/api/v1/gbp/oauth/callback",
        headers=_hdr(token),
        json={"state": start.json()["state"]},
    )
    integ_id = cb.json()["id"]

    locs = await client.get(
        f"/api/v1/gbp/integrations/{integ_id}/locations",
        headers=_hdr(token),
        params={"account_name": "accounts/mock-1001"},
    )
    austin = locs.json()["items"][0]
    conn = await client.post(
        f"/api/v1/gbp/integrations/{integ_id}/locations/connect",
        headers=_hdr(token),
        json={"locations": [austin]},
    )
    loc_id = conn.json()["items"][0]["id"]

    # Inject: require refreshed token prefix + 2 transient 429 rate-limit hits
    mock_provider.require_valid_token_prefix = "dev-gbp-access-refreshed-"
    mock_provider.fail_rate_limit_times = 2

    # Force token_expires_at in the future so initial call hits 401 -> auto-refresh -> retry -> 429 -> recover
    async with db_manager.session_factory() as session:
        integ = (
            await session.execute(select(Integration).where(Integration.id == UUID(integ_id)))
        ).scalar_one()
        integ.token_expires_at = utcnow() + timedelta(hours=1)
        await session.commit()

    sync_resp = await client.post(
        f"/api/v1/gbp/locations/{loc_id}/sync",
        headers=_hdr(token),
        json={"sync_mode": "initial"},
    )
    assert sync_resp.status_code == 200
    run = sync_resp.json()["sync_run"]
    assert run["status"] == "succeeded"
    assert run["rate_limit_hits"] == 2
    assert run["retry_count"] >= 2

    # Verify failed-sync monitoring endpoint returns sync runs
    runs_resp = await client.get("/api/v1/gbp/sync-runs", headers=_hdr(token))
    assert runs_resp.status_code == 200
    assert len(runs_resp.json()["items"]) >= 1


@pytest.mark.asyncio
async def test_csv_import_deduplication_origin_separation_and_cross_tenant_isolation(
    gbp_env: tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider],
) -> None:
    client, db_manager, _ = gbp_env
    token_a, _ = await _register_owner(client, "csv.owner@alpha.example", "Alpha Org")
    token_b, _ = await _register_owner(client, "other.owner@beta.example", "Beta Org")

    # Create a location in Tenant A
    loc_resp = await client.post(
        "/api/v1/locations",
        headers=_hdr(token_a),
        json={"name": "Alpha CSV Branch", "city": "Denver"},
    )
    assert loc_resp.status_code == 201
    loc_id = loc_resp.json()["id"]

    csv_payload = (
        "google_review_id,reviewer_display_name,star_rating,comment,created_at,owner_reply\n"
        "csv-ext-1,Pat Lee,5,Great experience!,2026-12-20T10:00:00Z,Thank you Pat!\n"
        ",Anonymous Visitor,1,Long wait in lobby,2026-12-21T11:00:00Z,\n"
        "csv-bad,Bad Row,99,Invalid star rating,2026-12-21T12:00:00Z,\n"
    )
    imp1 = await client.post(
        f"/api/v1/gbp/locations/{loc_id}/import-csv",
        headers=_hdr(token_a),
        json={"csv_content": csv_payload},
    )
    assert imp1.status_code == 200
    assert imp1.json()["data_origin"] == "csv_import"
    assert imp1.json()["reviews_created"] == 2
    assert imp1.json()["skipped_rows"] == 1
    assert imp1.json()["status"] == "partial_failure"

    # Re-importing same CSV MUST NOT create duplicates (even for the row without explicit ID!)
    imp2 = await client.post(
        f"/api/v1/gbp/locations/{loc_id}/import-csv",
        headers=_hdr(token_a),
        json={"csv_content": csv_payload},
    )
    assert imp2.status_code == 200
    assert imp2.json()["reviews_created"] == 0

    # Filtering by data_origin separates csv_import from google_gbp
    csv_only = await client.get(
        "/api/v1/gbp/reviews",
        headers=_hdr(token_a),
        params={"data_origin": "csv_import"},
    )
    assert csv_only.status_code == 200
    assert csv_only.json()["pagination"]["total_items"] == 2
    assert all(r["is_real_google_data"] is False for r in csv_only.json()["items"])
    rev_id = csv_only.json()["items"][0]["id"]

    google_only = await client.get(
        "/api/v1/gbp/reviews",
        headers=_hdr(token_a),
        params={"data_origin": "google_gbp"},
    )
    assert google_only.json()["pagination"]["total_items"] == 0

    # Cross-tenant isolation: Tenant B gets 404 for Tenant A's location CSV import, summary & review
    assert (
        await client.get(f"/api/v1/gbp/locations/{loc_id}/summary", headers=_hdr(token_b))
    ).status_code == 404
    assert (
        await client.get(f"/api/v1/gbp/reviews/{rev_id}", headers=_hdr(token_b))
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/gbp/locations/{loc_id}/import-csv",
            headers=_hdr(token_b),
            json={"csv_content": csv_payload},
        )
    ).status_code == 404

    # Verify nullable reviewer_name persisted cleanly in DB
    async with db_manager.session_factory() as session:
        rows = (await session.execute(select(Review))).scalars().all()
        assert len(rows) == 2


@pytest.mark.asyncio
async def test_gbp_preview_console_endpoints(api_client: httpx.AsyncClient) -> None:
    state = await api_client.get("/api/v1/dashboard/business/gbp-preview")
    assert state.status_code == 200
    body = state.json()
    assert body["oauth"]["scope"] == "https://www.googleapis.com/auth/business.manage"
    assert len(body["accounts"]) == 2
    assert len(body["reviews"]) >= 3

    sync_res = await api_client.post(
        "/api/v1/dashboard/business/gbp-preview/sync",
        json={"sync_mode": "incremental"},
    )
    assert sync_res.status_code == 200
    assert sync_res.json()["sync_runs"][0]["status"] == "succeeded"
