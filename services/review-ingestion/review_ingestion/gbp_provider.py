"""Isolated Google Business Profile API provider interface & implementations.

Official APIs encapsulated behind `GoogleReviewsProvider`:
- Account Management API: `mybusinessaccountmanagement.googleapis.com/v1`
- Business Information API: `mybusinessbusinessinformation.googleapis.com/v1`
- Verifications API (`VoiceOfMerchantState`): `mybusinessverifications.googleapis.com/v1`
- Business Profile Reviews API (`v1alpha`): `businessprofilereviews.googleapis.com/v1alpha`

IMPORTANT COMPLIANCE BOUNDARIES:
- Only official Google Business Profile REST endpoints and authorized OAuth 2.0
  scope `https://www.googleapis.com/auth/business.manage` are used.
- Google's Reviews API supports reading reviews and publishing/updating/deleting
  owner replies ONLY. It does NOT expose a customer-review deletion endpoint.
- No scraping, browser automation, or unauthorized access mechanisms exist.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from .gbp_contracts import (
    DataOrigin,
    GbpAccount,
    GbpLocation,
    GbpLocationPage,
    GbpLocationVerification,
    GbpOwnerReply,
    GbpReview,
    GbpReviewPage,
    GbpReviewSummary,
    GoogleAuthExpiredError,
    GoogleNotFoundError,
    GoogleProviderError,
    GoogleRateLimitError,
    GoogleTransientError,
)

ACCOUNT_MGMT_BASE = "https://mybusinessaccountmanagement.googleapis.com/v1"
BUSINESS_INFO_BASE = "https://mybusinessbusinessinformation.googleapis.com/v1"
VERIFICATIONS_BASE = "https://mybusinessverifications.googleapis.com/v1"
REVIEWS_V1ALPHA_BASE = "https://businessprofilereviews.googleapis.com/v1alpha"

_STAR_RATING_MAP: dict[str, int] = {
    "ONE": 1,
    "TWO": 2,
    "THREE": 3,
    "FOUR": 4,
    "FIVE": 5,
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
}


def _parse_star_rating(raw: Any) -> int:
    if isinstance(raw, int) and 1 <= raw <= 5:
        return raw
    if isinstance(raw, str):
        normalized = raw.strip().upper().removeprefix("STAR_RATING_")
        if normalized in _STAR_RATING_MAP:
            return _STAR_RATING_MAP[normalized]
    return 1


def _parse_iso_datetime(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(UTC)
    cleaned = raw.replace("Z", "+00:00")
    dt = datetime.fromisoformat(cleaned)
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def _extract_location_id(resource_name: str) -> str:
    return resource_name.split("/")[-1]


def _extract_review_id(resource_name: str, fallback: str | None = None) -> str:
    if fallback:
        return fallback
    return resource_name.split("/")[-1]


class GoogleReviewsProvider(Protocol):
    """Provider abstraction isolating the rest of AI ReviewGuard from v1alpha changes."""

    provider_name: str
    data_origin: DataOrigin

    async def list_accounts(self, *, access_token: str) -> list[GbpAccount]: ...

    async def list_locations(
        self,
        *,
        access_token: str,
        account_name: str,
        page_size: int = 50,
        page_token: str | None = None,
    ) -> GbpLocationPage: ...

    async def get_location_verification(
        self,
        *,
        access_token: str,
        google_location_id: str,
    ) -> GbpLocationVerification: ...

    async def list_reviews(
        self,
        *,
        access_token: str,
        google_location_id: str,
        page_size: int = 50,
        page_token: str | None = None,
        order_by: str = "updateTime desc",
    ) -> GbpReviewPage: ...

    async def get_review(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
    ) -> GbpReview: ...

    async def get_review_summary(
        self,
        *,
        access_token: str,
        google_location_id: str,
    ) -> GbpReviewSummary: ...

    async def upsert_owner_reply(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
        comment: str,
    ) -> GbpOwnerReply: ...

    async def delete_owner_reply(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
    ) -> None: ...


class GoogleBusinessProfileV1AlphaProvider:
    """Official Google Business Profile REST client (`businessprofilereviews.googleapis.com/v1alpha`).

    Handles retries with exponential backoff on HTTP 429 / 5xx and surfaces
    typed exceptions (`GoogleAuthExpiredError`, `GoogleRateLimitError`,
    `GoogleNotFoundError`, `GoogleTransientError`).
    """

    provider_name = "GoogleBusinessProfileV1AlphaProvider"
    data_origin = DataOrigin.GOOGLE_GBP

    def __init__(
        self,
        *,
        http_client: httpx.AsyncClient | None = None,
        timeout_seconds: float = 15.0,
        max_retries: int = 3,
        base_backoff_seconds: float = 0.5,
    ) -> None:
        self._external_client = http_client
        self._timeout = timeout_seconds
        self._max_retries = max_retries
        self._base_backoff = base_backoff_seconds

    async def _request(
        self,
        method: str,
        url: str,
        *,
        access_token: str,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/json",
        }
        if json_body is not None:
            headers["Content-Type"] = "application/json"

        last_exc: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                if self._external_client is not None:
                    resp = await self._external_client.request(
                        method, url, headers=headers, params=params, json=json_body
                    )
                else:
                    async with httpx.AsyncClient(timeout=self._timeout) as client:
                        resp = await client.request(
                            method, url, headers=headers, params=params, json=json_body
                        )
            except (httpx.TimeoutException, httpx.NetworkError) as exc:
                last_exc = GoogleTransientError(f"Network error contacting Google API: {exc}")
                if attempt < self._max_retries:
                    await asyncio.sleep(self._base_backoff * (2**attempt))
                    continue
                raise last_exc from exc

            if resp.status_code in (200, 201):
                return resp.json() if resp.content else {}
            if resp.status_code == 204:
                return {}
            if resp.status_code == 401:
                raise GoogleAuthExpiredError(
                    "Google OAuth access token expired or revoked.", status_code=401
                )
            if resp.status_code == 404:
                raise GoogleNotFoundError(
                    f"Google Business Profile resource not found ({url}).", status_code=404
                )
            if resp.status_code == 429:
                retry_after_hdr = resp.headers.get("Retry-After")
                retry_after = float(retry_after_hdr) if retry_after_hdr and retry_after_hdr.isdigit() else None
                err = GoogleRateLimitError(
                    "Google Business Profile API rate limit exceeded.",
                    retry_after_seconds=retry_after,
                    status_code=429,
                )
                last_exc = err
                if attempt < self._max_retries:
                    delay = retry_after if retry_after is not None else self._base_backoff * (2**attempt)
                    await asyncio.sleep(min(delay, 10.0))
                    continue
                raise err
            if resp.status_code >= 500:
                err = GoogleTransientError(
                    f"Google Business Profile server error HTTP {resp.status_code}.",
                    status_code=resp.status_code,
                )
                last_exc = err
                if attempt < self._max_retries:
                    await asyncio.sleep(self._base_backoff * (2**attempt))
                    continue
                raise err

            raise GoogleProviderError(
                f"Google Business Profile API error HTTP {resp.status_code}: {resp.text[:300]}",
                status_code=resp.status_code,
            )

        raise last_exc or GoogleTransientError("Google API request exhausted retries.")

    def _map_review(self, raw: dict[str, Any], google_location_id: str) -> GbpReview:
        resource_name = str(raw.get("name") or "")
        review_id = _extract_review_id(resource_name, raw.get("reviewId"))
        reviewer = raw.get("reviewer") or {}
        display_name = reviewer.get("displayName")

        reply_raw = raw.get("reviewReply")
        owner_reply: GbpOwnerReply | None = None
        if isinstance(reply_raw, dict) and reply_raw.get("comment"):
            moderation_status = (
                reply_raw.get("reviewReplyState")
                or reply_raw.get("moderationStatus")
                or raw.get("reviewReplyState")
            )
            owner_reply = GbpOwnerReply(
                comment=str(reply_raw["comment"]),
                updated_at=_parse_iso_datetime(reply_raw.get("updateTime"))
                if reply_raw.get("updateTime")
                else None,
                moderation_status=str(moderation_status) if moderation_status else None,
            )

        return GbpReview(
            google_review_id=review_id,
            google_location_id=google_location_id,
            resource_name=resource_name or f"locations/{google_location_id}/reviews/{review_id}",
            reviewer_display_name=str(display_name) if display_name else None,
            star_rating=_parse_star_rating(raw.get("starRating")),
            comment=str(raw.get("comment") or ""),
            created_at=_parse_iso_datetime(raw.get("createTime")),
            updated_at=_parse_iso_datetime(raw.get("updateTime") or raw.get("createTime")),
            owner_reply=owner_reply,
            data_origin=DataOrigin.GOOGLE_GBP,
        )

    async def list_accounts(self, *, access_token: str) -> list[GbpAccount]:
        payload = await self._request(
            "GET", f"{ACCOUNT_MGMT_BASE}/accounts", access_token=access_token
        )
        accounts: list[GbpAccount] = []
        for item in payload.get("accounts") or []:
            name = str(item.get("name") or "")
            accounts.append(
                GbpAccount(
                    account_name=name,
                    account_id=name.split("/")[-1],
                    display_name=str(item.get("accountName") or name),
                    account_type=str(item.get("type") or "PERSONAL"),
                    verification_state=str(item.get("verificationState") or "UNSPECIFIED"),
                    data_origin=DataOrigin.GOOGLE_GBP,
                )
            )
        return accounts

    async def get_location_verification(
        self,
        *,
        access_token: str,
        google_location_id: str,
    ) -> GbpLocationVerification:
        payload = await self._request(
            "GET",
            f"{VERIFICATIONS_BASE}/locations/{google_location_id}/VoiceOfMerchantState",
            access_token=access_token,
        )
        has_vom = bool(payload.get("hasVoiceOfMerchant", False))
        has_auth = bool(payload.get("hasBusinessAuthority", False))
        if has_vom:
            status = "verified"
            next_action = None
        elif "waitForVoiceOfMerchant" in payload:
            status = "pending_review"
            next_action = "waitForVoiceOfMerchant"
        elif "resolveOwnershipConflict" in payload:
            status = "ownership_conflict"
            next_action = "resolveOwnershipConflict"
        else:
            status = "verification_required"
            next_action = "verify"
        return GbpLocationVerification(
            is_verified=has_vom,
            has_voice_of_merchant=has_vom,
            has_business_authority=has_auth,
            verification_status=status,
            next_action=next_action,
        )

    async def list_locations(
        self,
        *,
        access_token: str,
        account_name: str,
        page_size: int = 50,
        page_token: str | None = None,
    ) -> GbpLocationPage:
        params: dict[str, Any] = {
            "readMask": "name,title,storeCode,storefrontAddress,websiteUri,metadata",
            "pageSize": min(max(page_size, 1), 100),
        }
        if page_token:
            params["pageToken"] = page_token

        payload = await self._request(
            "GET",
            f"{BUSINESS_INFO_BASE}/{account_name}/locations",
            access_token=access_token,
            params=params,
        )
        locations: list[GbpLocation] = []
        for item in payload.get("locations") or []:
            resource_name = str(item.get("name") or "")
            loc_id = _extract_location_id(resource_name)
            addr = item.get("storefrontAddress") or {}
            lines = addr.get("addressLines") or []
            try:
                verification = await self.get_location_verification(
                    access_token=access_token, google_location_id=loc_id
                )
            except GoogleProviderError:
                verification = GbpLocationVerification(
                    is_verified=False,
                    has_voice_of_merchant=False,
                    has_business_authority=False,
                    verification_status="unknown",
                    next_action="verify",
                )
            locations.append(
                GbpLocation(
                    google_location_id=loc_id,
                    resource_name=resource_name or f"locations/{loc_id}",
                    account_name=account_name,
                    title=str(item.get("title") or loc_id),
                    store_code=item.get("storeCode"),
                    address_line1=lines[0] if lines else None,
                    city=addr.get("locality"),
                    region=addr.get("administrativeArea"),
                    postal_code=addr.get("postalCode"),
                    country_code=addr.get("regionCode"),
                    website_uri=item.get("websiteUri"),
                    verification=verification,
                    data_origin=DataOrigin.GOOGLE_GBP,
                )
            )
        return GbpLocationPage(
            locations=locations,
            next_page_token=payload.get("nextPageToken"),
            data_origin=DataOrigin.GOOGLE_GBP,
        )

    async def list_reviews(
        self,
        *,
        access_token: str,
        google_location_id: str,
        page_size: int = 50,
        page_token: str | None = None,
        order_by: str = "updateTime desc",
    ) -> GbpReviewPage:
        params: dict[str, Any] = {
            "pageSize": min(max(page_size, 1), 50),
            "orderBy": order_by,
        }
        if page_token:
            params["pageToken"] = page_token
        payload = await self._request(
            "GET",
            f"{REVIEWS_V1ALPHA_BASE}/locations/{google_location_id}/reviews",
            access_token=access_token,
            params=params,
        )
        raw_reviews = payload.get("reviews") or []
        return GbpReviewPage(
            reviews=[self._map_review(r, google_location_id) for r in raw_reviews],
            next_page_token=payload.get("nextPageToken"),
            total_size=payload.get("totalSize") or payload.get("totalReviewCount"),
            data_origin=DataOrigin.GOOGLE_GBP,
        )

    async def get_review(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
    ) -> GbpReview:
        payload = await self._request(
            "GET",
            f"{REVIEWS_V1ALPHA_BASE}/locations/{google_location_id}/reviews/{google_review_id}",
            access_token=access_token,
        )
        return self._map_review(payload, google_location_id)

    async def get_review_summary(
        self,
        *,
        access_token: str,
        google_location_id: str,
    ) -> GbpReviewSummary:
        payload = await self._request(
            "GET",
            f"{REVIEWS_V1ALPHA_BASE}/locations/{google_location_id}/reviewSummary",
            access_token=access_token,
        )
        return GbpReviewSummary(
            google_location_id=google_location_id,
            average_rating=float(payload.get("averageRating") or 0.0),
            review_count=int(payload.get("reviewCount") or 0),
            data_origin=DataOrigin.GOOGLE_GBP,
        )

    async def upsert_owner_reply(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
        comment: str,
    ) -> GbpOwnerReply:
        reply_name = f"locations/{google_location_id}/reviews/{google_review_id}/reply"
        payload = await self._request(
            "PATCH",
            f"{REVIEWS_V1ALPHA_BASE}/{reply_name}",
            access_token=access_token,
            params={"updateMask": "comment"},
            json_body={"comment": comment},
        )
        return GbpOwnerReply(
            comment=str(payload.get("comment") or comment),
            updated_at=_parse_iso_datetime(payload.get("updateTime"))
            if payload.get("updateTime")
            else datetime.now(UTC),
            moderation_status=payload.get("reviewReplyState") or "PENDING",
        )

    async def delete_owner_reply(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
    ) -> None:
        reply_name = f"locations/{google_location_id}/reviews/{google_review_id}/reply"
        await self._request(
            "DELETE",
            f"{REVIEWS_V1ALPHA_BASE}/{reply_name}",
            access_token=access_token,
        )


class MockGoogleReviewsProvider:
    """Explicitly labeled development mock provider when Google API access is unavailable.

    Tags every returned account, location, review, and summary with
    `data_origin = DataOrigin.MOCK_PROVIDER` so demo/mock data is strictly
    separated from live `DataOrigin.GOOGLE_GBP` data.
    """

    provider_name = "MockGoogleReviewsProvider"
    data_origin = DataOrigin.MOCK_PROVIDER

    def __init__(self) -> None:
        now = datetime.now(UTC)
        self._accounts: list[GbpAccount] = [
            GbpAccount(
                account_name="accounts/mock-1001",
                account_id="mock-1001",
                display_name="Meridian Health Group (Mock GBP Account)",
                account_type="ORGANIZATION",
                verification_state="VERIFIED",
                data_origin=DataOrigin.MOCK_PROVIDER,
            ),
            GbpAccount(
                account_name="accounts/mock-1002",
                account_id="mock-1002",
                display_name="Meridian Expansion Locations (Mock GBP Account)",
                account_type="LOCATION_GROUP",
                verification_state="VERIFIED",
                data_origin=DataOrigin.MOCK_PROVIDER,
            ),
        ]
        self._locations: dict[str, list[GbpLocation]] = {
            "accounts/mock-1001": [
                GbpLocation(
                    google_location_id="gbp-loc-austin-01",
                    resource_name="locations/gbp-loc-austin-01",
                    account_name="accounts/mock-1001",
                    title="Meridian Clinic — Austin Downtown",
                    store_code="AUS-01",
                    address_line1="401 Congress Ave",
                    city="Austin",
                    region="TX",
                    postal_code="78701",
                    country_code="US",
                    website_uri="https://meridian.example/austin",
                    verification=GbpLocationVerification(
                        is_verified=True,
                        has_voice_of_merchant=True,
                        has_business_authority=True,
                        verification_status="verified",
                    ),
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
                GbpLocation(
                    google_location_id="gbp-loc-houston-02",
                    resource_name="locations/gbp-loc-houston-02",
                    account_name="accounts/mock-1001",
                    title="Meridian Clinic — Houston Medical Center",
                    store_code="HOU-02",
                    address_line1="6550 Fannin St",
                    city="Houston",
                    region="TX",
                    postal_code="77030",
                    country_code="US",
                    website_uri="https://meridian.example/houston",
                    verification=GbpLocationVerification(
                        is_verified=True,
                        has_voice_of_merchant=True,
                        has_business_authority=True,
                        verification_status="verified",
                    ),
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
                GbpLocation(
                    google_location_id="gbp-loc-unverified-03",
                    resource_name="locations/gbp-loc-unverified-03",
                    account_name="accounts/mock-1001",
                    title="Meridian Clinic — San Antonio (Pending Verification)",
                    store_code="SAT-03",
                    address_line1="300 Convent St",
                    city="San Antonio",
                    region="TX",
                    postal_code="78205",
                    country_code="US",
                    verification=GbpLocationVerification(
                        is_verified=False,
                        has_voice_of_merchant=False,
                        has_business_authority=True,
                        verification_status="verification_required",
                        next_action="verify",
                    ),
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
            ],
            "accounts/mock-1002": [
                GbpLocation(
                    google_location_id="gbp-loc-denver-04",
                    resource_name="locations/gbp-loc-denver-04",
                    account_name="accounts/mock-1002",
                    title="Meridian Wellness — Denver Cherry Creek",
                    store_code="DEN-04",
                    address_line1="250 Columbine St",
                    city="Denver",
                    region="CO",
                    postal_code="80206",
                    country_code="US",
                    verification=GbpLocationVerification(
                        is_verified=True,
                        has_voice_of_merchant=True,
                        has_business_authority=True,
                        verification_status="verified",
                    ),
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
            ],
        }
        self._reviews: dict[str, list[GbpReview]] = {
            "gbp-loc-austin-01": [
                GbpReview(
                    google_review_id="gbp-rev-aus-001",
                    google_location_id="gbp-loc-austin-01",
                    resource_name="locations/gbp-loc-austin-01/reviews/gbp-rev-aus-001",
                    reviewer_display_name="Elena Rostova",
                    star_rating=5,
                    comment="Fast check-in and crystal-clear diagnostic explanation from Dr. Patel.",
                    created_at=now - timedelta(days=1),
                    updated_at=now - timedelta(hours=18),
                    owner_reply=GbpOwnerReply(
                        comment="Thank you Elena! We appreciate your kind words for Dr. Patel.",
                        updated_at=now - timedelta(hours=12),
                        moderation_status="APPROVED",
                    ),
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
                GbpReview(
                    google_review_id="gbp-rev-aus-002",
                    google_location_id="gbp-loc-austin-01",
                    resource_name="locations/gbp-loc-austin-01/reviews/gbp-rev-aus-002",
                    reviewer_display_name="Marcus Vance",
                    star_rating=1,
                    comment="My staffing vendor contract wasn't renewed here. Avoid this clinic!",
                    created_at=now - timedelta(days=2),
                    updated_at=now - timedelta(days=2),
                    owner_reply=None,
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
                GbpReview(
                    google_review_id="gbp-rev-aus-003",
                    google_location_id="gbp-loc-austin-01",
                    resource_name="locations/gbp-loc-austin-01/reviews/gbp-rev-aus-003",
                    reviewer_display_name="Hannah Lindqvist",
                    star_rating=4,
                    comment="Friendly clinicians; street signage could be a little larger.",
                    created_at=now - timedelta(days=5),
                    updated_at=now - timedelta(days=4),
                    owner_reply=None,
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
            ],
            "gbp-loc-houston-02": [
                GbpReview(
                    google_review_id="gbp-rev-hou-001",
                    google_location_id="gbp-loc-houston-02",
                    resource_name="locations/gbp-loc-houston-02/reviews/gbp-rev-hou-001",
                    reviewer_display_name="Jordan K.",
                    star_rating=1,
                    comment="Go to FastCare across the street instead, promo FAST50 on fastcare.example.",
                    created_at=now - timedelta(hours=6),
                    updated_at=now - timedelta(hours=6),
                    owner_reply=None,
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
                GbpReview(
                    google_review_id="gbp-rev-hou-002",
                    google_location_id="gbp-loc-houston-02",
                    resource_name="locations/gbp-loc-houston-02/reviews/gbp-rev-hou-002",
                    reviewer_display_name=None,
                    star_rating=5,
                    comment="Spotless facility and zero wait for bloodwork.",
                    created_at=now - timedelta(days=3),
                    updated_at=now - timedelta(days=3),
                    owner_reply=None,
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
            ],
            "gbp-loc-denver-04": [
                GbpReview(
                    google_review_id="gbp-rev-den-001",
                    google_location_id="gbp-loc-denver-04",
                    resource_name="locations/gbp-loc-denver-04/reviews/gbp-rev-den-001",
                    reviewer_display_name="Priya Nair",
                    star_rating=5,
                    comment="Same-day lab results and courteous care team.",
                    created_at=now - timedelta(days=2),
                    updated_at=now - timedelta(days=2),
                    owner_reply=None,
                    data_origin=DataOrigin.MOCK_PROVIDER,
                ),
            ],
        }
        # Fault injection knobs for automated resilience testing
        self.fail_rate_limit_times: int = 0
        self.require_valid_token_prefix: str | None = None

    def _check_faults(self, access_token: str) -> None:
        if self.require_valid_token_prefix and not access_token.startswith(
            self.require_valid_token_prefix
        ):
            raise GoogleAuthExpiredError("Simulated expired Google OAuth access token.", status_code=401)
        if self.fail_rate_limit_times > 0:
            self.fail_rate_limit_times -= 1
            raise GoogleRateLimitError(
                "Simulated Google 429 rate limit.", retry_after_seconds=0.01
            )

    def _find_location(self, google_location_id: str) -> GbpLocation | None:
        for locs in self._locations.values():
            for loc in locs:
                if loc.google_location_id == google_location_id:
                    return loc
        return None

    async def list_accounts(self, *, access_token: str) -> list[GbpAccount]:
        self._check_faults(access_token)
        return list(self._accounts)

    async def list_locations(
        self,
        *,
        access_token: str,
        account_name: str,
        page_size: int = 50,
        page_token: str | None = None,
    ) -> GbpLocationPage:
        self._check_faults(access_token)
        items = self._locations.get(account_name, [])
        offset = int(page_token) if page_token and page_token.isdigit() else 0
        page = items[offset : offset + page_size]
        next_token = str(offset + page_size) if (offset + page_size) < len(items) else None
        return GbpLocationPage(
            locations=page,
            next_page_token=next_token,
            data_origin=DataOrigin.MOCK_PROVIDER,
        )

    async def get_location_verification(
        self,
        *,
        access_token: str,
        google_location_id: str,
    ) -> GbpLocationVerification:
        self._check_faults(access_token)
        loc = self._find_location(google_location_id)
        if loc is None:
            raise GoogleNotFoundError(f"Mock location '{google_location_id}' not found.", status_code=404)
        return loc.verification

    async def list_reviews(
        self,
        *,
        access_token: str,
        google_location_id: str,
        page_size: int = 50,
        page_token: str | None = None,
        order_by: str = "updateTime desc",
    ) -> GbpReviewPage:
        self._check_faults(access_token)
        loc = self._find_location(google_location_id)
        if loc is not None and not loc.verification.is_verified:
            # Mirror Google v1alpha behavior: unverified locations safely return empty list
            return GbpReviewPage(
                reviews=[],
                next_page_token=None,
                total_size=0,
                data_origin=DataOrigin.MOCK_PROVIDER,
            )

        items = list(self._reviews.get(google_location_id, []))
        if "updateTime desc" in order_by:
            items.sort(key=lambda r: r.updated_at, reverse=True)
        elif "rating desc" in order_by:
            items.sort(key=lambda r: r.star_rating, reverse=True)

        offset = int(page_token) if page_token and page_token.isdigit() else 0
        page = items[offset : offset + page_size]
        next_token = str(offset + page_size) if (offset + page_size) < len(items) else None
        return GbpReviewPage(
            reviews=page,
            next_page_token=next_token,
            total_size=len(items),
            data_origin=DataOrigin.MOCK_PROVIDER,
        )

    async def get_review(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
    ) -> GbpReview:
        self._check_faults(access_token)
        for review in self._reviews.get(google_location_id, []):
            if review.google_review_id == google_review_id:
                return review
        raise GoogleNotFoundError(f"Mock review '{google_review_id}' not found.", status_code=404)

    async def get_review_summary(
        self,
        *,
        access_token: str,
        google_location_id: str,
    ) -> GbpReviewSummary:
        self._check_faults(access_token)
        loc = self._find_location(google_location_id)
        if loc is not None and not loc.verification.is_verified:
            return GbpReviewSummary(
                google_location_id=google_location_id,
                average_rating=0.0,
                review_count=0,
                data_origin=DataOrigin.MOCK_PROVIDER,
            )
        items = self._reviews.get(google_location_id, [])
        avg = round(sum(r.star_rating for r in items) / len(items), 2) if items else 0.0
        return GbpReviewSummary(
            google_location_id=google_location_id,
            average_rating=avg,
            review_count=len(items),
            data_origin=DataOrigin.MOCK_PROVIDER,
        )

    async def upsert_owner_reply(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
        comment: str,
    ) -> GbpOwnerReply:
        self._check_faults(access_token)
        loc = self._find_location(google_location_id)
        if loc is not None and not loc.verification.is_verified:
            raise GoogleNotFoundError("Cannot reply on unverified location.", status_code=404)
        for idx, review in enumerate(self._reviews.get(google_location_id, [])):
            if review.google_review_id == google_review_id:
                now = datetime.now(UTC)
                reply = GbpOwnerReply(
                    comment=comment,
                    updated_at=now,
                    moderation_status="PENDING",
                )
                self._reviews[google_location_id][idx] = review.model_copy(
                    update={"owner_reply": reply, "updated_at": now}
                )
                return reply
        raise GoogleNotFoundError(f"Mock review '{google_review_id}' not found.", status_code=404)

    async def delete_owner_reply(
        self,
        *,
        access_token: str,
        google_location_id: str,
        google_review_id: str,
    ) -> None:
        self._check_faults(access_token)
        for idx, review in enumerate(self._reviews.get(google_location_id, [])):
            if review.google_review_id == google_review_id:
                self._reviews[google_location_id][idx] = review.model_copy(
                    update={"owner_reply": None, "updated_at": datetime.now(UTC)}
                )
                return
        raise GoogleNotFoundError(f"Mock review '{google_review_id}' not found.", status_code=404)


def build_google_reviews_provider(
    *,
    mode: str,
    http_client: httpx.AsyncClient | None = None,
) -> GoogleReviewsProvider:
    if mode == "production":
        return GoogleBusinessProfileV1AlphaProvider(http_client=http_client)
    return MockGoogleReviewsProvider()
