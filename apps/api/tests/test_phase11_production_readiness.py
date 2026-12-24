"""Phase 11 — Production Readiness Functional, Security, Storage, Worker DLQ & AI Audit Suite.

Validates:
1. End-to-End Functional Production Journey across Phases 0-10:
   Signup -> Login -> Tenant creation -> Business/Location creation -> Agency registration
   & Client creation -> Google GBP OAuth connect & Review Sync -> AI Review Classification ->
   Evidence upload -> Report preparation & approval -> AI reply generation & GBP publish ->
   Analytics & CSV/PDF export -> Subscription upgrade & usage limit 402 enforcement.
2. Security Hardening Audit:
   - Production HTTP security headers (HSTS, nosniff, DENY, Referrer-Policy, Permissions-Policy,
     Cache-Control: no-store on /auth and /admin)
   - Production OpenAPI/Swagger hiding when APP_ENV=production & ENABLE_PRODUCTION_DOCS=false
   - Production configuration fail-fast validators (placeholder secrets, dev_adapter, test_gateway)
   - CSRF cross-origin cookie rejection (`403 CSRF_ORIGIN_MISMATCH`) vs allowed origin pass
   - XSS payload blocking (`javascript:` URL rejected, JSON nosniff containment)
   - SQL injection resilience on auth/search/resource creation
   - Per-IP rate limiting (`429 RATE_LIMIT_EXCEEDED`, `Retry-After`, `X-RateLimit-*`)
   - Sensitive information sanitization (no tracebacks, DB URLs, or secrets in error envelopes)
3. Private S3-Compatible Object Storage Isolation (AES256 + private ACL + tenant prefix + path traversal)
   and ARQ Worker Exponential Retry + Dead-Letter Queue (DLQ) Archival.
4. Expanded 36-Case Multilingual/Multi-Industry/Sarcastic/Short/Long/Ambiguous AI Evaluation
   with explicit False Positive & False Negative separate audit.
"""
from __future__ import annotations

import io
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import httpx
import pytest
import pytest_asyncio
from ai_intelligence import (
    AiReviewIntelligenceEngine,
    ClassificationCategory,
    EvaluationThresholds,
    run_evaluation_suite,
)
from pydantic import ValidationError
from review_ingestion import MockGoogleReviewsProvider
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import User
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.queue.worker import get_in_memory_dlq, run_with_retry_and_dlq
from app.services.evidence_storage import (
    LocalTenantEvidenceStorage,
    S3CompatibleTenantEvidenceStorage,
    set_evidence_storage_override,
)
from app.services.gbp_sync_service import set_gbp_provider_override
from tests.conftest import StubHealthTarget


def _build_test_settings(
    *,
    app_env: str = "test",
    rate_limit_enabled: bool = True,
    rate_limit_requests_per_minute: int = 200,
    rate_limit_auth_requests_per_minute: int = 30,
    enable_production_docs: bool = False,
) -> Settings:
    if app_env == "production":
        return Settings(
            app_env="production",
            log_format="json",
            database_url="sqlite+aiosqlite:///:memory:",
            auth_mode="jwt",
            auth_jwt_secret="prod-phase11-jwt-secret-key-minimum-32-chars!",
            admin_jwt_secret="prod-phase11-admin-secret-key-distinct-32-chars!",
            credentials_encryption_key="prod-phase11-enc-master-key-minimum-32-chars!",
            billing_provider_mode="stripe",
            billing_webhook_secret="prod-phase11-billing-webhook-secret-32-chars!",
            ai_provider_mode="dev_adapter",
            google_gbp_mode="dev_adapter",
            rate_limit_enabled=rate_limit_enabled,
            rate_limit_requests_per_minute=rate_limit_requests_per_minute,
            rate_limit_auth_requests_per_minute=rate_limit_auth_requests_per_minute,
            enable_production_docs=enable_production_docs,
            cors_origins="https://app.aireviewguard.com",
        )
    return Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase11-test-jwt-secret-key-minimum-32-chars!",
        admin_jwt_secret="phase11-test-admin-secret-distinct-32-chars!",
        credentials_encryption_key="phase11-test-encryption-key-minimum-32-chars!",
        billing_provider_mode="test_gateway",
        billing_webhook_secret="phase11-test-billing-webhook-secret-32-chars!",
        ai_provider_mode="dev_adapter",
        google_gbp_mode="dev_adapter",
        google_signin_mode="dev_adapter",
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_requests_per_minute=rate_limit_requests_per_minute,
        rate_limit_auth_requests_per_minute=rate_limit_auth_requests_per_minute,
        cors_origins="http://localhost:3000",
    )


