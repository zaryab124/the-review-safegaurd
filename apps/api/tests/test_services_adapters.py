from uuid import uuid4

import pytest
from ai_intelligence import (
    DevelopmentIntelligenceAdapter,
    GeminiIntelligenceProvider,
    PolicyViolationCategory,
    ReviewRiskAnalysisRequest,
    build_intelligence_provider,
)
from notifications import (
    DevelopmentNotificationAdapter,
    NotificationChannel,
    NotificationMessage,
)
from reporting import EvidenceItem, ReportDraftingService, ReviewReportStatus
from review_ingestion import DevelopmentReviewIngestionAdapter, ReviewPlatform


@pytest.mark.asyncio
async def test_review_ingestion_dev_adapter_tags_synthetic_records() -> None:
    adapter = DevelopmentReviewIngestionAdapter()
    tenant_id = uuid4()
    location_id = uuid4()

    batch = await adapter.fetch_location_reviews(
        tenant_id=tenant_id,
        location_id=location_id,
        platform=ReviewPlatform.GOOGLE_BUSINESS_PROFILE,
        limit=2,
    )
    assert batch.adapter_mode == "dev_adapter"
    assert batch.fetched_count == 2
    assert all(r.tenant_id == tenant_id for r in batch.reviews)
    assert all(r.is_synthetic is True for r in batch.reviews)


@pytest.mark.asyncio
async def test_ai_intelligence_dev_adapter_and_production_guard() -> None:
    provider = build_intelligence_provider(
        mode="dev_adapter", api_key="", model_name="gemini-2.5-flash"
    )
    assert isinstance(provider, DevelopmentIntelligenceAdapter)

    result = await provider.analyze_review(
        ReviewRiskAnalysisRequest(
            tenant_id=uuid4(),
            review_id="rev-001",
            platform="google_business_profile",
            rating=1,
            review_text="Never visited this store, check competitor promo https://example.com",
        )
    )
    assert result.adapter_mode == "dev_adapter"
    assert PolicyViolationCategory.SPAM_OR_FAKE_CONTENT in result.detected_categories
    assert PolicyViolationCategory.OFF_TOPIC in result.detected_categories
    assert result.suspicion_score >= 0.75

    with pytest.raises(ValueError, match="requires a valid GEMINI_API_KEY"):
        GeminiIntelligenceProvider(api_key="REPLACE_WITH_GEMINI_API_KEY")


def test_reporting_service_builds_tenant_scoped_dossier() -> None:
    service = ReportDraftingService()
    tenant_id = uuid4()
    location_id = uuid4()
    dossier = service.build_dossier(
        tenant_id=tenant_id,
        location_id=location_id,
        review_id="rev-001",
        platform="google_business_profile",
        policy_categories=["spam_or_fake_content"],
        evidence_items=[
            EvidenceItem(
                evidence_type="screenshot",
                summary="Review body includes external promotional link.",
            )
        ],
    )
    assert dossier.tenant_id == tenant_id
    assert dossier.status == ReviewReportStatus.READY_FOR_SUBMISSION
    assert len(dossier.evidence_items) == 1


@pytest.mark.asyncio
async def test_notifications_dev_adapter_records_locally() -> None:
    adapter = DevelopmentNotificationAdapter()
    msg = NotificationMessage(
        tenant_id=uuid4(),
        channel=NotificationChannel.EMAIL,
        recipient="ops@acme.example",
        subject="Suspicious review flagged",
        body="Review rev-001 requires evidence check.",
    )
    receipt = await adapter.dispatch(msg)
    assert receipt.adapter_mode == "dev_adapter"
    assert receipt.delivered_externally is False
    assert len(adapter.sent_messages) == 1
