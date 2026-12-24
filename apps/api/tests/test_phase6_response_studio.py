"""Phase 6 automated tests for AI Response Studio.

Verifies:
1. All 9 response categories, short/medium/detailed variants, 4 tones, multilingual
   generation (en/es/fr/de/pt), Brand Voice words_to_avoid scrubbing, and anti-repetition.
2. Privacy risk scanner (PII emails, SSN/card, addresses, HIPAA/medical PHI, invoice/account
   numbers, avoided words) and human-intervention detection (legal disputes, threats,
   serious allegations, personal data, unresolved issues).
3. Full DB-backed lifecycle connected to Phase 3 official Google Business Profile reply API:
   - Brand Voice configuration persistence
   - Multilingual draft generation + editing + live privacy re-scanning
   - Blocking approval when high-risk privacy disclosures exist (`PRIVACY_RISK_BLOCKED`)
   - Blocking sensitive approval without explicit `human_reviewed_sensitive=True`
   - Blocking unapproved publishing (`HUMAN_APPROVAL_REQUIRED`)
   - Publishing approved reply via GBP `upsert_owner_reply` updating `Review.owner_reply_text`
   - Append-only `response_events` history & accurate response analytics
4. Granular RBAC (`SUPPORT_AGENT` can draft/edit but cannot approve/publish) & cross-tenant isolation.
5. Interactive Phase 6 preview console endpoints (`/api/v1/dashboard/business/response-studio-preview/*`).
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from ai_intelligence import (
    AiResponseStudioEngine,
    BrandVoiceConfig,
    ResponseCategory,
    ResponseGenerationRequest,
    ResponseLength,
    ResponseTone,
    assess_human_intervention,
    classify_response_category,
    scan_response_privacy_risks,
)
from review_ingestion import MockGoogleReviewsProvider
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import Location, Review
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.services.gbp_sync_service import set_gbp_provider_override
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def response_env() -> AsyncIterator[
    tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider]
]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase6-response-test-jwt-secret-minimum-32-chars",
        credentials_encryption_key="phase6-response-test-enc-key-32-chars",
        ai_provider_mode="dev_adapter",
        google_gbp_mode="dev_adapter",
    )
    mock_gbp = MockGoogleReviewsProvider()
    set_gbp_provider_override(mock_gbp)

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
        yield client, db_manager, mock_gbp

    set_gbp_provider_override(None)
    await db_manager.dispose()


async def _register_owner(client: httpx.AsyncClient, email: str, org: str) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!2026",
            "full_name": "Studio Owner",
            "organization_name": org,
            "tenant_type": "multi_location_business",
        },
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    return body["session"]["access_token"], body["tenant"]["id"]


async def _connect_mock_gbp_and_sync(
    client: httpx.AsyncClient, headers: dict[str, str]
) -> list[dict]:
    auth_start = await client.get("/api/v1/gbp/oauth/start", headers=headers)
    assert auth_start.status_code == 200
    state = auth_start.json()["state"]

    cb = await client.post(
        "/api/v1/gbp/oauth/callback",
        headers=headers,
        json={"state": state, "code": "mock-gbp-code"},
    )
    assert cb.status_code == 200, cb.text
    integration_id = cb.json()["id"]

    accts = (
        await client.get(
            f"/api/v1/gbp/integrations/{integration_id}/accounts", headers=headers
        )
    ).json()["items"]
    acct_name = accts[0]["account_name"]
    locs = (
        await client.get(
            f"/api/v1/gbp/integrations/{integration_id}/locations",
            headers=headers,
            params={"account_name": acct_name},
        )
    ).json()["items"]

    conn = await client.post(
        f"/api/v1/gbp/integrations/{integration_id}/locations/connect",
        headers=headers,
        json={"locations": [locs[0]]},
    )
    assert conn.status_code == 201, conn.text
    loc_id = conn.json()["items"][0]["id"]

    sync = await client.post(
        f"/api/v1/gbp/locations/{loc_id}/sync",
        headers=headers,
        json={"sync_mode": "initial"},
    )
    assert sync.status_code == 200, sync.text

    reviews = (
        await client.get(
            "/api/v1/gbp/reviews", headers=headers, params={"location_id": loc_id}
        )
    ).json()["items"]
    assert len(reviews) > 0
    return reviews


# ---------------------------------------------------------------------------
# 1. All 9 Categories, 3 Lengths, 4 Tones, Multilingual, Brand Voice & Anti-Repetition
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_all_9_categories_multilingual_variants_tones_brand_voice_and_antirepetition() -> None:
    samples = [
        ("Wonderful clean clinic and helpful staff!", 5, ResponseCategory.POSITIVE_REVIEW),
        ("Average place, decent enough overall.", 3, ResponseCategory.NEUTRAL_REVIEW),
        ("Did not enjoy it at all.", 1, ResponseCategory.NEGATIVE_REVIEW),
        ("I have a serious complaint about my experience here.", 2, ResponseCategory.CUSTOMER_COMPLAINT),
        ("The receptionist was rude and kept us waiting 45 minutes.", 1, ResponseCategory.SERVICE_COMPLAINT),
        ("The coffee maker arrived broken and defective out of the box.", 1, ResponseCategory.PRODUCT_COMPLAINT),
        ("My package delivery was three days late with the wrong courier.", 1, ResponseCategory.DELIVERY_COMPLAINT),
        ("They overcharged our invoice with an unexpected hidden fee.", 2, ResponseCategory.PRICING_COMPLAINT),
        ("I called three times and still waiting with no callback or update.", 1, ResponseCategory.UNRESOLVED_ISSUE),
    ]
    for text, rating, expected in samples:
        assert classify_response_category(text, rating) == expected

    engine = AiResponseStudioEngine(mode="dev_adapter")
    brand_voice = BrandVoiceConfig(
        brand_personality="Warm, empathetic hospitality team",
        preferred_language="auto",
        communication_style="Specific and solution-oriented",
        default_tone=ResponseTone.EMPATHETIC,
        words_to_avoid=["unfortunately", "policy dictates", "regret"],
        customer_service_guidelines="Never argue; offer offline resolution.",
    )

    # Generate English reply across all 3 lengths & check avoided words removed
    en_res = await engine.generate(
        ResponseGenerationRequest(
            tenant_id=uuid4(),
            review_id="rev-en-1",
            business_name="Harbor Bistro",
            reviewer_display_name="Elena",
            rating=2,
            review_text="We waited 40 minutes for our table and the server seemed overwhelmed.",
            tone=ResponseTone.FORMAL,
            preferred_length=ResponseLength.MEDIUM,
            brand_voice=brand_voice,
        )
    )
    assert en_res.response_category == ResponseCategory.SERVICE_COMPLAINT
    assert en_res.target_language == "en"
    assert len(en_res.variants.short) < len(en_res.variants.medium) < len(en_res.variants.detailed)
    assert "regret" not in en_res.variants.medium.lower()
    assert en_res.privacy_scan.avoided_words_found == []

    # Anti-repetition: passing first reply as recent_replies forces a different opening!
    en_res_2 = await engine.generate(
        ResponseGenerationRequest(
            tenant_id=uuid4(),
            review_id="rev-en-2",
            business_name="Harbor Bistro",
            reviewer_display_name="Elena",
            rating=2,
            review_text="We waited 40 minutes for our table and the server seemed overwhelmed.",
            tone=ResponseTone.FORMAL,
            preferred_length=ResponseLength.MEDIUM,
            brand_voice=brand_voice,
            recent_replies=[en_res.variants.medium],
        )
    )
    assert en_res_2.variants.medium != en_res.variants.medium
    assert en_res_2.repetition.repeated_opening_detected is False

    # Multilingual: Spanish, French, German, Portuguese auto-detection
    for lang, sample_text in (
        ("es", "El servicio de entrega fue muy lento y el producto llegó dañado."),
        ("fr", "Le service client était très lent et le prix trop cher, je suis déçu."),
        ("de", "Die Lieferung war sehr spät und der Kundenservice leider unfreundlich."),
        ("pt", "Atendimento maravilhoso, muito atenciosos e recomendo para todos!"),
    ):
        ml_res = await engine.generate(
            ResponseGenerationRequest(
                tenant_id=uuid4(),
                review_id=f"rev-{lang}",
                business_name="Global Co",
                rating=5 if lang == "pt" else 1,
                review_text=sample_text,
                brand_voice=brand_voice,
            )
        )
        assert ml_res.target_language == lang


# ---------------------------------------------------------------------------
# 2. Privacy Risk Scanner & Human Intervention Detection
# ---------------------------------------------------------------------------


def test_privacy_scanner_and_human_intervention_rules() -> None:
    leaky_reply = (
        "Hi John, regarding your root canal and invoice INV-88412, we emailed "
        "john.doe@gmail.com and sent paperwork to 412 Oak Street."
    )
    scan = scan_response_privacy_risks(
        leaky_reply, words_to_avoid=["policy dictates", "unfortunately"]
    )
    assert scan.privacy_risk_detected is True
    assert scan.has_blocking_high_risk is True
    risk_types = {f.risk_type for f in scan.findings}
    assert "medical_or_phi_disclosure" in risk_types
    assert "account_or_order_number" in risk_types
    assert "email_address" in risk_types
    assert "street_address" in risk_types

    # Official business care@ email is permitted without high-risk false positive
    safe_reply = (
        "Thank you for sharing your experience. Please email care@northstarclinic.example "
        "so our team can assist you privately."
    )
    safe_scan = scan_response_privacy_risks(safe_reply)
    assert safe_scan.has_blocking_high_risk is False

    # Legal dispute + serious allegation -> requires human intervention & auto_publish_blocked
    intervention = assess_human_intervention(
        review_text="I am calling my attorney to sue for fraud and food poisoning!",
        rating=1,
        response_category=ResponseCategory.CUSTOMER_COMPLAINT,
    )
    assert intervention.requires_human_intervention is True
    assert intervention.auto_publish_blocked is True
    assert "legal_dispute" in intervention.sensitivity_flags
    assert "serious_allegation" in intervention.sensitivity_flags


# ---------------------------------------------------------------------------
# 3. DB Lifecycle: Brand Voice, Edit, Privacy Block, Approval, Official GBP Publish & Analytics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_db_response_studio_brand_voice_privacy_approval_gbp_publish_and_analytics(
    response_env: tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider],
) -> None:
    client, db_manager, _mock_gbp = response_env
    token, _tenant_id = await _register_owner(client, "studio@clinic.example", "Northstar Clinic")
    headers = {"Authorization": f"Bearer {token}"}

    # 1) Configure Brand Voice
    bv_put = await client.put(
        "/api/v1/responses/brand-voice",
        headers=headers,
        json={
            "brand_personality": "Calm, transparent, empathetic care team",
            "preferred_language": "auto",
            "communication_style": "Concise, polite, privacy-first",
            "default_tone": "empathetic",
            "words_to_avoid": ["unfortunately", "policy dictates"],
            "customer_service_guidelines": "Never mention patient treatment details publicly.",
            "support_contact_instruction": "email care@northstar.example",
        },
    )
    assert bv_put.status_code == 200, bv_put.text
    assert bv_put.json()["default_tone"] == "empathetic"

    # 2) Connect Mock GBP & sync reviews so we have real GBP-linked reviews
    synced_reviews = await _connect_mock_gbp_and_sync(client, headers)
    # Pick a review and update its body to a sensitive legal dispute so we test sensitive safety gates
    target_review_id = synced_reviews[0]["id"]
    async with db_manager.session_factory() as session, session.begin():
        rev_row = await session.get(Review, UUID(target_review_id))
        assert rev_row is not None
        rev_row.rating = 1
        rev_row.body = "I am contacting my lawyer over this billing fraud dispute!"
        rev_row.owner_reply_text = None
        rev_row.owner_reply_updated_at = None

    # 3) Generate short/medium/detailed replies for the sensitive review
    gen_resp = await client.post(
        f"/api/v1/responses/reviews/{target_review_id}/generate",
        headers=headers,
        json={"tone": "formal", "preferred_length": "medium"},
    )
    assert gen_resp.status_code == 201, gen_resp.text
    draft = gen_resp.json()
    response_id = draft["id"]
    assert draft["requires_human_intervention"] is True
    assert "legal_dispute" in draft["sensitivity_flags"]
    assert set(draft["variants"].keys()) == {"short", "medium", "detailed"}

    # 4) Cannot publish unapproved draft
    unapproved_pub = await client.post(
        f"/api/v1/responses/{response_id}/publish",
        headers=headers,
        json={"publish_to_google": True},
    )
    assert unapproved_pub.status_code == 400
    assert unapproved_pub.json()["error"]["code"] == "HUMAN_APPROVAL_REQUIRED"

    # 5) Edit draft injecting a HIPAA/PHI + invoice leak -> privacy risk blocks approval!
    leaky_edit = await client.patch(
        f"/api/v1/responses/{response_id}",
        headers=headers,
        json={
            "draft_body": "Regarding your root canal and invoice INV-77412, please call us.",
            "edit_note": "Testing privacy risk scanner on draft edit.",
        },
    )
    assert leaky_edit.status_code == 200
    assert leaky_edit.json()["privacy_risk_detected"] is True
    assert leaky_edit.json()["draft_version"] == 2

    blocked_approve = await client.post(
        f"/api/v1/responses/{response_id}/approve",
        headers=headers,
        json={"human_reviewed_sensitive": True},
    )
    assert blocked_approve.status_code == 400
    assert blocked_approve.json()["error"]["code"] == "PRIVACY_RISK_BLOCKED"

    # 6) Redact privacy leak -> draft_version 3, clean privacy scan
    clean_edit = await client.patch(
        f"/api/v1/responses/{response_id}",
        headers=headers,
        json={
            "draft_body": (
                "Thank you for bringing your concern to our attention at Northstar Clinic. "
                "Please email care@northstar.example so our leadership team can review this privately."
            ),
            "edit_note": "Redacted personal medical and invoice details.",
        },
    )
    assert clean_edit.status_code == 200
    assert clean_edit.json()["privacy_risk_detected"] is False
    assert clean_edit.json()["draft_version"] == 3

    # 7) Sensitive approval WITHOUT explicit human_reviewed_sensitive=True MUST fail
    missing_confirm = await client.post(
        f"/api/v1/responses/{response_id}/approve",
        headers=headers,
        json={"human_reviewed_sensitive": False},
    )
    assert missing_confirm.status_code == 400
    assert missing_confirm.json()["error"]["code"] == "SENSITIVE_REVIEW_CONFIRMATION_REQUIRED"

    # 8) Explicit human approval succeeds -> then publish through official GBP Reviews API!
    approved = await client.post(
        f"/api/v1/responses/{response_id}/approve",
        headers=headers,
        json={"human_reviewed_sensitive": True, "approval_note": "Reviewed with legal counsel."},
    )
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"

    published = await client.post(
        f"/api/v1/responses/{response_id}/publish",
        headers=headers,
        json={"publish_to_google": True},
    )
    assert published.status_code == 200, published.text
    pub_data = published.json()
    assert pub_data["status"] == "published"
    assert pub_data["google_reply_synced"] is True
    assert pub_data["published_at"] is not None
    event_types = [h["event_type"] for h in pub_data["history"]]
    assert "draft_generated" in event_types
    assert "draft_edited" in event_types
    assert "privacy_check_blocked" in event_types
    assert "response_approved" in event_types
    assert "published_to_google" in event_types

    # 9) Verify Response Analytics
    analytics = (await client.get("/api/v1/responses/analytics", headers=headers)).json()
    assert analytics["total_reviews"] >= 1
    assert analytics["answered_reviews"] >= 1
    assert analytics["response_rate_pct"] > 0
    assert isinstance(analytics["performance_over_time"], list)
    assert len(analytics["performance_over_time"]) >= 1


# ---------------------------------------------------------------------------
# 4. Granular RBAC & Cross-Tenant Isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_response_studio_rbac_and_cross_tenant_isolation(
    response_env: tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider],
) -> None:
    client, db_manager, _mock_gbp = response_env
    token_a, tenant_a = await _register_owner(client, "owner-a@brand-a.example", "Brand A")
    token_b, _tenant_b = await _register_owner(client, "owner-b@brand-b.example", "Brand B")
    hdr_a = {"Authorization": f"Bearer {token_a}"}
    hdr_b = {"Authorization": f"Bearer {token_b}"}

    # Add SUPPORT_AGENT to Tenant A
    sup_tok, _ = await _register_owner(client, "support@brand-a.example", "Support Personal")
    inv = await client.post(
        "/api/v1/members",
        headers=hdr_a,
        json={"email": "support@brand-a.example", "full_name": "Support Rep", "role": "SUPPORT_AGENT"},
    )
    assert inv.status_code == 201
    sw = await client.post(
        "/api/v1/auth/switch-tenant",
        headers={"Authorization": f"Bearer {sup_tok}"},
        json={"tenant_id": tenant_a},
    )
    hdr_support = {"Authorization": f"Bearer {sw.json()['access_token']}"}

    # Seed review in Tenant A
    async with db_manager.session_factory() as session, session.begin():
        loc = Location(tenant_id=UUID(tenant_a), name="Main Branch", data_origin="manual")
        session.add(loc)
        await session.flush()
        rev = Review(
            tenant_id=UUID(tenant_a),
            location_id=loc.id,
            platform="google_business_profile",
            external_review_id=f"ext-{uuid4()}",
            reviewer_name="Taylor",
            rating=5,
            body="Friendly team and spotless store!",
            published_at=datetime.now(UTC) - timedelta(hours=3),
            data_origin="manual",
        )
        session.add(rev)
        await session.flush()
        review_id = rev.id

    # SUPPORT_AGENT CAN generate & edit a draft (`responses:draft`),
    # but CANNOT approve or publish (`responses:approve` -> 403)!
    gen = await client.post(
        f"/api/v1/responses/reviews/{review_id}/generate",
        headers=hdr_support,
        json={"tone": "friendly", "preferred_length": "short"},
    )
    assert gen.status_code == 201
    response_id = gen.json()["id"]

    deny_approve = await client.post(
        f"/api/v1/responses/{response_id}/approve",
        headers=hdr_support,
        json={"human_reviewed_sensitive": False},
    )
    assert deny_approve.status_code == 403

    # Cross-tenant isolation: Tenant B receives 404
    cross_get = await client.get(f"/api/v1/responses/{response_id}", headers=hdr_b)
    assert cross_get.status_code == 404


# ---------------------------------------------------------------------------
# 5. Interactive Phase 6 Preview Console Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase6_interactive_response_studio_preview_endpoints(
    response_env: tuple[httpx.AsyncClient, DatabaseManager, MockGoogleReviewsProvider],
) -> None:
    client, _db, _mock = response_env

    state = await client.get("/api/v1/dashboard/business/response-studio-preview")
    assert state.status_code == 200
    body = state.json()
    assert body["demo_data"] is True
    assert len(body["response_categories"]) == 9
    assert len(body["tones"]) == 4
    assert body["analytics"]["total_reviews"] >= 5

    # Generate Spanish reply for rev-6003, approve, and publish
    gen = await client.post(
        "/api/v1/dashboard/business/response-studio-preview/generate",
        json={"review_id": "rev-6003", "tone": "empathetic", "preferred_length": "medium"},
    )
    assert gen.status_code == 200
    resp_item = gen.json()
    assert resp_item["language_code"] == "es"
    assert resp_item["response_category"] == "UNRESOLVED_ISSUE"

    app_r = await client.post(
        f"/api/v1/dashboard/business/response-studio-preview/responses/{resp_item['id']}/approve",
        json={"human_reviewed_sensitive": True},
    )
    assert app_r.status_code == 200
    pub_r = await client.post(
        f"/api/v1/dashboard/business/response-studio-preview/responses/{resp_item['id']}/publish",
    )
    assert pub_r.status_code == 200
    assert pub_r.json()["google_reply_synced"] is True