@pytest_asyncio.fixture
async def prod_audit_env(
    tmp_path,
) -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager, Settings]]:
    settings = _build_test_settings()
    mock_gbp = MockGoogleReviewsProvider()
    set_gbp_provider_override(mock_gbp)
    set_evidence_storage_override(LocalTenantEvidenceStorage(tmp_path / "evidence"))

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
    async with httpx.AsyncClient(
        transport=transport, base_url="http://testserver"
    ) as client:
        yield client, db_manager, settings

    set_gbp_provider_override(None)
    set_evidence_storage_override(None)
    await db_manager.dispose()


def _hdr(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_end_to_end_functional_production_journey(
    prod_audit_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    """Exercises all 14 required Phase 11 functional workflows end-to-end."""
    client, _db, _settings = prod_audit_env

    # 1. Signup & Login
    reg = await client.post(
        "/api/v1/auth/register",
        json={
            "email": "founder@northstar-dental.com",
            "password": "StrongProdPassword!2026",
            "full_name": "Dr. Maya Lin",
            "organization_name": "Northstar Dental Group",
            "tenant_type": "multi_location_business",
        },
    )
    assert reg.status_code == 201, reg.text
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "founder@northstar-dental.com",
            "password": "StrongProdPassword!2026",
        },
    )
    assert login.status_code == 200, login.text
    token = login.json()["session"]["access_token"]
    headers = _hdr(token)

    # 2. Tenant creation & Business/Location creation
    second_tenant = await client.post(
        "/api/v1/tenants",
        headers=headers,
        json={
            "name": "Northstar Orthodontics",
            "tenant_type": "individual_business",
            "plan_tier": "growth",
        },
    )
    assert second_tenant.status_code == 201, second_tenant.text

    # 3. Subscription upgrade (STARTER -> GROWTH so multi-location works cleanly)
    sub_create = await client.post(
        "/api/v1/billing/subscription",
        headers={**headers, "Idempotency-Key": "e2e-sub-create-1"},
        json={"plan_code": "starter", "billing_cycle": "monthly"},
    )
    assert sub_create.status_code in (200, 201), sub_create.text

    # Create 2 locations (at STARTER limit = 2) and prove 3rd hits HTTP 402 usage limit
    loc1 = await client.post(
        "/api/v1/locations",
        headers=headers,
        json={"name": "Downtown Dental Clinic", "city": "Austin", "country_code": "US"},
    )
    assert loc1.status_code == 201, loc1.text
    loc2 = await client.post(
        "/api/v1/locations",
        headers=headers,
        json={"name": "Westside Dental Clinic", "city": "Austin", "country_code": "US"},
    )
    assert loc2.status_code == 201, loc2.text
    loc3_blocked = await client.post(
        "/api/v1/locations",
        headers=headers,
        json={"name": "Northside Clinic", "city": "Austin", "country_code": "US"},
    )
    assert loc3_blocked.status_code == 402, loc3_blocked.text

    # Upgrade to GROWTH (limit 10 locations)
    upgrade = await client.post(
        "/api/v1/billing/subscription/change-plan",
        headers={**headers, "Idempotency-Key": "e2e-upgrade-growth"},
        json={"target_plan_code": "growth", "billing_cycle": "monthly"},
    )
    assert upgrade.status_code == 200, upgrade.text
    assert upgrade.json()["subscription"]["plan_tier"] == "growth"

    # 4. Agency management: register agency & create managed client + location
    agency_reg = await client.post(
        "/api/v1/agency/register",
        json={
            "email": "owner@apex-reputation.com",
            "password": "StrongAgencyPassword!2026",
            "full_name": "Elena Vance",
            "agency_name": "Apex Reputation Partners",
            "plan_tier": "agency",
        },
    )
    assert agency_reg.status_code == 201, agency_reg.text
    agency_token = agency_reg.json()["session"]["access_token"]
    agency_headers = _hdr(agency_token)

    agency_client = await client.post(
        "/api/v1/agency/clients",
        headers=agency_headers,
        json={
            "name": "Summit Hospitality Group",
            "industry": "hospitality",
            "contact_email": "gm@summithospitality.com",
        },
    )
    assert agency_client.status_code == 201, agency_client.text
    agency_client_id = agency_client.json()["id"]
    agency_loc = await client.post(
        f"/api/v1/agency/clients/{agency_client_id}/locations",
        headers=agency_headers,
        json={"name": "Summit Flagship Hotel", "city": "Denver", "country_code": "US"},
    )
    assert agency_loc.status_code == 201, agency_loc.text

    # 5. Google Business Profile OAuth connect, discover locations, connect & sync reviews
    oauth_start = await client.get("/api/v1/gbp/oauth/start", headers=headers)
    assert oauth_start.status_code == 200, oauth_start.text
    oauth_cb = await client.post(
        "/api/v1/gbp/oauth/callback",
        headers=headers,
        json={"state": oauth_start.json()["state"], "code": "mock-prod-e2e-code"},
    )
    assert oauth_cb.status_code == 200, oauth_cb.text
    integration_id = oauth_cb.json()["id"]

    accounts_resp = await client.get(
        f"/api/v1/gbp/integrations/{integration_id}/accounts", headers=headers
    )
    assert accounts_resp.status_code == 200, accounts_resp.text
    account_name = accounts_resp.json()["items"][0]["account_name"]

    gbp_locs_resp = await client.get(
        f"/api/v1/gbp/integrations/{integration_id}/locations",
        headers=headers,
        params={"account_name": account_name},
    )
    assert gbp_locs_resp.status_code == 200, gbp_locs_resp.text
    first_gbp_loc = gbp_locs_resp.json()["items"][0]

    connect_resp = await client.post(
        f"/api/v1/gbp/integrations/{integration_id}/locations/connect",
        headers=headers,
        json={"locations": [first_gbp_loc]},
    )
    assert connect_resp.status_code == 201, connect_resp.text
    connected_loc_id = connect_resp.json()["items"][0]["id"]

    sync_resp = await client.post(
        f"/api/v1/gbp/locations/{connected_loc_id}/sync",
        headers=headers,
        json={"sync_mode": "initial"},
    )
    assert sync_resp.status_code == 200, sync_resp.text
    sync_payload = sync_resp.json()
    created_cnt = (
        sync_payload["sync_run"]["reviews_created"]
        if "sync_run" in sync_payload
        else sync_payload["reviews_created"]
    )
    assert created_cnt >= 1

    reviews_resp = await client.get("/api/v1/gbp/reviews", headers=headers)
    assert reviews_resp.status_code == 200, reviews_resp.text
    reviews = reviews_resp.json()["items"]
    assert len(reviews) >= 2
    target_review_id = reviews[0]["id"]

    # 6. AI Review Classification on synced review
    ai_resp = await client.post(
        f"/api/v1/intelligence/reviews/{target_review_id}/analyze",
        headers=headers,
        json={"business_industry": "dental", "force_reanalysis": True},
    )
    assert ai_resp.status_code == 200, ai_resp.text
    ai_body = ai_resp.json()
    analysis_obj = ai_body.get("analysis", ai_body)
    assert "primary_classification" in analysis_obj
    assert "scores" in analysis_obj

    # 7. Evidence Management (PNG screenshot upload with valid PNG magic bytes)
    png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
    ev_resp = await client.post(
        "/api/v1/evidence/upload",
        headers=headers,
        data={
            "review_id": target_review_id,
            "evidence_type": "screenshot",
            "title": "Appointment ledger verification screenshot",
            "summary": "No matching appointment found in booking calendar.",
            "source_label": "practice_management_system",
        },
        files={"file": ("ledger_check.png", png_bytes, "image/png")},
    )
    assert ev_resp.status_code == 201, ev_resp.text
    evidence_id = ev_resp.json()["id"]
    dl_resp = await client.get(
        f"/api/v1/evidence/{evidence_id}/download", headers=headers
    )
    assert dl_resp.status_code == 200
    assert dl_resp.content == png_bytes

    # 8. Report workflow: Prepare -> Transition -> Approve
    rep_resp = await client.post(
        "/api/v1/reports/prepare",
        headers=headers,
        json={"review_id": target_review_id, "initial_status": "READY_FOR_APPROVAL"},
    )
    assert rep_resp.status_code == 201, rep_resp.text
    report_id = rep_resp.json()["id"]
    approve_rep = await client.post(
        f"/api/v1/reports/{report_id}/approve",
        headers=headers,
        json={"approval_note": "Verified by clinic manager for manual Google reporting."},
    )
    assert approve_rep.status_code == 200, approve_rep.text
    assert approve_rep.json()["status"] == "APPROVED"

    # 9. AI Response Generation, Approval & GBP Reply Publishing
    reply_review_id = reviews[-1]["id"]
    gen_resp = await client.post(
        f"/api/v1/responses/reviews/{reply_review_id}/generate",
        headers=headers,
        json={"tone": "professional", "preferred_length": "medium"},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    response_id = gen_resp.json()["id"]

    approve_reply = await client.post(
        f"/api/v1/responses/{response_id}/approve",
        headers=headers,
        json={"human_reviewed_sensitive": True, "approval_note": "Approved for GBP."},
    )
    assert approve_reply.status_code == 200, approve_reply.text

    pub_reply = await client.post(
        f"/api/v1/responses/{response_id}/publish",
        headers=headers,
        json={"publish_to_google": True},
    )
    assert pub_reply.status_code == 200, pub_reply.text
    assert pub_reply.json()["status"] == "published"

    # 10. Analytics & CSV/PDF Exports
    dash_analytics = await client.get("/api/v1/analytics/dashboard", headers=headers)
    assert dash_analytics.status_code == 200, dash_analytics.text
    assert dash_analytics.json()["dashboard"]["total_review_count"] >= 2

    csv_export = await client.get(
        "/api/v1/analytics/export",
        headers=headers,
        params={"format": "csv"},
    )
    assert csv_export.status_code == 200
    assert "text/csv" in csv_export.headers["content-type"]

    pdf_export = await client.get(
        "/api/v1/analytics/export",
        headers=headers,
        params={"format": "pdf"},
    )
    assert pdf_export.status_code == 200
    assert pdf_export.content.startswith(b"%PDF-")


@pytest.mark.asyncio
async def test_security_audit_csrf_xss_sqli_rate_limit_headers_and_info_leakage(
    prod_audit_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    """Comprehensive Phase 11 security audit across HTTP headers, CSRF, XSS, SQLi, rate limits & leakage."""
    client, db_manager, _settings = prod_audit_env

    # 1. Production Settings fail-fast guards
    with pytest.raises(ValidationError):
        Settings(app_env="production", auth_mode="dev_adapter")
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            auth_mode="jwt",
            auth_jwt_secret="CHANGE_ME_TOO_WEAK",
            admin_jwt_secret="valid-distinct-admin-secret-minimum-32-chars!",
            credentials_encryption_key="valid-enc-key-minimum-32-chars-prod!",
            billing_provider_mode="stripe",
            billing_webhook_secret="valid-billing-webhook-secret-minimum-24!",
        )
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            auth_mode="jwt",
            auth_jwt_secret="valid-prod-jwt-secret-minimum-32-chars!",
            admin_jwt_secret="valid-distinct-admin-secret-minimum-32-chars!",
            credentials_encryption_key="valid-enc-key-minimum-32-chars-prod!",
            billing_provider_mode="test_gateway",
            billing_webhook_secret="valid-billing-webhook-secret-minimum-24!",
        )

    # 2. Production OpenAPI docs hidden & HSTS enabled when APP_ENV=production
    prod_settings = _build_test_settings(app_env="production", enable_production_docs=False)
    prod_app = create_app(settings=prod_settings)
    prod_app.dependency_overrides[get_settings] = lambda: prod_settings
    prod_app.dependency_overrides[get_db_manager] = lambda: db_manager
    prod_app.dependency_overrides[get_redis_manager] = lambda: StubHealthTarget()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=prod_app), base_url="https://api.aireviewguard.com"
    ) as prod_client:
        docs_resp = await prod_client.get("/api/v1/docs")
        openapi_resp = await prod_client.get("/api/v1/openapi.json")
        assert docs_resp.status_code == 404
        assert openapi_resp.status_code == 404

        health_resp = await prod_client.get("/api/v1/health/live")
        assert health_resp.status_code == 200
        assert health_resp.headers["X-Content-Type-Options"] == "nosniff"
        assert health_resp.headers["X-Frame-Options"] == "DENY"
        assert "Strict-Transport-Security" in health_resp.headers
        assert "Referrer-Policy" in health_resp.headers
        assert "Permissions-Policy" in health_resp.headers

    # 3. Cache-Control: no-store on /auth and /admin routes
    auth_fail = await client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword!123"},
    )
    assert auth_fail.status_code == 401
    assert auth_fail.headers.get("Cache-Control") == "no-store"

    # 4. CSRF Origin Guard: cookie state-changing request from evil origin rejected with 403
    csrf_blocked = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Cookie": "rg_session=forged-cookie",
            "Origin": "https://evil-attacker.example",
        },
    )
    assert csrf_blocked.status_code == 403, csrf_blocked.text
    assert csrf_blocked.json()["error"]["code"] == "CSRF_ORIGIN_MISMATCH"

    # Same cookie request from allowed origin passes CSRF middleware (reaches auth handler -> 401)
    csrf_allowed = await client.post(
        "/api/v1/auth/logout",
        headers={
            "Cookie": "rg_session=forged-cookie",
            "Origin": "http://localhost:3000",
        },
    )
    assert csrf_allowed.status_code == 401

    # 5. XSS Payload Validation: register agency and verify javascript: URLs rejected
    agency_reg = await client.post(
        "/api/v1/agency/register",
        json={
            "email": "xss-audit@auditagency.com",
            "password": "StrongAuditPassword!2026",
            "full_name": "Security Auditor",
            "agency_name": "Audit Agency",
            "plan_tier": "agency",
        },
    )
    assert agency_reg.status_code == 201
    ag_headers = _hdr(agency_reg.json()["session"]["access_token"])

    xss_logo = await client.put(
        "/api/v1/agency/white-label",
        headers=ag_headers,
        json={
            "brand_name": "Audit Brand",
            "logo_url": "javascript:alert(document.cookie)",
            "primary_color": "#0F172A",
        },
    )
    assert xss_logo.status_code == 422, xss_logo.text

    # 6. SQL Injection Resilience: malicious payloads never bypass auth or alter DB tables
    sqli_login = await client.post(
        "/api/v1/auth/login",
        json={"email": "admin@example.com' OR '1'='1' --", "password": "x' OR '1'='1"},
    )
    assert sqli_login.status_code in (401, 422)

    sqli_client = await client.post(
        "/api/v1/agency/clients",
        headers=ag_headers,
        json={"name": "Acme'; DROP TABLE users; --", "industry": "retail"},
    )
    assert sqli_client.status_code == 201
    # Verify users table is completely intact
    async with db_manager.session_factory() as session:
        user_count = (await session.execute(select(func.count(User.id)))).scalar_one()
        assert user_count >= 1

    # 7. Sensitive Information Leakage Check on errors
    not_found = await client.get(f"/api/v1/locations/{uuid4()}", headers=ag_headers)
    assert not_found.status_code == 404
    err_text = not_found.text.lower()
    for forbidden in ("traceback", "sqlite", "postgresql", "auth_jwt_secret", "password_hash"):
        assert forbidden not in err_text

    # 8. Rate Limiting Audit (dedicated strict app with auth bucket = 3/min)
    rl_settings = _build_test_settings(
        rate_limit_enabled=True,
        rate_limit_auth_requests_per_minute=3,
        rate_limit_requests_per_minute=10,
    )
    rl_app = create_app(settings=rl_settings)
    rl_app.dependency_overrides[get_settings] = lambda: rl_settings
    rl_app.dependency_overrides[get_db_manager] = lambda: db_manager
    rl_app.dependency_overrides[get_redis_manager] = lambda: StubHealthTarget()

    async def _override_rl_session() -> AsyncIterator[AsyncSession]:
        async with db_manager.session_factory() as session:
            yield session

    rl_app.dependency_overrides[get_db_session] = _override_rl_session

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=rl_app), base_url="http://testserver"
    ) as rl_client:
        for i in range(3):
            r = await rl_client.post(
                "/api/v1/auth/login",
                json={"email": f"u{i}@test.com", "password": "BadPassword!123"},
            )
            assert r.status_code == 401
            assert r.headers["X-RateLimit-Limit"] == "3"
        blocked = await rl_client.post(
            "/api/v1/auth/login",
            json={"email": "u4@test.com", "password": "BadPassword!123"},
        )
        assert blocked.status_code == 429, blocked.text
        assert blocked.json()["error"]["code"] == "RATE_LIMIT_EXCEEDED"
        assert blocked.headers["X-RateLimit-Remaining"] == "0"
        assert int(blocked.headers["Retry-After"]) >= 1


