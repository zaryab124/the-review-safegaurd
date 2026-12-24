from datetime import UTC, datetime
from typing import Protocol
from uuid import UUID

from .contracts import IngestedReview, IngestionBatchResult, ReviewPlatform


class ReviewSourceAdapter(Protocol):
    adapter_name: str
    adapter_mode: str

    async def fetch_location_reviews(
        self,
        *,
        tenant_id: UUID,
        location_id: UUID,
        platform: ReviewPlatform,
        limit: int = 10,
    ) -> IngestionBatchResult: ...


class DevelopmentReviewIngestionAdapter:
    """Explicitly labeled development adapter for local Phase 0 testing.

    Does NOT connect to third-party review APIs. Returns synthetic sample data
    clearly tagged with adapter_mode='dev_adapter' and is_synthetic=True.
    """

    adapter_name = "DevelopmentReviewIngestionAdapter"
    adapter_mode = "dev_adapter"

    async def fetch_location_reviews(
        self,
        *,
        tenant_id: UUID,
        location_id: UUID,
        platform: ReviewPlatform = ReviewPlatform.GOOGLE_BUSINESS_PROFILE,
        limit: int = 10,
    ) -> IngestionBatchResult:
        now = datetime.now(UTC)
        sample_reviews = [
            IngestedReview(
                tenant_id=tenant_id,
                location_id=location_id,
                platform=platform,
                external_review_id=f"dev-sample-{location_id.hex[:8]}-001",
                author_display_name="Synthetic Sample Reviewer A",
                rating=1,
                body=(
                    "[DEVELOPMENT SAMPLE] Never visited this location, "
                    "check out competitor promo link instead."
                ),
                published_at=now,
                adapter_mode=self.adapter_mode,
                is_synthetic=True,
            ),
            IngestedReview(
                tenant_id=tenant_id,
                location_id=location_id,
                platform=platform,
                external_review_id=f"dev-sample-{location_id.hex[:8]}-002",
                author_display_name="Synthetic Sample Reviewer B",
                rating=5,
                body="[DEVELOPMENT SAMPLE] Courteous staff and clean waiting area.",
                published_at=now,
                adapter_mode=self.adapter_mode,
                is_synthetic=True,
            ),
        ][:limit]

        return IngestionBatchResult(
            tenant_id=tenant_id,
            location_id=location_id,
            adapter_name=self.adapter_name,
            adapter_mode=self.adapter_mode,
            fetched_count=len(sample_reviews),
            reviews=sample_reviews,
            notice=(
                "Development adapter active: synthetic reviews returned. "
                "Configure verified platform credentials in Phase 1+ for live ingestion."
            ),
        )
