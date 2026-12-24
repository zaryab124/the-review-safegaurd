"""Phase 10 automated tests: Privileged Admin Auth, Least Privilege, Zero Token Leakage,
Emergency Suspension/Disconnection, AI Prompts/Policy Versioning, Support & Operational Alerts.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import (
    AuditLog,
    BillingInvoice,
    Integration,
    Location,
    Notification,
    OperationalAlert,
    Report,
    Review,
    ReviewAnalysis,
    SyncRun,
    User,
)
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from tests.conftest import StubHealthTarget

ADMIN_PASS = "SuperAdminStepUp!2026"
USER_PASS = "CustomerOwnerPass!2026"


@pytest_asyncio.fixture
async def admin_env() -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager, Settings]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase10-tenant-jwt-secret-minimum-32-characters",
        admin_jwt_secret="phase10-SEPARATE-admin-jwt-secret-min-32-chars",
        credentials_encryption_key="phase10-enc-key-minimum-32-characters-long",
        ai_provider_mode="dev_adapter",
        admin_ai_cost_alert_threshold_usd=1.0,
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

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, db_manager, settings

    await db_manager.dispose()


async def _register(
    client: httpx.AsyncClient,
    *,
    email: str,
    password: str,
    org_name: str,
    tenant_type: str = "individual_business",
) -> dict[str, Any]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": "Account Holder",
            "organization_name": org_name,
            "tenant_type": tenant_type,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


async def _create_super_admin_session(
    client: httpx.AsyncClient,
    db_manager: DatabaseManager,
    *,
    email: str = "root-ops@impact.example",
) -> tuple[str, str]:
    await _register(client, email=email, password=ADMIN_PASS, org_name="IMPACT Ops HQ")
    async with db_manager.session_factory() as session, session.begin():
        u = (await session.execute(select(User).where(User.email == email))).scalar_one()
        u.is_super_admin = True
    login = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": ADMIN_PASS}
    )
    assert login.status_code == 200, login.text
    data = login.json()
    return data["session"]["access_token"], data["user"]["id"]


async def _elevate_admin(
    client: httpx.AsyncClient,
    *,
    base_token: str,
    scopes: list[str],
    reason: str = "Routine platform administration verification",
) -> str:
    resp = await client.post(
        "/api/v1/admin/auth/elevate",
        headers={"Authorization": f"Bearer {base_token}"},
        json={"password": ADMIN_PASS, "requested_scopes": scopes, "reason": reason},
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["admin_access_token"]


def _admin_hdr(token: str) -> dict[str, str]:
    return {"X-Admin-Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_separate_privileged_admin_auth_least_privilege_scopes_and_denial_audits(
    admin_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = admin_env

    # 1. Ordinary tenant owner CANNOT elevate (403)
    cust = await _register(
        client, email="owner@regular-biz.example", password=USER_PASS, org_name="Regular Biz"
    )
    cust_tok = cust["session"]["access_token"]
    denied_elev = await client.post(
        "/api/v1/admin/auth/elevate",
        headers={"Authorization": f"Bearer {cust_tok}"},
        json={
            "password": USER_PASS,
            "requested_scopes": ["admin:overview:read"],
            "reason": "Unauthorized escalation attempt",
        },
    )
    assert denied_elev.status_code == 403

    # 2. Even a SUPER_ADMIN's standard tenant JWT is REJECTED on /api/v1/admin/* (403 ADMIN_ELEVATION_REQUIRED)
    base_admin_tok, _ = await _create_super_admin_session(client, db_manager)
    direct_call = await client.get(
        "/api/v1/admin/overview",
        headers={"Authorization": f"Bearer {base_admin_tok}"},
    )
    assert direct_call.status_code == 403
    assert direct_call.json()["error"]["code"] == "ADMIN_ELEVATION_REQUIRED"

    # 3. Wrong step-up password is rejected (401)
    bad_pw = await client.post(
        "/api/v1/admin/auth/elevate",
        headers={"Authorization": f"Bearer {base_admin_tok}"},
        json={
            "password": "WrongPassword!999",
            "requested_scopes": ["admin:overview:read"],
            "reason": "Testing bad step-up password",
        },
    )
    assert bad_pw.status_code == 401

    # 4. Least-privilege elevation: support-only token CAN read overview & support, CANNOT suspend or edit prompts
    narrow_tok = await _elevate_admin(
        client,
        base_token=base_admin_tok,
        scopes=["admin:overview:read", "admin:support:manage"],
        reason="Support triage shift",
    )
    assert (
        await client.get("/api/v1/admin/overview", headers=_admin_hdr(narrow_tok))
    ).status_code == 200
    assert (
        await client.get("/api/v1/admin/support/tickets", headers=_admin_hdr(narrow_tok))
    ).status_code == 200

    # Denied on emergency user suspension & AI prompt management
    denied_suspend = await client.post(
        f"/api/v1/admin/users/{cust['user']['id']}/suspend",
        headers=_admin_hdr(narrow_tok),
        json={"reason": "Out-of-scope emergency attempt"},
    )
    assert denied_suspend.status_code == 403
    assert denied_suspend.json()["error"]["code"] == "ADMIN_SCOPE_DENIED"

    denied_prompt = await client.get(
        "/api/v1/admin/prompts", headers=_admin_hdr(narrow_tok)
    )
    assert denied_prompt.status_code == 403
    assert denied_prompt.json()["error"]["code"] == "ADMIN_SCOPE_DENIED"

    # Verify denial audit logs persisted
    async with db_manager.session_factory() as session:
        denials = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.action.in_(["admin.elevation_denied", "admin.scope_denied", "admin.auth_rejected"])
                )
            )
        ).scalars().all()
        assert len(denials) >= 3

    # 5. Production config forbids shared AUTH_JWT_SECRET and ADMIN_JWT_SECRET
    shared = "shared-secret-value-at-least-32-chars-long"
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            auth_mode="jwt",
            billing_provider_mode="stripe",
            credentials_encryption_key="a-unique-production-32-byte-encryption-key",
            auth_jwt_secret=shared,
            admin_jwt_secret=shared,
        )


@pytest.mark.asyncio
async def test_admin_overview_zero_oauth_token_leakage_and_data_minimization(
    admin_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = admin_env
    base_admin_tok, _ = await _create_super_admin_session(client, db_manager)
    cust = await _register(
        client,
        email="owner@secret-clinic.example",
        password=USER_PASS,
        org_name="Secret Clinic Agency",
        tenant_type="marketing_agency",
    )
    tid = UUID(cust["tenant"]["id"])
    now = datetime.now(UTC)

    secret_access = "ENC_SECRET_OAUTH_ACCESS_TOKEN_XYZ_987"
    secret_refresh = "ENC_SECRET_OAUTH_REFRESH_TOKEN_ABC_654"
    secret_blob = "ENCRYPTED_CREDENTIAL_BLOB_DO_NOT_EXPOSE"
    secret_review_body = "PRIVATE_CUSTOMER_REVIEW_BODY_DO_NOT_EXPOSURE_12345"

    async with db_manager.session_factory() as session, session.begin():
        loc = Location(tenant_id=tid, name="Clinic Main", is_active=True)
        session.add(loc)
        await session.flush()

        integ = Integration(
            tenant_id=tid,
            provider="google_business_profile",
            oauth_purpose="google_business_profile",
            status="connected",
            external_account_id="accounts/99887766",
            credentials_encrypted=f"{secret_blob}:{secret_access}:{secret_refresh}",
            metadata_json={"internal_secret": "do-not-leak"},
            scopes=["https://www.googleapis.com/auth/business.manage"],
            last_synced_at=now,
        )
        rev = Review(
            tenant_id=tid,
            location_id=loc.id,
            external_review_id="ext-rev-priv-1",
            platform="google_business_profile",
            data_origin="google_gbp",
            rating=1,
            sentiment="negative",
            body=secret_review_body,
            published_at=now - timedelta(hours=2),
        )
        session.add_all([integ, rev])
        await session.flush()

        session.add(
            ReviewAnalysis(
                tenant_id=tid,
                review_id=rev.id,
                model_name="gemini-2.5-flash",
                suspicion_score=Decimal("0.850"),
                confidence_score=Decimal("0.900"),
                primary_category="POTENTIAL_SPAM",
                summary="Automated metadata summary",
                total_tokens=1500,
                estimated_cost_usd=Decimal("0.012500"),
            )
        )
        session.add(
            Report(
                tenant_id=tid,
                review_id=rev.id,
                location_id=loc.id,
                executive_summary="Spam dossier summary",
                suspected_policy_category="POTENTIAL_SPAM",
                status="DETECTED",
            )
        )
        session.add(
            BillingInvoice(
                tenant_id=tid,
                invoice_number="INV-P10-001",
                status="paid",
                amount_due_cents=69900,
                amount_paid_cents=69900,
            )
        )

    admin_tok = await _elevate_admin(
        client,
        base_token=base_admin_tok,
        scopes=[
            "admin:overview:read",
            "admin:users:manage",
            "admin:tenants:manage",
            "admin:integrations:manage",
            "admin:monitoring:read",
        ],
    )

    ov = await client.get("/api/v1/admin/overview", headers=_admin_hdr(admin_tok))
    assert ov.status_code == 200, ov.text
    ov_data = ov.json()
    assert ov_data["total_registered_users"] == 2
    assert ov_data["active_tenants"] == 2
    assert ov_data["agency_tenants"] == 1
    assert ov_data["connected_google_accounts"] == 1
    assert ov_data["total_connected_locations"] == 1
    assert ov_data["reviews_processed"] == 1
    assert ov_data["ai_analyses_completed"] == 1
    assert ov_data["reporting_cases"] == 1
    assert ov_data["platform_revenue_collected_usd"] == 699.0
    assert ov_data["ai_costs_usd"] > 0

    integ_resp = await client.get("/api/v1/admin/integrations", headers=_admin_hdr(admin_tok))
    assert integ_resp.status_code == 200
    assert integ_resp.json()["count"] == 1
    assert integ_resp.json()["items"][0]["credentials_redacted"] is True

    tenants_resp = await client.get("/api/v1/admin/tenants", headers=_admin_hdr(admin_tok))
    agencies_resp = await client.get("/api/v1/admin/agencies", headers=_admin_hdr(admin_tok))
    users_resp = await client.get("/api/v1/admin/users", headers=_admin_hdr(admin_tok))
    mon_resp = await client.get("/api/v1/admin/monitoring", headers=_admin_hdr(admin_tok))

    assert agencies_resp.status_code == 200
    assert agencies_resp.json()["count"] == 1

    # Strict non-leakage check across ALL admin responses
    combined_responses = (
        f"{ov.text}\n{integ_resp.text}\n{tenants_resp.text}\n"
        f"{agencies_resp.text}\n{users_resp.text}\n{mon_resp.text}"
    )
    for forbidden in (
        secret_access,
        secret_refresh,
        secret_blob,
        secret_review_body,
        "credentials_encrypted",
        "password_hash",
        "do-not-leak",
    ):
        assert forbidden not in combined_responses, f"Leaked sensitive data: {forbidden}"


@pytest.mark.asyncio
async def test_emergency_user_suspension_tenant_suspension_and_integration_disconnection(
    admin_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = admin_env
    base_admin_tok, _ = await _create_super_admin_session(client, db_manager)
    admin_tok = await _elevate_admin(
        client,
        base_token=base_admin_tok,
        scopes=[
            "admin:users:manage",
            "admin:tenants:manage",
            "admin:integrations:manage",
            "admin:emergency:act",
            "admin:audit:read",
        ],
        reason="Emergency security incident containment",
    )

    cust = await _register(
        client, email="victim@biz-emergency.example", password=USER_PASS, org_name="Emergency Biz"
    )
    cust_tok = cust["session"]["access_token"]
    cust_uid = cust["user"]["id"]
    cust_tid = cust["tenant"]["id"]

    # Seed connected integration with encrypted credentials
    async with db_manager.session_factory() as session, session.begin():
        integ = Integration(
            tenant_id=UUID(cust_tid),
            provider="google_business_profile",
            oauth_purpose="google_business_profile",
            status="connected",
            credentials_encrypted="enc-oauth-tokens-blob-to-wipe",
        )
        session.add(integ)
        await session.flush()
        integ_id = str(integ.id)

    # Customer currently works
    assert (
        await client.get("/api/v1/locations", headers={"Authorization": f"Bearer {cust_tok}"})
    ).status_code == 200

    # 1. Emergency User Suspension -> immediately invalidates customer JWT!
    susp_u = await client.post(
        f"/api/v1/admin/users/{cust_uid}/suspend",
        headers=_admin_hdr(admin_tok),
        json={"reason": "Compromised user credential containment"},
    )
    assert susp_u.status_code == 200, susp_u.text
    assert susp_u.json()["is_active"] is False
    assert susp_u.json()["revoked_sessions"] >= 1

    assert (
        await client.get("/api/v1/locations", headers={"Authorization": f"Bearer {cust_tok}"})
    ).status_code == 401

    # Reactivate user & login again
    react_u = await client.post(
        f"/api/v1/admin/users/{cust_uid}/reactivate",
        headers=_admin_hdr(admin_tok),
        json={"reason": "Customer rotated credentials"},
    )
    assert react_u.status_code == 200
    relogin = await client.post(
        "/api/v1/auth/login",
        json={"email": "victim@biz-emergency.example", "password": USER_PASS},
    )
    assert relogin.status_code == 200
    cust_tok2 = relogin.json()["session"]["access_token"]

    # 2. Emergency Tenant Suspension -> immediately revokes sessions & blocks workspace!
    susp_t = await client.post(
        f"/api/v1/admin/tenants/{cust_tid}/suspend",
        headers=_admin_hdr(admin_tok),
        json={"reason": "Abuse mitigation hold"},
    )
    assert susp_t.status_code == 200
    assert susp_t.json()["status"] == "suspended"
    assert (
        await client.get("/api/v1/locations", headers={"Authorization": f"Bearer {cust_tok2}"})
    ).status_code in {401, 403}

    # 3. Emergency Integration Disconnection -> revokes & WIPES stored OAuth credentials!
    disc = await client.post(
        f"/api/v1/admin/integrations/{integ_id}/disconnect",
        headers=_admin_hdr(admin_tok),
        json={"reason": "Emergency Google OAuth revocation per customer request"},
    )
    assert disc.status_code == 200, disc.text
    assert disc.json()["status"] == "revoked"
    assert disc.json()["credentials_wiped"] is True

    async with db_manager.session_factory() as session:
        refreshed = (
            await session.execute(
                select(Integration).where(Integration.id == UUID(integ_id))
            )
        ).scalar_one()
        assert refreshed.status == "revoked"
        assert refreshed.credentials_encrypted is None

        notifs = (
            await session.execute(
                select(Notification).where(Notification.tenant_id == UUID(cust_tid))
            )
        ).scalars().all()
        assert any("Integration Disconnected" in n.subject for n in notifs)


@pytest.mark.asyncio
async def test_ai_prompts_policy_versioning_support_limits_and_operational_alerts(
    admin_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = admin_env
    base_admin_tok, _ = await _create_super_admin_session(client, db_manager)
    admin_tok = await _elevate_admin(
        client,
        base_token=base_admin_tok,
        scopes=[
            "admin:prompts:manage",
            "admin:policies:manage",
            "admin:support:manage",
            "admin:billing:manage",
            "admin:monitoring:read",
            "admin:audit:read",
        ],
        reason="Governance, support & operational alert verification",
    )

    cust = await _register(
        client, email="owner@ops-mon.example", password=USER_PASS, org_name="Ops Monitor Co"
    )
    tid = UUID(cust["tenant"]["id"])

    # 1. AI Prompt Management: create draft -> activate (archives prior baseline)
    pr_create = await client.post(
        "/api/v1/admin/prompts",
        headers=_admin_hdr(admin_tok),
        json={
            "prompt_key": "review_intelligence",
            "version": "rg-intel-v1.2.0",
            "model_name": "gemini-2.5-flash",
            "system_prompt": "Strictly grounded classification with multilingual calibration.",
            "change_notes": "Improved Arabic & Spanish precision",
        },
    )
    assert pr_create.status_code == 201, pr_create.text
    pr_id = pr_create.json()["id"]

    pr_act = await client.post(
        f"/api/v1/admin/prompts/{pr_id}/activate",
        headers=_admin_hdr(admin_tok),
        json={"reason": "Passed Phase 4 evaluation quality gate"},
    )
    assert pr_act.status_code == 200
    assert pr_act.json()["status"] == "active"

    all_prompts = (
        await client.get("/api/v1/admin/prompts", headers=_admin_hdr(admin_tok))
    ).json()["items"]
    old_intel = next(p for p in all_prompts if p["version"] == "rg-intel-v1.1.0")
    assert old_intel["status"] == "archived"

    # 2. Policy Rule Versioning: create draft -> publish
    pol_create = await client.post(
        "/api/v1/admin/policy-versions",
        headers=_admin_hdr(admin_tok),
        json={
            "catalog_version": "google-gbp-policy-2026.2",
            "platform": "google_business_profile",
            "rule_code": "GBP_OFF_TOPIC_RANT",
            "category": "POTENTIAL_SPAM",
            "title": "Off-Topic Political or Social Commentary",
            "description": "Content unrelated to the customer's actual business experience.",
            "policy_excerpt": "Reviews must reflect direct experience with the business.",
        },
    )
    assert pol_create.status_code == 201
    pol_pub = await client.post(
        f"/api/v1/admin/policy-versions/{pol_create.json()['id']}/publish",
        headers=_admin_hdr(admin_tok),
        json={"reason": "Google 2026 Q2 policy update"},
    )
    assert pol_pub.status_code == 200
    assert pol_pub.json()["status"] == "published"

    # 3. Support Ticket creation & resolution + Usage Limits override
    tkt = await client.post(
        "/api/v1/admin/support/tickets",
        headers=_admin_hdr(admin_tok),
        json={
            "tenant_id": str(tid),
            "subject": "Location quota increase request",
            "category": "billing",
            "priority": "high",
            "summary": "Customer expanding to 5 clinics.",
        },
    )
    assert tkt.status_code == 201
    tkt_up = await client.patch(
        f"/api/v1/admin/support/tickets/{tkt.json()['id']}",
        headers=_admin_hdr(admin_tok),
        json={"status": "resolved", "resolution_summary": "Increased limit to 5 locations."},
    )
    assert tkt_up.status_code == 200
    assert tkt_up.json()["status"] == "resolved"

    lim_up = await client.patch(
        f"/api/v1/admin/tenants/{tid}/limits",
        headers=_admin_hdr(admin_tok),
        json={"custom_limits_override": {"location_limit": 5}, "reason": "Approved ticket"},
    )
    assert lim_up.status_code == 200
    assert lim_up.json()["limits"]["location_limit"] == 5

    # 4. Operational Monitoring (10 dimensions) & Automated Alert Evaluator
    now = datetime.now(UTC)
    async with db_manager.session_factory() as session, session.begin():
        loc = Location(tenant_id=tid, name="Ops Loc", is_active=True)
        session.add(loc)
        await session.flush()
        rev = Review(
            tenant_id=tid,
            location_id=loc.id,
            external_review_id="ops-rev-1",
            platform="google_business_profile",
            data_origin="google_gbp",
            rating=2,
            sentiment="negative",
            body="Test review for cost threshold",
            published_at=now,
        )
        session.add(rev)
        await session.flush()
        session.add(
            SyncRun(
                tenant_id=tid,
                location_id=loc.id,
                status="failed",
                error_message="Google API 503 upstream timeout",
                started_at=now - timedelta(minutes=10),
            )
        )
        session.add(
            Integration(
                tenant_id=tid,
                provider="google_business_profile",
                oauth_purpose="google_business_profile",
                status="reauth_required",
                credentials_encrypted=None,
            )
        )
        session.add(
            AuditLog(
                tenant_id=tid,
                action="intelligence.gemini_error",
                resource_type="review",
                outcome="failure",
            )
        )
        session.add(
            ReviewAnalysis(
                tenant_id=tid,
                review_id=rev.id,
                model_name="gemini-2.5-flash",
                suspicion_score=Decimal("0.200"),
                confidence_score=Decimal("0.800"),
                primary_category="GENUINE_NEGATIVE_FEEDBACK",
                summary="High cost synthetic analysis",
                total_tokens=90000,
                estimated_cost_usd=Decimal("2.500000"),
            )
        )

    mon = await client.get("/api/v1/admin/monitoring", headers=_admin_hdr(admin_tok))
    assert mon.status_code == 200, mon.text
    m = mon.json()
    for key in (
        "backend_health",
        "database_health",
        "redis_health",
        "background_job_status",
        "google_api_errors",
        "gemini_api_errors",
        "failed_synchronizations",
        "ai_processing_latency",
        "queue_backlog",
        "cost_monitoring",
    ):
        assert key in m
    assert m["failed_synchronizations"]["count_24h"] == 1
    assert m["google_api_errors"]["errored_integrations"] == 1
    assert m["gemini_api_errors"]["errors_24h"] == 1
    assert m["cost_monitoring"]["breached"] is True

    # Evaluate alerts opens deduplicated OperationalAlert records
    ev1 = await client.post("/api/v1/admin/alerts/evaluate", headers=_admin_hdr(admin_tok))
    assert ev1.status_code == 200
    assert ev1.json()["alerts_opened"] >= 4
    first_alert_id = ev1.json()["opened"][0]["id"]

    # Second evaluation opens zero duplicates
    ev2 = await client.post("/api/v1/admin/alerts/evaluate", headers=_admin_hdr(admin_tok))
    assert ev2.status_code == 200
    assert ev2.json()["alerts_opened"] == 0

    # Acknowledge & resolve alert
    ack = await client.patch(
        f"/api/v1/admin/alerts/{first_alert_id}",
        headers=_admin_hdr(admin_tok),
        json={"status": "acknowledged", "note": "On-call investigating"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"

    res = await client.patch(
        f"/api/v1/admin/alerts/{first_alert_id}",
        headers=_admin_hdr(admin_tok),
        json={"status": "resolved", "note": "Mitigated"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"

    # Audit log explorer returns privileged actions
    logs = await client.get(
        "/api/v1/admin/audit-logs?action_prefix=admin.", headers=_admin_hdr(admin_tok)
    )
    assert logs.status_code == 200
    actions = {item["action"] for item in logs.json()["items"]}
    assert "admin.ai_prompt_activated" in actions
    assert "admin.policy_rule_version_published" in actions
    assert "admin.operational_alert_resolved" in actions

    # Ensure OperationalAlert rows persisted cleanly
    async with db_manager.session_factory() as session:
        al_cnt = len((await session.execute(select(OperationalAlert))).scalars().all())
        assert al_cnt >= 4


@pytest.mark.asyncio
async def test_phase10_interactive_admin_preview_endpoints(
    api_client: httpx.AsyncClient,
) -> None:
    st = await api_client.get("/api/v1/dashboard/admin-preview")
    assert st.status_code == 200
    data = st.json()
    assert data["meta"]["is_demo_data"] is True
    assert data["security_posture"]["oauth_tokens_exposed"] is False
    assert data["overview"]["total_registered_users"] > 0
    assert len(data["integrations"]) >= 1
    assert all(i["credentials_redacted"] is True for i in data["integrations"])

    # Exercise live preview mutations
    tid = data["tenants"][0]["id"]
    susp = await api_client.post(
        f"/api/v1/dashboard/admin-preview/tenants/{tid}/suspension",
        json={"suspend": True, "reason": "Preview QA emergency check"},
    )
    assert susp.status_code == 200
    assert any(a["action"] == "admin.emergency_tenant_suspended" for a in susp.json()["audit_logs"])

    # Reactivate so preview stays clean
    await api_client.post(
        f"/api/v1/dashboard/admin-preview/tenants/{tid}/suspension",
        json={"suspend": False, "reason": "Preview QA restore"},
    )

    al_id = data["alerts"][0]["id"]
    al_up = await api_client.patch(
        f"/api/v1/dashboard/admin-preview/alerts/{al_id}",
        json={"status": "acknowledged"},
    )
    assert al_up.status_code == 200