@pytest.mark.asyncio
async def test_s3_compatible_storage_isolation_and_worker_retry_dlq() -> None:
    """Verify Private S3 object storage tenant containment, SSE-AES256 & ARQ retry + DLQ."""

    class _StubS3Client:
        def __init__(self) -> None:
            self.objects: dict[tuple[str, str], dict[str, Any]] = {}

        def put_object(self, **kwargs: Any) -> dict[str, Any]:
            self.objects[(kwargs["Bucket"], kwargs["Key"])] = kwargs
            return {"ETag": "stub-etag"}

        def get_object(self, **kwargs: Any) -> dict[str, Any]:
            rec = self.objects[(kwargs["Bucket"], kwargs["Key"])]
            return {"Body": io.BytesIO(rec["Body"])}

        def delete_object(self, **kwargs: Any) -> dict[str, Any]:
            self.objects.pop((kwargs["Bucket"], kwargs["Key"]), None)
            return {}

    stub_s3 = _StubS3Client()
    storage = S3CompatibleTenantEvidenceStorage(
        bucket_name="reviewguard-evidence-prod",
        region="us-east-1",
        s3_client=stub_s3,
    )
    tenant_a = uuid4()
    tenant_b = uuid4()
    review_id = uuid4()
    payload = b"evidence-pdf-bytes"

    key = storage.save_bytes(
        tenant_id=tenant_a,
        review_id=review_id,
        sanitized_filename="receipt.pdf",
        data=payload,
    )
    stored = stub_s3.objects[("reviewguard-evidence-prod", key)]
    assert stored["ServerSideEncryption"] == "AES256"
    assert stored["ACL"] == "private"
    assert key.startswith(f"{tenant_a}/{review_id}/")
    assert storage.read_bytes(tenant_id=tenant_a, storage_uri=key) == payload

    # Cross-tenant read & delete MUST raise PermissionError
    with pytest.raises(PermissionError):
        storage.read_bytes(tenant_id=tenant_b, storage_uri=key)
    with pytest.raises(PermissionError):
        storage.delete_blob(tenant_id=tenant_b, storage_uri=key)

    # Path traversal key MUST raise ValueError
    with pytest.raises(ValueError):
        storage.read_bytes(tenant_id=tenant_a, storage_uri=f"{tenant_a}/../{tenant_b}/secret.pdf")

    storage.delete_blob(tenant_id=tenant_a, storage_uri=key)
    assert ("reviewguard-evidence-prod", key) not in stub_s3.objects

    # Worker retry succeeds after transient error
    attempts = {"count": 0}

    async def _flaky_job() -> str:
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise RuntimeError("Transient upstream 503")
        return "recovered"

    recovered = await run_with_retry_and_dlq(
        job_name="sync_gbp_location_job",
        tenant_id=str(tenant_a),
        operation=_flaky_job,
        max_attempts=3,
        base_backoff_seconds=0.001,
    )
    assert recovered == "recovered"
    assert attempts["count"] == 2

    # Permanent failure retries max_attempts and lands in DLQ with tenant_id metadata
    dlq_before = len(get_in_memory_dlq())

    async def _always_fails() -> None:
        raise TimeoutError("Gemini upstream timeout")

    with pytest.raises(TimeoutError):
        await run_with_retry_and_dlq(
            job_name="analyze_stored_review_job",
            tenant_id=str(tenant_a),
            operation=_always_fails,
            max_attempts=2,
            base_backoff_seconds=0.001,
            payload_summary={"review_id": str(review_id)},
        )

    dlq_after = get_in_memory_dlq()
    assert len(dlq_after) == dlq_before + 1
    entry = dlq_after[-1]
    assert entry["job_name"] == "analyze_stored_review_job"
    assert entry["tenant_id"] == str(tenant_a)
    assert entry["attempts"] == 2
    assert entry["error_type"] == "TimeoutError"


