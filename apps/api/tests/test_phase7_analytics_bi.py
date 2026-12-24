"""Phase 7 automated tests for Review Analytics, Business Intelligence, Exports & Schedules.

Verifies:
1. All 10 dashboard analytics metrics + review growth comparison across date windows.
2. Advanced analytics: frequently mentioned complaints, product vs service feedback
   extraction, customer satisfaction trends, emerging complaint detection, review
   similarity clusters, and sudden review-volume anomaly detection.
3. Grounded AI insights strictly backed by real tenant review IDs & zero hallucinated
   insights for empty tenants.
4. Agency analytics: multi-client comparison, multi-location comparison, client-specific
   reports, real CSV & valid `%PDF-1.4` PDF exports, and scheduled summary CRUD + run-now.
5. Strict tenant isolation across analytics, client/location filters, exports, and schedules.
6. Interactive Phase 7 preview & CSV/PDF export endpoints powering `/dashboard/analytics`
   and `/agency/reports`.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import Client, Location, Notification, Review, ReviewAnalysis
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def analytics_env() -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase7-analytics-test-jwt-secret-minimum-32-chars",
        credentials_encryption_key="phase7-analytics-test-enc-key-32-chars",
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


async def _register_agency_owner(
    client: httpx.AsyncClient, email: str, org: str
) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!2026",
            "full_name": "Agency Director",
            "organization_name": org,
            "tenant_type": "marketing_agency",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["session"]["access_token"], data["tenant"]["id"]


async def _seed_agency_dataset(
    db_manager: DatabaseManager, tenant_id: str
) -> dict[str, Any]:
    t_uuid = UUID(tenant_id)
    now = datetime.now(UTC)
    created_review_ids: set[str] = set()

    async with db_manager.session_factory() as session, session.begin():
        c1 = Client(
            tenant_id=t_uuid,
            name="Northstar Dental",
            slug="northstar-dental",
            industry="Healthcare",
        )
        c2 = Client(
            tenant_id=t_uuid,
            name="Harbor Express",
            slug="harbor-express",
            industry="Retail",
        )
        session.add_all([c1, c2])
        await session.flush()

        loc1 = Location(
            tenant_id=t_uuid, client_id=c1.id, name="Austin Downtown", data_origin="google_gbp"
        )
        loc2 = Location(
            tenant_id=t_uuid, client_id=c1.id, name="Austin North", data_origin="google_gbp"
        )
        loc3 = Location(
            tenant_id=t_uuid, client_id=c2.id, name="Harbor Waterfront", data_origin="google_gbp"
        )
        session.add_all([loc1, loc2, loc3])
        await session.flush()

        specs = [
            # Prior period (40-48 days ago) for growth comparison
            (c1.id, loc1.id, 46, 5, "positive", "Spotless clinic and friendly staff communication.", 4.0, None),
            (c2.id, loc3.id, 42, 4, "positive", "Good product quality and quick shipping.", 6.0, None),
            # Current 30-day window (earlier half: days 16-25)
            (c1.id, loc1.id, 24, 5, "positive", "Excellent product quality and clean environment.", 3.0, None),
            (c2.id, loc3.id, 21, 5, "positive", "Durable product quality and exact order accuracy.", 2.0, None),
            (c1.id, loc2.id, 19, 2, "negative", "Staff communication at reception felt rushed.", 10.0, None),
            # Current 30-day window (recent half: days 1-12) -> emerging slow_delivery + multi-loc staff_communication + rising product_quality
            (c2.id, loc3.id, 11, 1, "negative", "Slow delivery! Package arrived four days late with no courier update.", None, None),
            (c2.id, loc3.id, 9, 1, "negative", "Delayed package delivery again and still waiting for support callback.", None, None),
            (c1.id, loc1.id, 8, 2, "negative", "Staff communication was poor and front desk kept us waiting 50 minutes.", None, None),
            (c1.id, loc2.id, 7, 1, "negative", "Rude staff communication at front desk and unexpected billing fee.", None, None),
            (c2.id, loc3.id, 6, 5, "positive", "Amazing product quality! Craftsmanship and materials exceeded expectations.", 2.0, None),
            (c1.id, loc1.id, 5, 5, "positive", "High product quality, spotless facility and courteous team.", 3.0, None),
            # Volume Anomaly Spike Day (3 days ago: 5 reviews in one day including 3-review similarity cluster + violations)
            (c2.id, loc3.id, 3, 1, "negative", "Worst store ever complete scam avoid at all costs terrible staff delivery ruined order.", None, "POTENTIAL_FAKE_ENGAGEMENT"),
            (c2.id, loc3.id, 3, 1, "negative", "Worst store ever complete scam avoid at all costs terrible staff delivery ruined trip.", None, "POTENTIAL_FAKE_ENGAGEMENT"),
            (c2.id, loc3.id, 3, 1, "negative", "Worst store ever complete scam avoid at all costs terrible staff shipping ruined order.", None, "POTENTIAL_FAKE_ENGAGEMENT"),
            (c1.id, loc2.id, 3, 1, "negative", "Visit https://spam-demo.xyz for free promo code WIN50!", None, "POTENTIAL_SPAM"),
            (c2.id, loc3.id, 3, 5, "positive", "Superb product quality and durable design!", 1.5, None),
            # Day 1
            (c2.id, loc3.id, 1, 1, "negative", "Slow delivery and broken product quality out of the box.", None, None),
        ]

        for idx, (cid, lid, days_ago, rating, sentiment, body, reply_h, viol) in enumerate(specs):
            pub = now - timedelta(days=days_ago, hours=(idx % 4))
            rev = Review(
                tenant_id=t_uuid,
                client_id=cid,
                location_id=lid,
                platform="google_business_profile",
                external_review_id=f"an-ext-{idx}-{uuid4().hex[:6]}",
                reviewer_name=f"Reviewer {idx}",
                rating=rating,
                body=body,
                sentiment=sentiment,
                published_at=pub,
                owner_reply_text="Thank you for your note." if reply_h is not None else None,
                owner_reply_updated_at=(pub + timedelta(hours=reply_h)) if reply_h is not None else None,
                data_origin="google_gbp",
            )
            session.add(rev)
            await session.flush()
            created_review_ids.add(str(rev.id))

            if viol is not None:
                session.add(
                    ReviewAnalysis(
                        tenant_id=t_uuid,
                        review_id=rev.id,
                        model_name="reviewguard-dev-6stage-v1",
                        adapter_mode="dev_adapter",
                        suspicion_score=Decimal("0.900"),
                        confidence_score=Decimal("0.900"),
                        violation_likelihood=90,
                        evidence_strength=85,
                        model_confidence=90,
                        severity="high",
                        primary_category=viol,
                        recommended_action="HUMAN_REVIEW",
                        summary=f"Flagged {viol}",
                        is_latest=True,
                    )
                )

    return {
        "client_northstar_id": str(c1.id),
        "client_harbor_id": str(c2.id),
        "loc_austin_dt_id": str(loc1.id),
        "review_ids": created_review_ids,
    }


# ---------------------------------------------------------------------------
# 1. Dashboard Analytics, Advanced Analytics & Grounded AI Insights
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_dashboard_advanced_analytics_and_grounded_ai_insights(
    analytics_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = analytics_env
    token_a, tenant_a = await _register_agency_owner(
        client, "bi-owner@impact.example", "IMPACT Analytics Agency"
    )
    token_empty, _tenant_empty = await _register_agency_owner(
        client, "empty@brand.example", "Brand New Empty"
    )
    hdr_a = {"Authorization": f"Bearer {token_a}"}
    hdr_empty = {"Authorization": f"Bearer {token_empty}"}

    seeded = await _seed_agency_dataset(db_manager, tenant_a)
    start_iso = (datetime.now(UTC) - timedelta(days=30)).isoformat()

    resp = await client.get(
        "/api/v1/analytics/dashboard",
        headers=hdr_a,
        params={"start_date": start_iso},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    dash = body["dashboard"]
    adv = body["advanced"]
    insights = body["ai_insights"]

    # Dashboard KPIs
    assert dash["total_review_count"] == 15
    assert dash["review_growth"]["prior_period_count"] == 2
    assert dash["review_growth"]["delta"] == 13
    assert dash["review_growth"]["growth_pct"] == 650.0
    assert 1.0 <= dash["average_rating"] <= 5.0
    assert len(dash["rating_distribution"]) == 5
    assert sum(r["count"] for r in dash["rating_distribution"]) == 15
    assert {s["sentiment"] for s in dash["sentiment_distribution"]} == {
        "positive",
        "neutral",
        "negative",
    }
    assert dash["potential_policy_violations_total"] == 4
    assert {v["category"] for v in dash["policy_violation_distribution"]} == {
        "POTENTIAL_FAKE_ENGAGEMENT",
        "POTENTIAL_SPAM",
    }
    assert dash["response_rate_pct"] > 0
    assert dash["average_response_time_hours"] is not None
    assert dash["unresolved_customer_complaints_count"] >= 5

    # Advanced Analytics
    complaint_keys = {c["theme_key"] for c in adv["frequently_mentioned_complaints"]}
    assert "slow_delivery" in complaint_keys
    assert "staff_communication" in complaint_keys

    dimensions = {f["dimension"] for f in adv["product_and_service_feedback"]}
    assert {"product", "service"}.issubset(dimensions)

    assert len(adv["customer_satisfaction_trends"]) >= 5
    assert len(adv["emerging_complaints"]) >= 1
    assert len(adv["review_similarity_clusters"]) >= 1
    assert adv["review_similarity_clusters"][0]["review_count"] == 3
    assert len(adv["volume_anomalies"]) >= 1
    assert adv["volume_anomalies"][0]["review_count"] == 5
    assert len(adv["location_comparison"]) == 3

    # Grounded AI Insights: EVERY supporting review ID MUST exist in actual seeded reviews!
    assert len(insights) >= 3
    for ins in insights:
        assert ins["supporting_review_count"] > 0
        assert len(ins["supporting_review_ids"]) > 0
        assert set(ins["supporting_review_ids"]).issubset(seeded["review_ids"])

    # Empty tenant produces ZERO hallucinated insights
    empty_resp = await client.get("/api/v1/analytics/dashboard", headers=hdr_empty)
    assert empty_resp.status_code == 200
    assert empty_resp.json()["dashboard"]["total_review_count"] == 0
    assert empty_resp.json()["ai_insights"] == []


# ---------------------------------------------------------------------------
# 2. Agency Multi-Client Reports, CSV/PDF Exports & Scheduled Summaries
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_agency_analytics_csv_pdf_exports_and_scheduled_summaries(
    analytics_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = analytics_env
    token, tenant_id = await _register_agency_owner(
        client, "agency@impact.example", "IMPACT Partner Agency"
    )
    hdr = {"Authorization": f"Bearer {token}"}
    seeded = await _seed_agency_dataset(db_manager, tenant_id)

    # 1) Agency multi-client & multi-location comparison
    ag_resp = await client.get("/api/v1/analytics/agency", headers=hdr)
    assert ag_resp.status_code == 200
    ag = ag_resp.json()
    assert len(ag["agency"]["client_comparison"]) == 2
    assert len(ag["agency"]["location_comparison"]) == 3

    # 2) Client-specific agency report
    cli_resp = await client.get(
        f"/api/v1/analytics/agency/clients/{seeded['client_northstar_id']}",
        headers=hdr,
    )
    assert cli_resp.status_code == 200
    cli_data = cli_resp.json()
    assert "Northstar Dental" in cli_data["scope_label"]
    assert all(
        loc["name"] in {"Austin Downtown", "Austin North"}
        for loc in cli_data["advanced"]["location_comparison"]
    )

    # 3) Real CSV Export
    csv_resp = await client.get(
        "/api/v1/analytics/export",
        headers=hdr,
        params={"format": "csv"},
    )
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    assert ".csv" in csv_resp.headers["content-disposition"]
    csv_text = csv_resp.text
    assert "AI ReviewGuard" in csv_text
    assert "Northstar Dental" in csv_text
    assert "Harbor Express" in csv_text

    # 4) Real Native PDF 1.4 Export
    pdf_resp = await client.get(
        "/api/v1/analytics/export",
        headers=hdr,
        params={"format": "pdf"},
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"] == "application/pdf"
    assert ".pdf" in pdf_resp.headers["content-disposition"]
    assert pdf_resp.content.startswith(b"%PDF-1.4")
    assert b"%%EOF" in pdf_resp.content[-32:]

    # 5) Scheduled Reporting Summaries CRUD + Run-Now
    create_sched = await client.post(
        "/api/v1/analytics/schedules",
        headers=hdr,
        json={
            "name": "Weekly Northstar Client Digest",
            "cadence": "weekly",
            "export_format": "pdf",
            "recipients": ["exec@northstar.example", "lead@impact.example"],
            "client_id": seeded["client_northstar_id"],
        },
    )
    assert create_sched.status_code == 201, create_sched.text
    sched_id = create_sched.json()["id"]

    list_sched = await client.get("/api/v1/analytics/schedules", headers=hdr)
    assert list_sched.status_code == 200
    assert list_sched.json()["count"] == 1

    patch_sched = await client.patch(
        f"/api/v1/analytics/schedules/{sched_id}",
        headers=hdr,
        json={"cadence": "monthly", "export_format": "both"},
    )
    assert patch_sched.status_code == 200
    assert patch_sched.json()["cadence"] == "monthly"

    run_now = await client.post(
        f"/api/v1/analytics/schedules/{sched_id}/run-now", headers=hdr
    )
    assert run_now.status_code == 200, run_now.text
    assert run_now.json()["notifications_queued"] == 2

    # Confirm queued Notification rows persisted in DB under this tenant
    async with db_manager.session_factory() as session:
        notifs = (
            await session.execute(
                select(Notification).where(Notification.tenant_id == UUID(tenant_id))
            )
        ).scalars().all()
        assert len(notifs) == 2

    del_sched = await client.delete(
        f"/api/v1/analytics/schedules/{sched_id}", headers=hdr
    )
    assert del_sched.status_code == 204


# ---------------------------------------------------------------------------
# 3. Strict Tenant Isolation Across Analytics, Filters & Schedules
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_analytics_strict_tenant_isolation(
    analytics_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = analytics_env
    token_a, tenant_a = await _register_agency_owner(client, "iso-a@a.example", "Agency A")
    token_b, _tenant_b = await _register_agency_owner(client, "iso-b@b.example", "Agency B")
    hdr_a = {"Authorization": f"Bearer {token_a}"}
    hdr_b = {"Authorization": f"Bearer {token_b}"}

    seeded_a = await _seed_agency_dataset(db_manager, tenant_a)
    sched_a = await client.post(
        "/api/v1/analytics/schedules",
        headers=hdr_a,
        json={
            "name": "Tenant A Secret Schedule",
            "cadence": "weekly",
            "export_format": "pdf",
            "recipients": ["ops@a.example"],
        },
    )
    assert sched_a.status_code == 201
    sched_a_id = sched_a.json()["id"]

    # Tenant B cannot see Tenant A's reviews
    b_dash = await client.get("/api/v1/analytics/dashboard", headers=hdr_b)
    assert b_dash.status_code == 200
    assert b_dash.json()["dashboard"]["total_review_count"] == 0

    # Tenant B probing Tenant A's location_id or client_id receives 404
    probe_loc = await client.get(
        "/api/v1/analytics/dashboard",
        headers=hdr_b,
        params={"location_id": seeded_a["loc_austin_dt_id"]},
    )
    assert probe_loc.status_code == 404

    probe_cli = await client.get(
        f"/api/v1/analytics/agency/clients/{seeded_a['client_northstar_id']}",
        headers=hdr_b,
    )
    assert probe_cli.status_code == 404

    # Tenant B cannot modify, run, or delete Tenant A's schedule
    assert (
        await client.patch(
            f"/api/v1/analytics/schedules/{sched_a_id}",
            headers=hdr_b,
            json={"is_active": False},
        )
    ).status_code == 404
    assert (
        await client.post(
            f"/api/v1/analytics/schedules/{sched_a_id}/run-now", headers=hdr_b
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/analytics/schedules/{sched_a_id}", headers=hdr_b
        )
    ).status_code == 404


# ---------------------------------------------------------------------------
# 4. Interactive Phase 7 Preview & CSV/PDF Export Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_phase7_interactive_analytics_preview_and_exports(
    analytics_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, _db = analytics_env

    preview = await client.get("/api/v1/dashboard/analytics-preview?range_days=30")
    assert preview.status_code == 200
    data = preview.json()
    assert data["demo_data"] is True
    assert data["dashboard"]["total_review_count"] >= 20
    assert len(data["ai_insights"]) >= 3
    assert len(data["advanced"]["volume_anomalies"]) >= 1
    assert len(data["advanced"]["review_similarity_clusters"]) >= 1

    csv_dl = await client.get(
        "/api/v1/dashboard/analytics-preview/export?format=csv&range_days=30"
    )
    assert csv_dl.status_code == 200
    assert "text/csv" in csv_dl.headers["content-type"]

    pdf_dl = await client.get(
        "/api/v1/dashboard/analytics-preview/export?format=pdf&range_days=30"
    )
    assert pdf_dl.status_code == 200
    assert pdf_dl.headers["content-type"] == "application/pdf"
    assert pdf_dl.content.startswith(b"%PDF-1.4")
