"""Phase 9 automated tests: SaaS Billing, Subscription Lifecycle, Metering, Webhooks & Security.

Verifies:
1. All 5 configurable tiers (STARTER, GROWTH, PROFESSIONAL, AGENCY, ENTERPRISE) and
   Platform Admin dynamic limit reconfiguration + Enterprise custom overrides.
2. Full subscription lifecycle: trial, plan selection, upgrade, safe downgrade guard,
   failed payment grace period, renewal recovery, and cancellation.
3. Security invariants: never trusting frontend payment_status (422), cryptographic
   HMAC-SHA256 webhook verification (401 on invalid/expired signatures), replay
   deduplication (`duplicate_ignored`), and API `Idempotency-Key` replay/conflict (409).
4. All 7 usage metering dimensions & HTTP 402 quota enforcement + tenant isolation.
5. Provider-agnostic regional payment gateway routing (Stripe vs Regional Gateway)
   and production guard forbidding `test_gateway`.
6. Interactive Phase 9 preview endpoints backing `/dashboard/billing` & `/admin/subscriptions`.
"""
from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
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
from app.db.models import BillingWebhookEvent, Notification, User
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.services.payment_provider import sign_hmac_webhook_payload
from tests.conftest import StubHealthTarget

WEBHOOK_SECRET = "phase9-test-billing-webhook-hmac-secret-32-chars"


@pytest_asyncio.fixture
async def billing_env() -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager, Settings]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase9-billing-test-jwt-secret-minimum-32-chars",
        credentials_encryption_key="phase9-billing-test-enc-key-32-chars",
        ai_provider_mode="dev_adapter",
        billing_provider_mode="test_gateway",
        billing_webhook_secret=WEBHOOK_SECRET,
        regional_gateway_webhook_secret=WEBHOOK_SECRET,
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


