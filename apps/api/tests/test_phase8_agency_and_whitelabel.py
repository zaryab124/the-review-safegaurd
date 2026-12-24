"""Phase 8 automated tests: Agency Management, Client Sovereignty, Permissions, White-Label & Isolation.

Verifies:
1. Agency registration, workspace overview, multi-location client creation & usage monitoring.
2. Agency Owner vs Agency Manager client-level scope enforcement across clients, locations & analytics.
3. Client invitations & sovereign Client-Owner Google Access Grants (agency cannot exceed or self-grant).
4. Strict cross-agency tenant isolation (404 across clients, grants, locations, analytics & 409 custom domain).
5. White-label plan gating (403 on starter), XSS/FQDN validation (422), public login branding,
   white-labeled PDF/CSV exports, and white-labeled scheduled email notifications.
6. Interactive Phase 8 agency preview endpoints & branded sample PDF download.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import hash_password
from app.db.base import Base
from app.db.models import AuditLog, Notification, Review, User
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def agency_env() -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase8-agency-whitelabel-jwt-secret-minimum-32-chars",
        credentials_encryption_key="phase8-agency-whitelabel-enc-key-32-chars",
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

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, db_manager

    await db_manager.dispose()


async def _register_agency(
    client: httpx.AsyncClient,
    *,
    email: str,
    agency_name: str,
    plan_tier: str = "agency",
) -> dict[str, Any]:
    resp = await client.post(
        "/api/v1/agency/register",
        json={
            "email": email,
            "password": "StrongAgencyPassword!2026",
            "full_name": "Agency Founder",
            "agency_name": agency_name,
            "plan_tier": plan_tier,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_agency_registration_workspace_clients_locations_and_usage(
    agency_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, _ = agency_env
    reg = await _register_agency(
        client,
        email="owner@northstar-agency.example",
        agency_name="Northstar Digital Agency",
        plan_tier="agency",
    )
    token = reg["session"]["access_token"]
    assert reg["subscription"]["plan_tier"] == "agency"
    assert reg["subscription"]["white_label_enabled"] is True
    assert reg["subscription"]["client_limit"] == 30

    # Create two managed clients
    c1_resp = await client.post(
        "/api/v1/agency/clients",
        headers=_auth(token),
        json={
            "name": "Summit Dental Group",
            "industry": "Healthcare",
            "contact_email": "owner@summitdental.example",
        },
    )
    assert c1_resp.status_code == 201, c1_resp.text
    c1_id = c1_resp.json()["id"]

    c2_resp = await client.post(
        "/api/v1/agency/clients",
        headers=_auth(token),
        json={"name": "Harbor Coffee Roasters", "industry": "Food & Beverage"},
    )
    assert c2_resp.status_code == 201, c2_resp.text

    # Add multiple locations under Client 1
    for loc_name, city in [("Summit Downtown", "Austin"), ("Summit Westlake", "Austin")]:
        loc_resp = await client.post(
            f"/api/v1/agency/clients/{c1_id}/locations",
            headers=_auth(token),
            json={"name": loc_name, "city": city, "region": "TX", "country_code": "US"},
        )
        assert loc_resp.status_code == 201, loc_resp.text

    # Verify workspace overview & agency usage monitoring
    ws = await client.get("/api/v1/agency/workspace", headers=_auth(token))
    assert ws.status_code == 200, ws.text
    ws_data = ws.json()
    assert ws_data["agency"]["name"] == "Northstar Digital Agency"
    assert len(ws_data["clients"]) == 2

    usage = await client.get("/api/v1/agency/usage", headers=_auth(token))
    assert usage.status_code == 200, usage.text
    u_data = usage.json()
    assert u_data["clients_used"] == 2
    assert u_data["locations_used"] == 2
    assert u_data["seats_used"] == 1
    assert u_data["white_label_enabled"] is True
    summit_usage = next(
        p for p in u_data["per_client_usage"] if p["client_id"] == c1_id
    )
    assert summit_usage["locations_used"] == 2


@pytest.mark.asyncio
async def test_agency_manager_client_level_permissions_and_isolation(
    agency_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = agency_env
    reg = await _register_agency(
        client,
        email="owner@scope-agency.example",
        agency_name="Scope Control Agency",
    )
    owner_token = reg["session"]["access_token"]
    tenant_id = UUID(reg["tenant"]["id"])

    # Owner creates Client 1 & Client 2 and 1 location + 1 review each
    c1 = (
        await client.post(
            "/api/v1/agency/clients",
            headers=_auth(owner_token),
            json={"name": "Assigned Client Alpha", "industry": "Retail"},
        )
    ).json()
    c2 = (
        await client.post(
            "/api/v1/agency/clients",
            headers=_auth(owner_token),
            json={"name": "Restricted Client Beta", "industry": "Healthcare"},
        )
    ).json()
    loc1 = (
        await client.post(
            f"/api/v1/agency/clients/{c1['id']}/locations",
            headers=_auth(owner_token),
            json={"name": "Alpha Main", "city": "Denver"},
        )
    ).json()
    loc2 = (
        await client.post(
            f"/api/v1/agency/clients/{c2['id']}/locations",
            headers=_auth(owner_token),
            json={"name": "Beta Main", "city": "Miami"},
        )
    ).json()

    now = datetime.now(UTC)
    async with db_manager.session_factory() as session, session.begin():
        session.add_all(
            [
                Review(
                    tenant_id=tenant_id,
                    client_id=UUID(c1["id"]),
                    location_id=UUID(loc1["id"]),
                    external_review_id="rev-alpha-1",
                    platform="google_business_profile",
                    data_origin="google_gbp",
                    rating=5,
                    sentiment="positive",
                    body="Great service at Alpha!",
                    published_at=now - timedelta(days=2),
                ),
                Review(
                    tenant_id=tenant_id,
                    client_id=UUID(c2["id"]),
                    location_id=UUID(loc2["id"]),
                    external_review_id="rev-beta-1",
                    platform="google_business_profile",
                    data_origin="google_gbp",
                    rating=2,
                    sentiment="negative",
                    body="Slow delivery at Beta.",
                    published_at=now - timedelta(days=2),
                ),
            ]
        )

    # Owner invites an AGENCY_MANAGER
    invite_mgr = await client.post(
        "/api/v1/members",
        headers=_auth(owner_token),
        json={
            "email": "manager@scope-agency.example",
            "full_name": "Jordan Manager",
            "role": "AGENCY_MANAGER",
        },
    )
    assert invite_mgr.status_code == 201, invite_mgr.text
    member_id = invite_mgr.json()["id"]

    # Set password + activate invited manager so they can sign in
    async with db_manager.session_factory() as session, session.begin():
        mgr_user = (
            await session.execute(
                select(User).where(User.email == "manager@scope-agency.example")
            )
        ).scalar_one()
        mgr_user.password_hash = hash_password("ManagerPass!2026")
        mgr_user.email_verified = True
    activate_resp = await client.patch(
        f"/api/v1/members/{member_id}",
        headers=_auth(owner_token),
        json={"status": "active"},
    )
    assert activate_resp.status_code == 200, activate_resp.text

    # Assign ONLY Client 1 to the Agency Manager
    assign_resp = await client.patch(
        f"/api/v1/agency/team/{member_id}/assignments",
        headers=_auth(owner_token),
        json={"client_scope_ids": [c1["id"]]},
    )
    assert assign_resp.status_code == 200, assign_resp.text
    assert assign_resp.json()["client_scope_ids"] == [c1["id"]]

    # Login as Agency Manager
    login_resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "manager@scope-agency.example", "password": "ManagerPass!2026"},
    )
    assert login_resp.status_code == 200, login_resp.text
    mgr_token = login_resp.json()["session"]["access_token"]

    # Manager lists clients -> ONLY Client 1 visible on both /agency/clients and /clients
    mgr_list = await client.get("/api/v1/agency/clients", headers=_auth(mgr_token))
    assert mgr_list.status_code == 200
    assert [item["id"] for item in mgr_list.json()["items"]] == [c1["id"]]

    mgr_clients_v1 = await client.get("/api/v1/clients", headers=_auth(mgr_token))
    assert mgr_clients_v1.status_code == 200
    assert [item["id"] for item in mgr_clients_v1.json()["items"]] == [c1["id"]]

    # Manager CAN access assigned Client 1, add location, and read Client 1 analytics
    assert (
        await client.get(f"/api/v1/agency/clients/{c1['id']}", headers=_auth(mgr_token))
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/agency/clients/{c1['id']}/locations",
            headers=_auth(mgr_token),
            json={"name": "Alpha North", "city": "Boulder"},
        )
    ).status_code == 201
    c1_an = await client.get(
        f"/api/v1/analytics/agency/clients/{c1['id']}", headers=_auth(mgr_token)
    )
    assert c1_an.status_code == 200
    assert c1_an.json()["dashboard"]["total_review_count"] == 1

    # Manager CANNOT access unassigned Client 2 (403 Forbidden everywhere)
    assert (
        await client.get(f"/api/v1/agency/clients/{c2['id']}", headers=_auth(mgr_token))
    ).status_code == 403
    assert (
        await client.get(f"/api/v1/clients/{c2['id']}", headers=_auth(mgr_token))
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/agency/clients/{c2['id']}/locations",
            headers=_auth(mgr_token),
            json={"name": "Unauthorized Branch"},
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/analytics/agency/clients/{c2['id']}", headers=_auth(mgr_token)
        )
    ).status_code == 403
    assert (
        await client.get(
            f"/api/v1/analytics/export?format=csv&client_id={c2['id']}",
            headers=_auth(mgr_token),
        )
    ).status_code == 403

    # Consolidated agency analytics for manager only exposes assigned Client 1 data
    mgr_cons = await client.get("/api/v1/analytics/agency", headers=_auth(mgr_token))
    assert mgr_cons.status_code == 200
    assert mgr_cons.json()["dashboard"]["total_review_count"] == 1
    assert [c["id"] for c in mgr_cons.json()["available_clients"]] == [c1["id"]]

    # Agency Owner still retains full access to BOTH clients
    owner_list = await client.get("/api/v1/agency/clients", headers=_auth(owner_token))
    assert owner_list.status_code == 200
    assert {item["id"] for item in owner_list.json()["items"]} == {c1["id"], c2["id"]}


@pytest.mark.asyncio
async def test_client_invitation_and_sovereign_google_access_boundary(
    agency_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = agency_env
    reg = await _register_agency(
        client,
        email="owner@sovereign-agency.example",
        agency_name="Sovereign Guard Agency",
    )
    agency_token = reg["session"]["access_token"]

    c_resp = await client.post(
        "/api/v1/agency/clients",
        headers=_auth(agency_token),
        json={"name": "Evergreen Orthopedics", "industry": "Healthcare"},
    )
    assert c_resp.status_code == 201
    client_id = c_resp.json()["id"]

    # Before client owner accepts, agency has ZERO Google account access
    pre_check = await client.post(
        f"/api/v1/agency/clients/{client_id}/google-access-check",
        headers=_auth(agency_token),
        json={"required_capability": "read_reviews"},
    )
    assert pre_check.status_code == 403
    assert pre_check.json()["error"]["code"] == "CLIENT_GOOGLE_ACCESS_DENIED"

    # Agency invites client owner
    inv_resp = await client.post(
        f"/api/v1/agency/clients/{client_id}/invitations",
        headers=_auth(agency_token),
        json={
            "invited_email": "dr.patel@evergreen-ortho.example",
            "invited_role": "BUSINESS_OWNER",
            "requested_google_scopes": ["read_reviews", "ai_analysis", "draft_responses"],
        },
    )
    assert inv_resp.status_code == 201, inv_resp.text
    invite_token = inv_resp.json()["dev_invite_token"]

    # Client owner accepts invitation with least-privilege Google defaults
    accept_resp = await client.post(
        "/api/v1/agency/invitations/accept",
        json={
            "invite_token": invite_token,
            "full_name": "Dr. Priya Patel",
            "password": "ClientOwnerStrong!2026",
            "allow_read_reviews": True,
            "allow_ai_analysis": True,
            "allow_draft_responses": True,
            "allow_publish_google_replies": False,
            "allow_manage_google_integrations": False,
            "allow_export_reports": True,
        },
    )
    assert accept_resp.status_code == 201, accept_resp.text
    accept_data = accept_resp.json()
    grant_id = accept_data["access_grant"]["id"]
    client_owner_token = accept_data["session"]["access_token"]

    # Agency CAN use granted capability (`read_reviews`)
    ok_check = await client.post(
        f"/api/v1/agency/clients/{client_id}/google-access-check",
        headers=_auth(agency_token),
        json={"required_capability": "read_reviews"},
    )
    assert ok_check.status_code == 200
    assert ok_check.json()["authorized"] is True

    # Agency CANNOT exceed granted Google permissions (`publish_google_replies` or `manage_google_integrations`)
    for forbidden_cap in ("publish_google_replies", "manage_google_integrations"):
        denied = await client.post(
            f"/api/v1/agency/clients/{client_id}/google-access-check",
            headers=_auth(agency_token),
            json={"required_capability": forbidden_cap},
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "CLIENT_GOOGLE_ACCESS_DENIED"

    # Agency CANNOT self-grant permissions on client's access grant (403 CLIENT_OWNER_CONSENT_REQUIRED)
    tamper = await client.put(
        f"/api/v1/agency/client-access/{grant_id}",
        headers=_auth(agency_token),
        json={"allow_publish_google_replies": True, "allow_manage_google_integrations": True},
    )
    assert tamper.status_code == 403
    assert tamper.json()["error"]["code"] == "CLIENT_OWNER_CONSENT_REQUIRED"

    # Verify tamper attempt was durably logged in AuditLog
    async with db_manager.session_factory() as session:
        tamper_logs = (
            await session.execute(
                select(AuditLog).where(
                    AuditLog.action == "client.access_grant_tamper_blocked"
                )
            )
        ).scalars().all()
        assert len(tamper_logs) >= 1

    # Sovereign Client Owner explicitly grants `allow_publish_google_replies=True`
    grant_up = await client.put(
        f"/api/v1/agency/client-access/{grant_id}",
        headers=_auth(client_owner_token),
        json={"allow_publish_google_replies": True},
    )
    assert grant_up.status_code == 200, grant_up.text
    assert grant_up.json()["allow_publish_google_replies"] is True

    # Now agency can publish Google replies, while manage_google_integrations remains blocked
    assert (
        await client.post(
            f"/api/v1/agency/clients/{client_id}/google-access-check",
            headers=_auth(agency_token),
            json={"required_capability": "publish_google_replies"},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/v1/agency/clients/{client_id}/google-access-check",
            headers=_auth(agency_token),
            json={"required_capability": "manage_google_integrations"},
        )
    ).status_code == 403

    # Sovereign Client Owner revokes ALL agency access -> immediate total cutoff
    revoke_resp = await client.put(
        f"/api/v1/agency/client-access/{grant_id}",
        headers=_auth(client_owner_token),
        json={"is_revoked": True},
    )
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["is_revoked"] is True
    assert revoke_resp.json()["allow_publish_google_replies"] is False

    for cap in ("read_reviews", "publish_google_replies"):
        cut = await client.post(
            f"/api/v1/agency/clients/{client_id}/google-access-check",
            headers=_auth(agency_token),
            json={"required_capability": cap},
        )
        assert cut.status_code == 403
        assert cut.json()["error"]["code"] == "CLIENT_GOOGLE_ACCESS_DENIED"


@pytest.mark.asyncio
async def test_cross_agency_tenant_isolation(
    agency_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, _ = agency_env
    agency_a = await _register_agency(
        client, email="owner@agency-alpha.example", agency_name="Agency Alpha"
    )
    agency_b = await _register_agency(
        client, email="owner@agency-beta.example", agency_name="Agency Beta"
    )
    tok_a = agency_a["session"]["access_token"]
    tok_b = agency_b["session"]["access_token"]

    # Agency A creates client, invitation, and accepts to produce a grant
    a_cli = (
        await client.post(
            "/api/v1/agency/clients",
            headers=_auth(tok_a),
            json={"name": "Alpha Secret Client", "industry": "Legal"},
        )
    ).json()
    a_cli_id = a_cli["id"]

    inv = (
        await client.post(
            f"/api/v1/agency/clients/{a_cli_id}/invitations",
            headers=_auth(tok_a),
            json={"invited_email": "ceo@alphasecret.example"},
        )
    ).json()
    accepted = (
        await client.post(
            "/api/v1/agency/invitations/accept",
            json={
                "invite_token": inv["dev_invite_token"],
                "full_name": "Alpha Client CEO",
                "password": "AlphaClientPass!2026",
            },
        )
    ).json()
    a_grant_id = accepted["access_grant"]["id"]

    # Agency B cannot read, modify, add location, invite, check Google access, or run analytics on Agency A's client
    assert (
        await client.get(f"/api/v1/agency/clients/{a_cli_id}", headers=_auth(tok_b))
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/agency/clients/{a_cli_id}/locations",
            headers=_auth(tok_b),
            json={"name": "Injected Location"},
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/agency/clients/{a_cli_id}/invitations",
            headers=_auth(tok_b),
            json={"invited_email": "attacker@evil.example"},
        )
    ).status_code == 404
    assert (
        await client.get(
            f"/api/v1/agency/clients/{a_cli_id}/access-grant", headers=_auth(tok_b)
        )
    ).status_code == 404
    assert (
        await client.put(
            f"/api/v1/agency/client-access/{a_grant_id}",
            headers=_auth(tok_b),
            json={"allow_manage_google_integrations": True},
        )
    ).status_code == 404
    assert (
        await client.get(
            f"/api/v1/analytics/agency/clients/{a_cli_id}", headers=_auth(tok_b)
        )
    ).status_code == 404

    # Agency B's client listing & usage show zero of Agency A's clients
    b_list = await client.get("/api/v1/agency/clients", headers=_auth(tok_b))
    assert b_list.status_code == 200
    assert b_list.json()["count"] == 0

    # Custom domain hijacking prevention across agencies (409 CUSTOM_DOMAIN_IN_USE)
    wl_payload = {
        "brand_name": "Alpha Cloud",
        "primary_color_hex": "#1D4ED8",
        "secondary_color_hex": "#0F172A",
        "custom_domain": {"hostname": "portal.alpha-agency.example"},
    }
    assert (
        await client.put(
            "/api/v1/agency/white-label", headers=_auth(tok_a), json=wl_payload
        )
    ).status_code == 200

    hijack = await client.put(
        "/api/v1/agency/white-label",
        headers=_auth(tok_b),
        json={**wl_payload, "brand_name": "Beta Hijack"},
    )
    assert hijack.status_code == 409
    assert hijack.json()["error"]["code"] == "CUSTOM_DOMAIN_IN_USE"


@pytest.mark.asyncio
async def test_whitelabel_plan_gating_validation_public_login_and_branded_exports(
    agency_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = agency_env

    # 1. Starter-plan agency is NOT eligible for white-label customization
    starter = await _register_agency(
        client,
        email="owner@starter-agency.example",
        agency_name="Starter Shop",
        plan_tier="starter",
    )
    starter_tok = starter["session"]["access_token"]
    blocked_wl = await client.put(
        "/api/v1/agency/white-label",
        headers=_auth(starter_tok),
        json={"brand_name": "Unauthorized Brand"},
    )
    assert blocked_wl.status_code == 403
    assert blocked_wl.json()["error"]["code"] == "WHITE_LABEL_PLAN_REQUIRED"

    # 2. Eligible Agency plan validates unsafe XSS logo URLs & localhost domains
    pro = await _register_agency(
        client,
        email="owner@vanguard-agency.example",
        agency_name="Vanguard Reputation",
        plan_tier="agency_pro",
    )
    pro_tok = pro["session"]["access_token"]
    pro_slug = pro["tenant"]["slug"]

    bad_logo = await client.put(
        "/api/v1/agency/white-label",
        headers=_auth(pro_tok),
        json={"brand_name": "Vanguard", "logo_url": "javascript:alert(1)"},
    )
    assert bad_logo.status_code == 422

    bad_host = await client.put(
        "/api/v1/agency/white-label",
        headers=_auth(pro_tok),
        json={
            "brand_name": "Vanguard",
            "custom_domain": {"hostname": "localhost"},
        },
    )
    assert bad_host.status_code == 422

    # 3. Save complete valid white-label branding
    saved_resp = await client.put(
        "/api/v1/agency/white-label",
        headers=_auth(pro_tok),
        json={
            "brand_name": "Vanguard Reputation Cloud",
            "logo_url": "https://cdn.vanguard.example/logo.svg",
            "primary_color_hex": "#0F766E",
            "secondary_color_hex": "#0F172A",
            "login_branding": {
                "headline": "Welcome to Vanguard Client Portal",
                "subheadline": "Verified review analytics by Vanguard.",
                "background_accent_hex": "#0F172A",
                "hide_powered_by": True,
            },
            "report_branding": {
                "header_title": "Vanguard Executive Intelligence Brief",
                "footer_text": "Confidential — Vanguard Reputation Cloud.",
                "show_agency_logo": True,
                "hide_reviewguard_attribution": True,
            },
            "email_branding": {
                "sender_name": "Vanguard Insights Desk",
                "reply_to_email": "desk@vanguard.example",
                "header_bg_hex": "#0F766E",
                "footer_signature": "Sent by Vanguard Reputation Cloud.",
            },
            "custom_domain": {"hostname": "portal.vanguard-rep.example"},
        },
    )
    assert saved_resp.status_code == 200, saved_resp.text
    wl = saved_resp.json()["settings"]
    assert wl["custom_domain"]["verification_status"] == "pending_dns"
    assert wl["custom_domain"]["dns_txt_record"].startswith("reviewguard-verify=")

    # 4. Public login branding resolves by BOTH agency_slug and custom domain
    by_slug = await client.get(f"/api/v1/agency/branding/public?agency_slug={pro_slug}")
    assert by_slug.status_code == 200
    assert by_slug.json()["white_labeled"] is True
    assert by_slug.json()["brand_name"] == "Vanguard Reputation Cloud"
    assert by_slug.json()["login_branding"]["hide_powered_by"] is True

    by_dom = await client.get(
        "/api/v1/agency/branding/public?domain=portal.vanguard-rep.example"
    )
    assert by_dom.status_code == 200
    assert by_dom.json()["white_labeled"] is True
    assert by_dom.json()["primary_color_hex"] == "#0F766E"

    # 5. Exported CSV & PDF apply custom white-label header/footer & hide platform attribution
    csv_resp = await client.get(
        "/api/v1/analytics/export?format=csv", headers=_auth(pro_tok)
    )
    assert csv_resp.status_code == 200
    assert "vanguard-reputation-cloud-analytics" in csv_resp.headers["content-disposition"]
    csv_text = csv_resp.content.decode("utf-8")
    assert "Vanguard Executive Intelligence Brief" in csv_text
    assert "Vanguard Reputation Cloud" in csv_text

    pdf_resp = await client.get(
        "/api/v1/analytics/export?format=pdf", headers=_auth(pro_tok)
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF-1.4")
    assert b"Vanguard Executive Intelligence Brief" in pdf_resp.content
    assert b"IMPACT Enterprise" not in pdf_resp.content

    # 6. Scheduled summary email uses custom email_branding
    sched = await client.post(
        "/api/v1/analytics/schedules",
        headers=_auth(pro_tok),
        json={
            "name": "Weekly Client Digest",
            "cadence": "weekly",
            "export_format": "pdf",
            "recipients": ["cmo@client.example"],
        },
    )
    assert sched.status_code == 201, sched.text
    run_now = await client.post(
        f"/api/v1/analytics/schedules/{sched.json()['id']}/run-now",
        headers=_auth(pro_tok),
    )
    assert run_now.status_code == 200, run_now.text
    async with db_manager.session_factory() as session:
        notif = (
            await session.execute(
                select(Notification).where(Notification.recipient == "cmo@client.example")
            )
        ).scalar_one()
        assert notif.subject.startswith("[Vanguard Insights Desk]")
        assert "Sent by Vanguard Reputation Cloud." in notif.body
        assert notif.metadata_json.get("reply_to_email") == "desk@vanguard.example"


@pytest.mark.asyncio
async def test_phase8_interactive_agency_preview_endpoints(
    api_client: httpx.AsyncClient,
) -> None:
    ws = await api_client.get("/api/v1/dashboard/agency-preview")
    assert ws.status_code == 200
    ws_json = ws.json()
    assert ws_json["meta"]["is_demo_data"] is True
    assert ws_json["usage"]["clients_used"] >= 3
    assert ws_json["white_label"]["white_label_eligible"] is True

    # Create client & add location in preview
    created = await api_client.post(
        "/api/v1/dashboard/agency-preview/clients",
        json={"name": "Preview Test Brand", "industry": "Fitness"},
    )
    assert created.status_code == 200
    cid = created.json()["id"]

    loc = await api_client.post(
        f"/api/v1/dashboard/agency-preview/clients/{cid}/locations",
        json={"name": "Downtown Studio", "city": "Austin", "region": "TX"},
    )
    assert loc.status_code == 200

    # Simulate client owner consent toggle
    consent = await api_client.put(
        f"/api/v1/dashboard/agency-preview/clients/{cid}/owner-consent",
        json={"allow_publish_google_replies": True},
    )
    assert consent.status_code == 200
    assert consent.json()["allow_publish_google_replies"] is True

    # Update team member client-level scope
    mgr = next(m for m in ws_json["team"] if m["role"] == "AGENCY_MANAGER")
    mem_up = await api_client.patch(
        f"/api/v1/dashboard/agency-preview/team/{mgr['id']}",
        json={"client_scope_ids": [cid]},
    )
    assert mem_up.status_code == 200
    assert mem_up.json()["client_scope_ids"] == [cid]

    # Public login branding & real white-labeled PDF download
    pub = await api_client.get(
        "/api/v1/dashboard/agency-preview/public-branding?slug=apex-reputation-partners"
    )
    assert pub.status_code == 200
    assert pub.json()["white_labeled"] is True

    pdf = await api_client.get(
        "/api/v1/dashboard/agency-preview/white-label/sample-pdf"
    )
    assert pdf.status_code == 200
    assert pdf.content.startswith(b"%PDF-1.4")
