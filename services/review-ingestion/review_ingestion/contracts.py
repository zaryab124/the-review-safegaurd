from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field


class ReviewPlatform(StrEnum):
    GOOGLE_BUSINESS_PROFILE = "google_business_profile"
    YELP = "yelp"
    TRUSTPILOT = "trustpilot"
    FACEBOOK = "facebook"
    TRIPADVISOR = "tripadvisor"
    MANUAL_IMPORT = "manual_import"


class IngestedReview(BaseModel):
    tenant_id: UUID
    location_id: UUID
    platform: ReviewPlatform
    external_review_id: str
    author_display_name: str
    rating: int = Field(ge=1, le=5)
    body: str
    published_at: datetime
    language_code: str = "en"
    adapter_mode: str = "dev_adapter"
    is_synthetic: bool = False


class IngestionBatchResult(BaseModel):
    tenant_id: UUID
    location_id: UUID
    adapter_name: str
    adapter_mode: str
    fetched_count: int
    reviews: list[IngestedReview]
    notice: str