async def _register_owner(
    client: httpx.AsyncClient,
    *,
    email: str,
    org_name: str,
    tenant_type: str = "individual_business",
) -> dict[str, Any]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongBillingPassword!2026",
            "full_name": "Workspace Owner",
            "organization_name": org_name,
            "tenant_type": tenant_type,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_all_five_tiers_defaults_and_platform_admin_configuration(
    billing_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = billing_env

    plans_resp = await client.get("/api/v1/billing/plans")
    assert plans_resp.status_code == 200, plans_resp.text
    plans = {p["code"]: p for p in plans_resp.json()["items"]}
    assert set(plans.keys()) == {"starter", "growth", "professional", "agency", "enterprise"}

    # Exact Phase 9 tier limits
    assert plans["starter"]["limits"]["business_limit"] == 1
    assert plans["starter"]["limits"]["location_limit"] == 2
    assert plans["growth"]["limits"]["business_limit"] == 3
    assert plans["growth"]["limits"]["location_limit"] == 10
    assert plans["professional"]["limits"]["business_limit"] == 10
    assert plans["professional"]["limits"]["location_limit"] == 30
    assert plans["agency"]["limits"]["client_limit"] == 30
    assert plans["agency"]["limits"]["location_limit"] == 100
    assert plans["agency"]["white_label_enabled"] is True
    assert plans["enterprise"]["is_custom_pricing"] is True

    # Regular business owner CANNOT edit platform plan limits (403)
    owner = await _register_owner(
        client, email="owner@biz-config.example", org_name="Biz Config LLC"
    )
    owner_tok = owner["session"]["access_token"]
    denied = await client.patch(
        "/api/v1/billing/admin/plans/starter",
        headers=_auth(owner_tok),
        json={"location_limit": 99},
    )
    assert denied.status_code == 403

    # Promote a dedicated user to SUPER_ADMIN & sign in
    await _register_owner(
        client, email="superadmin@impact.example", org_name="IMPACT Ops"
    )
    async with db_manager.session_factory() as session, session.begin():
        adm_user = (
            await session.execute(
                select(User).where(User.email == "superadmin@impact.example")
            )
        ).scalar_one()
        adm_user.is_super_admin = True
    adm_login = await client.post(
        "/api/v1/auth/login",
        json={
            "email": "superadmin@impact.example",
            "password": "StrongBillingPassword!2026",
        },
    )
    assert adm_login.status_code == 200
    admin_tok = adm_login.json()["session"]["access_token"]

    # Platform Admin dynamically reconfigures STARTER location limit & syncs existing tenants
    upd = await client.patch(
        "/api/v1/billing/admin/plans/starter",
        headers=_auth(admin_tok),
        json={"location_limit": 4, "monthly_price_cents": 5900},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["limits"]["location_limit"] == 4
    assert upd.json()["monthly_price_cents"] == 5900
    assert upd.json()["synced_subscriptions"] >= 1

    # Platform Admin configures Enterprise custom limits & negotiated pricing for a tenant
    ent = await client.put(
        f"/api/v1/billing/admin/tenants/{owner['tenant']['id']}/subscription",
        headers=_auth(admin_tok),
        json={
            "plan_code": "enterprise",
            "negotiated_monthly_price_cents": 240000,
            "custom_limits_override": {
                "location_limit": 1200,
                "client_limit": 250,
                "report_generation_limit": 50000,
            },
        },
    )
    assert ent.status_code == 200, ent.text
    assert ent.json()["plan_tier"] == "enterprise"
    assert ent.json()["monthly_price_cents"] == 240000
    assert ent.json()["limits"]["location_limit"] == 1200
    assert ent.json()["limits"]["client_limit"] == 250

    # Admin overview reflects MRR & configurable catalog
    adm_ov = await client.get("/api/v1/billing/admin/overview", headers=_auth(admin_tok))
    assert adm_ov.status_code == 200
    assert len(adm_ov.json()["plans"]) == 5


@pytest.mark.asyncio
async def test_subscription_lifecycle_trial_upgrade_downgrade_cancel_renew_and_failed_payment(
    billing_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = billing_env
    owner = await _register_owner(
        client, email="founder@lifecycle.example", org_name="Lifecycle Dental"
    )
    tok = owner["session"]["access_token"]
    tid = owner["tenant"]["id"]

    # 1. Untrusted frontend attempting to spoof payment_status='paid' is REJECTED (422)
    spoof = await client.post(
        "/api/v1/billing/subscription",
        headers=_auth(tok),
        json={"plan_code": "growth", "payment_status": "paid", "status": "active"},
    )
    assert spoof.status_code == 422

    # 2. Start 14-day trial on GROWTH
    trial_resp = await client.post(
        "/api/v1/billing/subscription",
        headers={**_auth(tok), "Idempotency-Key": "trial-growth-001"},
        json={"plan_code": "growth", "billing_cycle": "monthly", "start_trial": True},
    )
    assert trial_resp.status_code == 201, trial_resp.text
    assert trial_resp.json()["subscription"]["status"] == "trialing"
    assert trial_resp.json()["subscription"]["trial_days_remaining"] >= 13
    assert trial_resp.json()["subscription"]["limits"]["location_limit"] == 10

    # 3. Select paid GROWTH checkout -> stays `incomplete`/`pending` until verified webhook!
    checkout_resp = await client.post(
        "/api/v1/billing/subscription",
        headers={**_auth(tok), "Idempotency-Key": "paid-growth-001"},
        json={"plan_code": "growth", "billing_cycle": "monthly", "start_trial": False},
    )
    assert checkout_resp.status_code == 201, checkout_resp.text
    chk_data = checkout_resp.json()
    assert chk_data["subscription"]["status"] == "incomplete"
    assert chk_data["subscription"]["payment_status"] == "pending"
    assert chk_data["checkout"]["requires_webhook_confirmation"] is True
    assert chk_data["invoice"]["status"] == "open"
    ext_sub_id = chk_data["subscription"]["external_subscription_id"]
    ext_inv_id = chk_data["invoice"]["external_invoice_id"]

    # 4. Signed HMAC webhook confirms payment -> transitions to active/paid
    wh_body = json.dumps(
        {
            "id": "evt_test_paid_001",
            "type": "invoice.paid",
            "data": {
                "tenant_id": tid,
                "external_subscription_id": ext_sub_id,
                "external_invoice_id": ext_inv_id,
                "amount_cents": 14900,
                "currency": "USD",
            },
        }
    ).encode("utf-8")
    sig = sign_hmac_webhook_payload(wh_body, WEBHOOK_SECRET)
    wh_resp = await client.post(
        "/api/v1/billing/webhooks/test_gateway",
        content=wh_body,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )
    assert wh_resp.status_code == 200, wh_resp.text
    assert wh_resp.json()["subscription"]["status"] == "active"
    assert wh_resp.json()["subscription"]["payment_status"] == "paid"
    assert wh_resp.json()["invoice"]["status"] == "paid"

    # 5. Upgrade to PROFESSIONAL (30 locations) -> prorated open invoice
    upg = await client.post(
        "/api/v1/billing/subscription/change-plan",
        headers={**_auth(tok), "Idempotency-Key": "upg-pro-001"},
        json={"target_plan_code": "professional"},
    )
    assert upg.status_code == 200, upg.text
    assert upg.json()["change_direction"] == "upgrade"
    assert upg.json()["prorated_amount_cents"] == 20000
    assert upg.json()["subscription"]["limits"]["location_limit"] == 30

    # 6. Create 3 locations -> downgrade to STARTER (limit 2) blocked with 409; GROWTH (10) succeeds
    for i in range(3):
        lr = await client.post(
            "/api/v1/locations",
            headers=_auth(tok),
            json={"name": f"Clinic Branch {i + 1}"},
        )
        assert lr.status_code == 201, lr.text

    bad_down = await client.post(
        "/api/v1/billing/subscription/change-plan",
        headers=_auth(tok),
        json={"target_plan_code": "starter"},
    )
    assert bad_down.status_code == 409
    assert bad_down.json()["error"]["code"] == "DOWNGRADE_USAGE_EXCEEDS_TARGET"

    ok_down = await client.post(
        "/api/v1/billing/subscription/change-plan",
        headers=_auth(tok),
        json={"target_plan_code": "growth"},
    )
    assert ok_down.status_code == 200
    assert ok_down.json()["change_direction"] == "downgrade"

    # 7. Failed renewal payment -> past_due + grace period + failed invoice + notification
    fail_ren = await client.post(
        "/api/v1/billing/subscription/renew",
        headers={**_auth(tok), "Idempotency-Key": "ren-fail-001"},
        json={"simulate_failure": True},
    )
    assert fail_ren.status_code == 200, fail_ren.text
    assert fail_ren.json()["renewed"] is False
    assert fail_ren.json()["subscription"]["status"] == "past_due"
    assert fail_ren.json()["subscription"]["payment_status"] == "failed"
    assert fail_ren.json()["subscription"]["failed_payment_count"] == 1
    assert fail_ren.json()["subscription"]["grace_period_ends_at"] is not None
    assert fail_ren.json()["invoice"]["status"] == "payment_failed"

    async with db_manager.session_factory() as session:
        notifs = (
            await session.execute(
                select(Notification).where(Notification.tenant_id == UUID(tid))
            )
        ).scalars().all()
        assert any("Payment Failed" in n.subject for n in notifs)

    # 8. Successful renewal recovers account -> active/paid + resets failure counter
    ok_ren = await client.post(
        "/api/v1/billing/subscription/renew",
        headers={**_auth(tok), "Idempotency-Key": "ren-ok-001"},
        json={"simulate_failure": False},
    )
    assert ok_ren.status_code == 200, ok_ren.text
    assert ok_ren.json()["renewed"] is True
    assert ok_ren.json()["subscription"]["status"] == "active"
    assert ok_ren.json()["subscription"]["failed_payment_count"] == 0

    # 9. Cancel at period end, then cancel immediately -> blocks further location creation (402)
    c_end = await client.post(
        "/api/v1/billing/subscription/cancel",
        headers=_auth(tok),
        json={"cancel_at_period_end": True, "reason": "Seasonal pause"},
    )
    assert c_end.status_code == 200
    assert c_end.json()["subscription"]["cancel_at_period_end"] is True
    assert c_end.json()["subscription"]["status"] == "active"

    c_now = await client.post(
        "/api/v1/billing/subscription/cancel",
        headers=_auth(tok),
        json={"cancel_at_period_end": False, "reason": "Closing workspace"},
    )
    assert c_now.status_code == 200
    assert c_now.json()["subscription"]["status"] == "canceled"

    blocked_loc = await client.post(
        "/api/v1/locations",
        headers=_auth(tok),
        json={"name": "Blocked After Cancel"},
    )
    assert blocked_loc.status_code == 402
    assert blocked_loc.json()["error"]["code"] == "SUBSCRIPTION_INACTIVE"


@pytest.mark.asyncio
async def test_webhook_hmac_verification_replay_dedup_and_idempotency_keys(
    billing_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, db_manager, _ = billing_env
    owner = await _register_owner(
        client, email="sec@webhooks.example", org_name="Webhook Security Inc"
    )
    tok = owner["session"]["access_token"]
    tid = owner["tenant"]["id"]

    # 1. Idempotency-Key replay returns exact cached response without duplicate invoice
    payload = {"plan_code": "growth", "billing_cycle": "monthly", "start_trial": False}
    r1 = await client.post(
        "/api/v1/billing/subscription",
        headers={**_auth(tok), "Idempotency-Key": "idem-fixed-key-1"},
        json=payload,
    )
    assert r1.status_code == 201
    assert r1.json()["idempotent_replay"] is False
    first_inv = r1.json()["invoice"]["invoice_number"]

    r2 = await client.post(
        "/api/v1/billing/subscription",
        headers={**_auth(tok), "Idempotency-Key": "idem-fixed-key-1"},
        json=payload,
    )
    assert r2.status_code == 201
    assert r2.json()["idempotent_replay"] is True
    assert r2.json()["invoice"]["invoice_number"] == first_inv

    # Same key with DIFFERENT payload -> 409 IDEMPOTENCY_KEY_CONFLICT
    r3 = await client.post(
        "/api/v1/billing/subscription",
        headers={**_auth(tok), "Idempotency-Key": "idem-fixed-key-1"},
        json={"plan_code": "agency", "billing_cycle": "annual", "start_trial": False},
    )
    assert r3.status_code == 409
    assert r3.json()["error"]["code"] == "IDEMPOTENCY_KEY_CONFLICT"

    # 2. Forged webhook signature -> 401 + durable rejected_signature audit row
    raw_evt = json.dumps(
        {
            "id": "evt_sec_dedup_01",
            "type": "invoice.paid",
            "data": {"tenant_id": tid, "amount_cents": 14900, "currency": "USD"},
        }
    ).encode("utf-8")
    forged = await client.post(
        "/api/v1/billing/webhooks/test_gateway",
        content=raw_evt,
        headers={
            "Content-Type": "application/json",
            "X-Billing-Signature": "t=1700000000,v1=deadbeef",
        },
    )
    assert forged.status_code == 401
    assert forged.json()["error"]["code"] == "INVALID_WEBHOOK_SIGNATURE"

    # Expired signature timestamp (>300s old) -> 401
    stale_sig = sign_hmac_webhook_payload(
        raw_evt, WEBHOOK_SECRET, timestamp=int(time.time()) - 900
    )
    stale = await client.post(
        "/api/v1/billing/webhooks/test_gateway",
        content=raw_evt,
        headers={"Content-Type": "application/json", "X-Billing-Signature": stale_sig},
    )
    assert stale.status_code == 401

    async with db_manager.session_factory() as session:
        rejected = (
            await session.execute(
                select(BillingWebhookEvent).where(
                    BillingWebhookEvent.processing_status == "rejected_signature"
                )
            )
        ).scalars().all()
        assert len(rejected) >= 2

    # 3. Valid signature processes ONCE; duplicate delivery is safely ignored
    good_sig = sign_hmac_webhook_payload(raw_evt, WEBHOOK_SECRET)
    ok1 = await client.post(
        "/api/v1/billing/webhooks/test_gateway",
        content=raw_evt,
        headers={"Content-Type": "application/json", "X-Billing-Signature": good_sig},
    )
    assert ok1.status_code == 200
    assert ok1.json()["status"] == "processed"

    ok2 = await client.post(
        "/api/v1/billing/webhooks/test_gateway",
        content=raw_evt,
        headers={"Content-Type": "application/json", "X-Billing-Signature": good_sig},
    )
    assert ok2.status_code == 200
    assert ok2.json()["status"] == "duplicate_ignored"


@pytest.mark.asyncio
async def test_seven_metric_usage_metering_quota_enforcement_and_tenant_isolation(
    billing_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, _, _ = billing_env
    tenant_a = await _register_owner(
        client, email="owner@meter-a.example", org_name="Meter Tenant A"
    )
    tenant_b = await _register_owner(
        client, email="owner@meter-b.example", org_name="Meter Tenant B"
    )
    tok_a = tenant_a["session"]["access_token"]
    tok_b = tenant_b["session"]["access_token"]

    # STARTER default allows 2 locations -> 3rd location blocked with 402 USAGE_LIMIT_EXCEEDED
    assert (
        await client.post(
            "/api/v1/locations", headers=_auth(tok_a), json={"name": "Loc 1"}
        )
    ).status_code == 201
    assert (
        await client.post(
            "/api/v1/locations", headers=_auth(tok_a), json={"name": "Loc 2"}
        )
    ).status_code == 201
    third = await client.post(
        "/api/v1/locations", headers=_auth(tok_a), json={"name": "Loc 3 Over Quota"}
    )
    assert third.status_code == 402
    assert third.json()["error"]["code"] == "USAGE_LIMIT_EXCEEDED"

    # Record usage across metered dimensions & verify all 7 meters on GET /api/v1/billing/usage
    for metric, qty in [
        ("reviews_synchronized", 120),
        ("ai_analyses", 15),
        ("ai_tokens", 24000),
        ("evidence_storage_mb", 5 * 1024 * 1024),
        ("report_generations", 18),
    ]:
        rec = await client.post(
            "/api/v1/billing/usage/record",
            headers=_auth(tok_a),
            json={"metric_name": metric, "quantity": qty, "enforce_quota": True},
        )
        assert rec.status_code == 201, rec.text

    # Exceeding report_generations quota (18 + 5 > 20) -> 402 USAGE_LIMIT_EXCEEDED
    over_rep = await client.post(
        "/api/v1/billing/usage/record",
        headers=_auth(tok_a),
        json={"metric_name": "report_generations", "quantity": 5, "enforce_quota": True},
    )
    assert over_rep.status_code == 402
    assert over_rep.json()["error"]["code"] == "USAGE_LIMIT_EXCEEDED"

    usage_a = (
        await client.get("/api/v1/billing/usage", headers=_auth(tok_a))
    ).json()
    expected_keys = {
        "reviews_synchronized",
        "ai_analyses",
        "ai_tokens",
        "evidence_storage_mb",
        "connected_locations",
        "active_clients",
        "report_generations",
    }
    assert set(usage_a["by_metric"].keys()) == expected_keys
    assert usage_a["by_metric"]["reviews_synchronized"]["used"] == 120
    assert usage_a["by_metric"]["connected_locations"]["used"] == 2
    assert usage_a["by_metric"]["evidence_storage_mb"]["used"] == 5.0
    assert usage_a["by_metric"]["report_generations"]["used"] == 18

    # Strict cross-tenant isolation: Tenant B sees zero of Tenant A's usage or invoices
    usage_b = (
        await client.get("/api/v1/billing/usage", headers=_auth(tok_b))
    ).json()
    assert usage_b["by_metric"]["reviews_synchronized"]["used"] == 0
    assert usage_b["by_metric"]["connected_locations"]["used"] == 0
    inv_b = (await client.get("/api/v1/billing/invoices", headers=_auth(tok_b))).json()
    assert inv_b["count"] == 0


@pytest.mark.asyncio
async def test_regional_payment_provider_abstraction_and_country_routing(
    billing_env: tuple[httpx.AsyncClient, DatabaseManager, Settings],
) -> None:
    client, _, _ = billing_env

    # US supports Stripe; PK & NG route via Regional Gateway (never assume Stripe everywhere)
    us = (await client.get("/api/v1/billing/providers?country=US")).json()
    assert us["stripe_merchant_onboarding_supported"] is True
    assert us["recommended_production_provider"] == "stripe"

    for emerging in ("PK", "NG", "KE"):
        res = (await client.get(f"/api/v1/billing/providers?country={emerging}")).json()
        assert res["stripe_merchant_onboarding_supported"] is False
        assert res["recommended_production_provider"] == "regional_gateway"

    # Full regional gateway checkout + signed webhook settlement works with identical core logic
    owner = await _register_owner(
        client, email="founder@lahore-clinic.example", org_name="Lahore Care Clinic"
    )
    tok = owner["session"]["access_token"]
    tid = owner["tenant"]["id"]

    reg_sub = await client.post(
        "/api/v1/billing/subscription",
        headers=_auth(tok),
        json={
            "plan_code": "growth",
            "billing_cycle": "monthly",
            "start_trial": False,
            "provider_override": "regional_gateway",
        },
    )
    assert reg_sub.status_code == 201, reg_sub.text
    assert reg_sub.json()["subscription"]["provider_name"] == "regional_gateway"
    assert reg_sub.json()["subscription"]["payment_status"] == "pending"

    wh_payload = json.dumps(
        {
            "event_id": "reg_evt_pk_001",
            "event": "payment.succeeded",
            "payload": {
                "tenant_id": tid,
                "external_subscription_id": reg_sub.json()["subscription"]["external_subscription_id"],
                "external_invoice_id": reg_sub.json()["invoice"]["external_invoice_id"],
                "amount_cents": 14900,
                "currency": "USD",
            },
        }
    ).encode("utf-8")
    sig = sign_hmac_webhook_payload(wh_payload, WEBHOOK_SECRET)
    wh_ok = await client.post(
        "/api/v1/billing/webhooks/regional_gateway",
        content=wh_payload,
        headers={"Content-Type": "application/json", "X-Billing-Signature": sig},
    )
    assert wh_ok.status_code == 200, wh_ok.text
    assert wh_ok.json()["subscription"]["status"] == "active"
    assert wh_ok.json()["subscription"]["payment_status"] == "paid"

    # Production config strictly forbids test_gateway
    with pytest.raises(ValidationError):
        Settings(
            app_env="production",
            auth_mode="jwt",
            credentials_encryption_key="a-real-32-byte-production-encryption-key-ok",
            billing_provider_mode="test_gateway",
        )


@pytest.mark.asyncio
async def test_phase9_interactive_billing_preview_endpoints(
    api_client: httpx.AsyncClient,
) -> None:
    st = await api_client.get("/api/v1/dashboard/billing-preview?country=PK")
    assert st.status_code == 200
    body = st.json()
    assert body["meta"]["is_demo_data"] is True
    assert len(body["plans"]) == 5
    assert len(body["usage_meters"]) == 7
    assert body["provider_routing"]["recommended_production_provider"] == "regional_gateway"

    # Switch plan -> pending until signed webhook confirms
    chg = await api_client.post(
        "/api/v1/dashboard/billing-preview/select-plan",
        json={"plan_code": "professional", "billing_cycle": "monthly", "start_trial": False},
    )
    assert chg.status_code == 200
    assert chg.json()["subscription"]["payment_status"] == "pending"

    wh = await api_client.post(
        "/api/v1/dashboard/billing-preview/webhook",
        json={"event_type": "invoice.paid"},
    )
    assert wh.status_code == 200
    assert wh.json()["subscription"]["status"] == "active"
    assert wh.json()["subscription"]["payment_status"] == "paid"

    # Admin updates STARTER plan limits live
    adm = await api_client.patch(
        "/api/v1/dashboard/billing-preview/admin/plans/starter",
        json={"location_limit": 5},
    )
    assert adm.status_code == 200
    starter_plan = next(p for p in adm.json()["plans"] if p["code"] == "starter")
    assert starter_plan["limits"]["location_limit"] == 5
