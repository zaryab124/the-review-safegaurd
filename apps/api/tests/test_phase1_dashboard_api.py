import httpx
import pytest


@pytest.mark.asyncio
async def test_business_overview_and_reviews_filtering(api_client: httpx.AsyncClient) -> None:
    overview = await api_client.get("/api/v1/dashboard/business/overview")
    assert overview.status_code == 200
    body = overview.json()
    assert body["meta"]["is_demo_data"] is True
    assert body["meta"]["data_source"] == "demo_adapter"
    assert body["summary"]["total_reviews"] > 0
    assert len(body["rating_trends"]) == 6
    assert len(body["location_performance"]) >= 3

    reviews = await api_client.get(
        "/api/v1/dashboard/business/reviews",
        params={"classification": "spam_or_fake_content", "page": 1, "page_size": 5},
    )
    assert reviews.status_code == 200
    rbody = reviews.json()
    assert rbody["pagination"]["total_items"] >= 1
    assert all(item["ai_classification"] == "spam_or_fake_content" for item in rbody["items"])


@pytest.mark.asyncio
async def test_review_status_patch_and_not_found(api_client: httpx.AsyncClient) -> None:
    ok = await api_client.patch(
        "/api/v1/dashboard/business/reviews/rev-9004",
        json={"review_status": "awaiting_approval", "evidence_status": "verified"},
    )
    assert ok.status_code == 200
    assert ok.json()["review_status"] == "awaiting_approval"

    missing = await api_client.patch(
        "/api/v1/dashboard/business/reviews/rev-does-not-exist",
        json={"review_status": "resolved"},
    )
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "RESOURCE_NOT_FOUND"


@pytest.mark.asyncio
async def test_agency_admin_and_contact_endpoints(api_client: httpx.AsyncClient) -> None:
    agency = await api_client.get("/api/v1/dashboard/agency/overview")
    assert agency.status_code == 200
    assert agency.json()["meta"]["is_demo_data"] is True
    assert len(agency.json()["clients"]) >= 3

    client_detail = await api_client.get("/api/v1/dashboard/agency/clients/cli-meridian")
    assert client_detail.status_code == 200
    assert client_detail.json()["client"]["id"] == "cli-meridian"

    admin = await api_client.get("/api/v1/dashboard/admin/overview")
    assert admin.status_code == 200
    assert admin.json()["kpis"]["total_tenants"] > 0
    assert len(admin.json()["audit_logs"]) >= 3

    contact = await api_client.post(
        "/api/v1/public/contact",
        json={
            "full_name": "Alex Morgan",
            "work_email": "alex@brand.example",
            "company_name": "BrandCo",
            "account_type": "agency",
            "locations_band": "10-50",
            "message": "Interested in evaluating AI ReviewGuard for our agency clients.",
        },
    )
    assert contact.status_code == 200
    assert contact.json()["adapter_mode"] == "dev_adapter"