@pytest.mark.asyncio
async def test_phase11_expanded_36_case_multilingual_sarcastic_ai_evaluation() -> None:
    """Audit expanded 36-case AI dataset covering 6 languages, 15 industries, short/long/sarcastic/ambiguous."""
    engine = AiReviewIntelligenceEngine(mode="dev_adapter")
    report = await run_evaluation_suite(
        engine=engine,
        thresholds=EvaluationThresholds(),
    )

    assert report.sample_count >= 36
    assert {"ar", "de", "en", "es", "fr", "pt"}.issubset(set(report.languages_covered))
    assert len(report.industries_covered) >= 14

    outcomes = {o.case_id: o for o in report.case_outcomes}

    # Sarcastic 1-star reviews MUST be recognized as GENUINE_NEGATIVE_FEEDBACK (NOT false positive violations)
    for cid in ("eval-027", "eval-028"):
        assert outcomes[cid].predicted_primary == ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK
        assert outcomes[cid].predicted_is_violation is False

    # Short reviews (negative & positive) accurately classified
    assert outcomes["eval-029"].predicted_primary == ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK
    assert outcomes["eval-030"].predicted_primary == ClassificationCategory.GENUINE_POSITIVE_FEEDBACK

    # Arabic reviews (positive, negative, spam) accurately classified
    assert outcomes["eval-034"].predicted_primary == ClassificationCategory.GENUINE_POSITIVE_FEEDBACK
    assert outcomes["eval-035"].predicted_primary == ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK
    assert outcomes["eval-036"].predicted_primary == ClassificationCategory.POTENTIAL_SPAM

    # Long detailed negative complaint MUST NOT trigger a false-positive policy violation
    assert outcomes["eval-031"].predicted_primary == ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK
    assert outcomes["eval-031"].predicted_is_violation is False

    # Ambiguous cases MUST yield UNCERTAIN
    assert outcomes["eval-032"].predicted_primary == ClassificationCategory.UNCERTAIN
    assert outcomes["eval-033"].predicted_primary == ClassificationCategory.UNCERTAIN

    # Separate False Positive & False Negative audit
    assert report.false_positive_cases == []
    assert report.false_negative_cases == []
    assert report.false_positive_rate == 0.0
    assert report.false_negative_rate == 0.0
    assert report.precision == 1.0
    assert report.recall == 1.0
    assert report.category_accuracy == 1.0
    assert report.gate_passed is True
