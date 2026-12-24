"""Typed contracts and errors for the isolated Google Business Profile Reviews provider."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field


class DataOrigin(StrEnum):
    """Explicitly separates real Google API records from development mock & CSV data."""

    GOOGLE_GBP = "google_gbp"
    MOCK_PROVIDER = "mock_provider"
    CSV_IMPORT = "csv_import"


class ReplyModerationStatus(StrEnum):
    STATE_UNSPECIFIED = "STATE_UNSPECIFIED"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class GoogleProviderError(Exception):
    """Base error raised by Google Business Profile provider implementations."""

    def __init__(self, message: str, *, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class GoogleAuthExpiredError(GoogleProviderError):
    """Raised when Google rejects an access token (HTTP 401) and refresh/reauth is needed."""


class GoogleRateLimitError(GoogleProviderError):
    """Raised when Google returns HTTP 429 quota/rate limit exceeded."""

    def __init__(
        self, message: str, *, retry_after_seconds: float | None = None, status_code: int = 429
    ) -> None:
        super().__init__(message, status_code=status_code)
        self.retry_after_seconds = retry_after_seconds


class GoogleTransientError(GoogleProviderError):
    """Raised on transient 5xx or network failures eligible for retry."""


class GoogleNotFoundError(GoogleProviderError):
    """Raised when a resource is not found or location is unverified (HTTP 404)."""


class GbpAccount(BaseModel):
    account_name: str  # e.g. "accounts/1029384756"
    account_id: str
    display_name: str
    account_type: str = "PERSONAL"
    verification_state: str = "VERIFIED"
    data_origin: DataOrigin = DataOrigin.GOOGLE_GBP


class GbpLocationVerification(BaseModel):
    is_verified: bool
    has_voice_of_merchant: bool
    has_business_authority: bool
    verification_status: str  # verified | pending_review | verification_required | ownership_conflict
    next_action: str | None = None


class GbpLocation(BaseModel):
    google_location_id: str  # numeric/opaque ID portion of "locations/{locationId}"
    resource_name: str  # "locations/{locationId}"
    account_name: str
    title: str
    store_code: str | None = None
    address_line1: str | None = None
    city: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country_code: str | None = None
    website_uri: str | None = None
    verification: GbpLocationVerification
    data_origin: DataOrigin = DataOrigin.GOOGLE_GBP


class GbpLocationPage(BaseModel):
    locations: list[GbpLocation]
    next_page_token: str | None = None
    data_origin: DataOrigin = DataOrigin.GOOGLE_GBP


class GbpOwnerReply(BaseModel):
    comment: str
    updated_at: datetime | None = None
    moderation_status: str | None = None  # e.g. APPROVED | PENDING | REJECTED


class GbpReview(BaseModel):
    google_review_id: str
    google_location_id: str
    resource_name: str  # "locations/{locationId}/reviews/{reviewId}"
    reviewer_display_name: str | None = None
    star_rating: int = Field(ge=1, le=5)
    comment: str = ""
    created_at: datetime
    updated_at: datetime
    owner_reply: GbpOwnerReply | None = None
    data_origin: DataOrigin = DataOrigin.GOOGLE_GBP


class GbpReviewPage(BaseModel):
    reviews: list[GbpReview]
    next_page_token: str | None = None
    total_size: int | None = None
    data_origin: DataOrigin = DataOrigin.GOOGLE_GBP


class GbpReviewSummary(BaseModel):
    google_location_id: str
    average_rating: float = Field(ge=0.0, le=5.0)
    review_count: int = Field(ge=0)
    data_origin: DataOrigin = DataOrigin.GOOGLE_GBP
