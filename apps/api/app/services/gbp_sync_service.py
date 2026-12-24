"""Google Business Profile OAuth token lifecycle, synchronization engine, replies, and CSV import.

Uses ONLY the isolated `GoogleReviewsProvider` protocol from `services/review-ingestion`
so upstream `v1alpha` API changes never leak into application or database layers.
"""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import httpx
from fastapi import Request, status
from review_ingestion import (
    DataOrigin,
    GbpAccount,
    GbpLocation,
    GbpReview,
    GbpReviewSummary,
    GoogleAuthExpiredError,
    GoogleProviderError,
    GoogleRateLimitError,
    GoogleReviewsProvider,
    GoogleTransientError,
    build_google_reviews_provider,
    parse_reviews_csv,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import CredentialEncryptor
from app.core.errors import AppError, ResourceNotFoundError
from app.core.logging import get_logger
from app.db.base import utcnow
from app.db.models import Integration, Location, Review, ReviewResponse, SyncRun
from app.services.audit import record_audit_event

logger = get_logger(__name__)

# Module-level provider override hook for tests / custom DI
_provider_override: GoogleReviewsProvider | None = None


def set_gbp_provider_override(provider: GoogleReviewsProvider | None) -> None:
    global _provider_override
    _provider_override = provider


def resolve_gbp_provider(settings: Settings) -> GoogleReviewsProvider:
    if _provider_override is not None:
        return _provider_override
    return build_google_reviews_provider(mode=settings.google_gbp_mode)


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _derive_sentiment(star_rating: int) -> str:
    if star_rating >= 4:
        return "positive"
    if star_rating <= 2:
        return "negative"
    return "neutral"


# ---------------------------------------------------------------------------
# 1. OAuth Token Lifecycle: Decrypt, Refresh, Revoke, Reauthorization
# ---------------------------------------------------------------------------


def _decrypt_integration_tokens(
    integration: Integration, settings: Settings
) -> dict[str, Any]:
    if not integration.credentials_encrypted:
        raise AppError(
            code="REAUTH_REQUIRED",
            message="No encrypted OAuth tokens stored. Please reconnect Google Business Profile.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    encryptor = CredentialEncryptor(
        settings.credentials_encryption_key, integration.credentials_key_version
    )
    return encryptor.decrypt_dict(integration.credentials_encrypted)


def _encrypt_integration_tokens(
    tokens: dict[str, Any], settings: Settings
) -> str:
    encryptor = CredentialEncryptor(
        settings.credentials_encryption_key, settings.credentials_key_version
    )
    return encryptor.encrypt_dict(tokens)


async def refresh_gbp_access_token(
    db: AsyncSession,
    *,
    integration: Integration,
    settings: Settings,
    request: Request | None = None,
    actor_user_id: UUID | None = None,
) -> str:
    """Exchange stored encrypted refresh_token for a fresh OAuth access token."""
    tokens = _decrypt_integration_tokens(integration, settings)
    refresh_token = tokens.get("refresh_token")
    if not refresh_token:
        integration.status = "reauth_required"
        integration.last_error = "Missing refresh_token; reauthorization required."
        await db.flush()
        raise AppError(
            code="REAUTH_REQUIRED",
            message="Google Business Profile refresh token missing; please reauthorize.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    if settings.google_gbp_mode == "production":
        if not settings.google_gbp_configured:
            raise AppError(
                code="GBP_OAUTH_NOT_CONFIGURED",
                message="Google Business Profile OAuth client credentials are not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": settings.google_gbp_client_id,
                    "client_secret": settings.google_gbp_client_secret,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        if resp.status_code != 200:
            integration.status = "reauth_required"
            integration.last_error = f"Token refresh rejected by Google (HTTP {resp.status_code})."
            await record_audit_event(
                db,
                tenant_id=integration.tenant_id,
                actor_user_id=actor_user_id,
                action="integration.google_gbp_reauth_required",
                resource_type="integration",
                resource_id=integration.id,
                outcome="failure",
                request=request,
                details={"http_status": resp.status_code},
            )
            await db.flush()
            raise AppError(
                code="REAUTH_REQUIRED",
                message="Google Business Profile authorization expired. Please reauthorize.",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )
        body = resp.json()
        new_access = str(body["access_token"])
        expires_in = int(body.get("expires_in", 3600))
        tokens["access_token"] = new_access
        if body.get("refresh_token"):
            tokens["refresh_token"] = str(body["refresh_token"])
        integration.status = "connected"
    else:
        new_access = f"dev-gbp-access-refreshed-{uuid4().hex[:12]}"
        expires_in = 3600
        tokens["access_token"] = new_access
        integration.status = "dev_adapter"

    integration.credentials_encrypted = _encrypt_integration_tokens(tokens, settings)
    integration.credentials_key_version = settings.credentials_key_version
    integration.token_expires_at = utcnow() + timedelta(seconds=expires_in)
    integration.last_error = None
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=integration.tenant_id,
        actor_user_id=actor_user_id,
        action="integration.google_gbp_token_refreshed",
        resource_type="integration",
        resource_id=integration.id,
        request=request,
    )
    return new_access


async def ensure_valid_access_token(
    db: AsyncSession,
    *,
    integration: Integration,
    settings: Settings,
    force_refresh: bool = False,
    actor_user_id: UUID | None = None,
    request: Request | None = None,
) -> str:
    if integration.status in ("disconnected", "revoked"):
        raise AppError(
            code="INTEGRATION_DISCONNECTED",
            message="Google Business Profile integration is disconnected. Reconnect to continue.",
            status_code=status.HTTP_409_CONFLICT,
        )
    if integration.status == "reauth_required" and not force_refresh:
        raise AppError(
            code="REAUTH_REQUIRED",
            message="Google Business Profile access expired. Reauthorization is required.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    tokens = _decrypt_integration_tokens(integration, settings)
    expiring_soon = (
        integration.token_expires_at is None
        or _as_utc(integration.token_expires_at) <= utcnow() + timedelta(minutes=5)
    )
    if force_refresh or expiring_soon or not tokens.get("access_token"):
        return await refresh_gbp_access_token(
            db,
            integration=integration,
            settings=settings,
            actor_user_id=actor_user_id,
            request=request,
        )
    return str(tokens["access_token"])


async def revoke_and_disconnect_gbp(
    db: AsyncSession,
    *,
    integration: Integration,
    settings: Settings,
    actor_user_id: UUID | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    """Revoke OAuth token upstream (production) and scrub encrypted tokens locally."""
    upstream_revoked = False
    if integration.credentials_encrypted and settings.google_gbp_mode == "production":
        try:
            tokens = _decrypt_integration_tokens(integration, settings)
            revoke_target = tokens.get("refresh_token") or tokens.get("access_token")
            if revoke_target:
                async with httpx.AsyncClient(timeout=10.0) as client:
                    resp = await client.post(
                        "https://oauth2.googleapis.com/revoke",
                        data={"token": revoke_target},
                    )
                    upstream_revoked = resp.status_code == 200
        except Exception as exc:  # noqa: BLE001 - still scrub local credentials on network failure
            logger.warning("gbp_upstream_revoke_failed", error=str(exc))

    integration.credentials_encrypted = None
    integration.token_expires_at = None
    integration.status = "revoked"
    integration.last_error = None
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=integration.tenant_id,
        actor_user_id=actor_user_id,
        action="integration.google_gbp_revoked",
        resource_type="integration",
        resource_id=integration.id,
        request=request,
        details={"upstream_revoked": upstream_revoked},
    )
    return {
        "integration_id": str(integration.id),
        "status": integration.status,
        "credentials_cleared": True,
        "upstream_revoked": upstream_revoked,
    }


async def _call_with_auth_and_retry(
    db: AsyncSession,
    *,
    integration: Integration,
    settings: Settings,
    operation,
    sync_run: SyncRun | None = None,
    max_retries: int = 3,
    actor_user_id: UUID | None = None,
    request: Request | None = None,
) -> Any:
    """Execute a `GoogleReviewsProvider` call with automatic 401 token refresh & 429/5xx retry."""
    access_token = await ensure_valid_access_token(
        db,
        integration=integration,
        settings=settings,
        actor_user_id=actor_user_id,
        request=request,
    )
    refreshed_once = False

    for attempt in range(max_retries + 1):
        try:
            return await operation(access_token)
        except GoogleAuthExpiredError:
            if refreshed_once:
                integration.status = "reauth_required"
                integration.last_error = "Google rejected refreshed token; reauthorization required."
                if sync_run is not None:
                    sync_run.status = "reauth_required"
                    sync_run.error_message = integration.last_error
                await db.flush()
                raise AppError(
                    code="REAUTH_REQUIRED",
                    message="Google access expired even after token refresh. Please reauthorize.",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                ) from None
            refreshed_once = True
            access_token = await ensure_valid_access_token(
                db,
                integration=integration,
                settings=settings,
                force_refresh=True,
                actor_user_id=actor_user_id,
                request=request,
            )
        except GoogleRateLimitError as exc:
            if sync_run is not None:
                sync_run.rate_limit_hits += 1
                sync_run.retry_count += 1
            if attempt < max_retries:
                delay = min(exc.retry_after_seconds or (0.25 * (2**attempt)), 5.0)
                await asyncio.sleep(delay)
                continue
            if sync_run is not None:
                sync_run.status = "rate_limited"
                sync_run.error_message = str(exc)
            raise AppError(
                code="GOOGLE_RATE_LIMITED",
                message="Google Business Profile API rate limit exceeded; retry scheduled.",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            ) from exc
        except GoogleTransientError as exc:
            if sync_run is not None:
                sync_run.retry_count += 1
            if attempt < max_retries:
                await asyncio.sleep(min(0.25 * (2**attempt), 5.0))
                continue
            if sync_run is not None:
                sync_run.status = "failed"
                sync_run.error_message = str(exc)
            raise AppError(
                code="GOOGLE_UPSTREAM_ERROR",
                message=f"Transient Google Business Profile error: {exc}",
                status_code=status.HTTP_502_BAD_GATEWAY,
            ) from exc


# ---------------------------------------------------------------------------
# 2. Accounts, Locations & Verification Discovery
# ---------------------------------------------------------------------------


async def list_authorized_accounts(
    db: AsyncSession,
    *,
    integration: Integration,
    settings: Settings,
    provider: GoogleReviewsProvider | None = None,
) -> list[GbpAccount]:
    active_provider = provider or resolve_gbp_provider(settings)
    return await _call_with_auth_and_retry(
        db,
        integration=integration,
        settings=settings,
        operation=lambda tok: active_provider.list_accounts(access_token=tok),
    )


async def list_accessible_locations(
    db: AsyncSession,
    *,
    integration: Integration,
    settings: Settings,
    account_name: str,
    page_size: int = 50,
    page_token: str | None = None,
    provider: GoogleReviewsProvider | None = None,
) -> dict[str, Any]:
    active_provider = provider or resolve_gbp_provider(settings)
    page = await _call_with_auth_and_retry(
        db,
        integration=integration,
        settings=settings,
        operation=lambda tok: active_provider.list_locations(
            access_token=tok,
            account_name=account_name,
            page_size=page_size,
            page_token=page_token,
        ),
    )
    return {
        "account_name": account_name,
        "data_origin": page.data_origin.value,
        "next_page_token": page.next_page_token,
        "items": [loc.model_dump(mode="json") for loc in page.locations],
    }


async def connect_gbp_locations(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    integration: Integration,
    locations_to_connect: list[GbpLocation],
    client_id: UUID | None = None,
    actor_user_id: UUID | None = None,
    request: Request | None = None,
) -> list[Location]:
    """Persist selected Google locations into `locations` (deduplicated per tenant)."""
    saved: list[Location] = []
    for gbp_loc in locations_to_connect:
        existing = (
            await db.execute(
                select(Location).where(
                    Location.tenant_id == tenant_id,
                    Location.google_location_id == gbp_loc.google_location_id,
                )
            )
        ).scalar_one_or_none()

        if existing is None:
            existing = Location(
                tenant_id=tenant_id,
                client_id=client_id,
                integration_id=integration.id,
                name=gbp_loc.title,
                google_account_name=gbp_loc.account_name,
                google_location_id=gbp_loc.google_location_id,
                external_place_id=gbp_loc.resource_name,
                address_line1=gbp_loc.address_line1,
                city=gbp_loc.city,
                region=gbp_loc.region,
                postal_code=gbp_loc.postal_code,
                country_code=gbp_loc.country_code,
                is_verified=gbp_loc.verification.is_verified,
                verification_status=gbp_loc.verification.verification_status,
                data_origin=gbp_loc.data_origin.value,
                platform_profiles={
                    "google_business_profile": {
                        "resource_name": gbp_loc.resource_name,
                        "account_name": gbp_loc.account_name,
                        "store_code": gbp_loc.store_code,
                        "website_uri": gbp_loc.website_uri,
                        "has_voice_of_merchant": gbp_loc.verification.has_voice_of_merchant,
                        "has_business_authority": gbp_loc.verification.has_business_authority,
                        "next_action": gbp_loc.verification.next_action,
                    }
                },
            )
            db.add(existing)
        else:
            existing.integration_id = integration.id
            existing.name = gbp_loc.title
            existing.google_account_name = gbp_loc.account_name
            existing.is_verified = gbp_loc.verification.is_verified
            existing.verification_status = gbp_loc.verification.verification_status
            existing.data_origin = gbp_loc.data_origin.value
            if client_id is not None:
                existing.client_id = client_id

        await db.flush()
        saved.append(existing)

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="locations.google_gbp_connected",
        resource_type="integration",
        resource_id=integration.id,
        request=request,
        details={"connected_count": len(saved)},
    )
    return saved


# ---------------------------------------------------------------------------
# 3. Review Persistence (Deduplication-Safe Upsert) & Synchronization Engine
# ---------------------------------------------------------------------------


async def _upsert_gbp_review(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    location: Location,
    integration_id: UUID | None,
    gbp_review: GbpReview,
    synced_at: datetime,
) -> tuple[bool, bool, bool]:
    """Upsert a single review by stable external identifier. Returns (created, updated, reply_synced)."""
    existing = (
        await db.execute(
            select(Review).where(
                Review.tenant_id == tenant_id,
                Review.platform == "google_business_profile",
                Review.external_review_id == gbp_review.google_review_id,
            )
        )
    ).scalar_one_or_none()

    reply_text = gbp_review.owner_reply.comment if gbp_review.owner_reply else None
    reply_updated = gbp_review.owner_reply.updated_at if gbp_review.owner_reply else None
    reply_mod = gbp_review.owner_reply.moderation_status if gbp_review.owner_reply else None
    has_reply = reply_text is not None

    if existing is None:
        row = Review(
            tenant_id=tenant_id,
            client_id=location.client_id,
            location_id=location.id,
            integration_id=integration_id,
            platform="google_business_profile",
            external_review_id=gbp_review.google_review_id,
            google_review_id=gbp_review.google_review_id,
            google_location_id=gbp_review.google_location_id,
            reviewer_name=gbp_review.reviewer_display_name,
            rating=gbp_review.star_rating,
            body=gbp_review.comment,
            published_at=_as_utc(gbp_review.created_at),
            external_updated_at=_as_utc(gbp_review.updated_at),
            owner_reply_text=reply_text,
            owner_reply_updated_at=_as_utc(reply_updated) if reply_updated else None,
            reply_moderation_status=reply_mod,
            data_origin=gbp_review.data_origin.value,
            last_synced_at=synced_at,
            sentiment=_derive_sentiment(gbp_review.star_rating),
            workflow_status="new",
            metadata_json={"resource_name": gbp_review.resource_name},
        )
        db.add(row)
        await db.flush()
        return True, False, has_reply

    changed = (
        existing.rating != gbp_review.star_rating
        or existing.body != gbp_review.comment
        or existing.reviewer_name != gbp_review.reviewer_display_name
        or existing.owner_reply_text != reply_text
        or existing.reply_moderation_status != reply_mod
        or (
            existing.external_updated_at is None
            or _as_utc(existing.external_updated_at) != _as_utc(gbp_review.updated_at)
        )
    )
    existing.reviewer_name = gbp_review.reviewer_display_name
    existing.rating = gbp_review.star_rating
    existing.body = gbp_review.comment
    existing.sentiment = _derive_sentiment(gbp_review.star_rating)
    existing.external_updated_at = _as_utc(gbp_review.updated_at)
    existing.owner_reply_text = reply_text
    existing.owner_reply_updated_at = _as_utc(reply_updated) if reply_updated else None
    existing.reply_moderation_status = reply_mod
    existing.last_synced_at = synced_at
    existing.google_review_id = gbp_review.google_review_id
    existing.google_location_id = gbp_review.google_location_id
    if integration_id is not None:
        existing.integration_id = integration_id
    await db.flush()
    return False, changed, has_reply


async def sync_location_reviews(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    location: Location,
    integration: Integration,
    settings: Settings,
    sync_mode: str = "incremental",
    page_size: int = 25,
    max_pages: int = 20,
    provider: GoogleReviewsProvider | None = None,
    actor_user_id: UUID | None = None,
    request: Request | None = None,
) -> SyncRun:
    """Synchronize reviews, owner replies, and review summary for a connected GBP location."""
    if not location.google_location_id:
        raise AppError(
            code="LOCATION_NOT_LINKED_TO_GBP",
            message="Location does not have a Google Business Profile location ID.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    active_provider = provider or resolve_gbp_provider(settings)
    sync_run = SyncRun(
        tenant_id=tenant_id,
        integration_id=integration.id,
        location_id=location.id,
        sync_mode=sync_mode,
        data_origin=active_provider.data_origin.value,
        status="running",
        started_at=utcnow(),
    )
    db.add(sync_run)
    await db.flush()

    watermark = (
        _as_utc(location.last_incremental_watermark)
        if sync_mode == "incremental" and location.last_incremental_watermark is not None
        else None
    )
    newest_seen: datetime | None = watermark
    synced_at = utcnow()
    page_token: str | None = None

    try:
        # Refresh VoiceOfMerchant verification state
        verification = await _call_with_auth_and_retry(
            db,
            integration=integration,
            settings=settings,
            sync_run=sync_run,
            actor_user_id=actor_user_id,
            request=request,
            operation=lambda tok: active_provider.get_location_verification(
                access_token=tok,
                google_location_id=location.google_location_id or "",
            ),
        )
        location.is_verified = verification.is_verified
        location.verification_status = verification.verification_status

        # Fetch aggregate review summary
        summary: GbpReviewSummary = await _call_with_auth_and_retry(
            db,
            integration=integration,
            settings=settings,
            sync_run=sync_run,
            actor_user_id=actor_user_id,
            request=request,
            operation=lambda tok: active_provider.get_review_summary(
                access_token=tok,
                google_location_id=location.google_location_id or "",
            ),
        )
        location.review_average_rating = Decimal(str(round(summary.average_rating, 2)))
        location.review_total_count = summary.review_count

        # Paginate through reviews (incremental stops once updateTime <= watermark)
        for _ in range(max_pages):
            current_token = page_token
            page = await _call_with_auth_and_retry(
                db,
                integration=integration,
                settings=settings,
                sync_run=sync_run,
                actor_user_id=actor_user_id,
                request=request,
                operation=lambda tok, pt=current_token: active_provider.list_reviews(
                    access_token=tok,
                    google_location_id=location.google_location_id or "",
                    page_size=page_size,
                    page_token=pt,
                    order_by="updateTime desc",
                ),
            )
            sync_run.pages_fetched += 1
            reached_watermark = False

            for item in page.reviews:
                item_updated = _as_utc(item.updated_at)
                if watermark is not None and item_updated <= watermark:
                    reached_watermark = True
                    break
                if newest_seen is None or item_updated > newest_seen:
                    newest_seen = item_updated
                created, updated, reply_synced = await _upsert_gbp_review(
                    db,
                    tenant_id=tenant_id,
                    location=location,
                    integration_id=integration.id,
                    gbp_review=item,
                    synced_at=synced_at,
                )
                if created:
                    sync_run.reviews_created += 1
                elif updated:
                    sync_run.reviews_updated += 1
                if reply_synced:
                    sync_run.replies_synced += 1

            page_token = page.next_page_token
            sync_run.next_page_token = page_token
            if not page_token or reached_watermark:
                break

        location.last_synced_at = synced_at
        if newest_seen is not None:
            location.last_incremental_watermark = newest_seen
        integration.last_synced_at = synced_at
        integration.last_error = None

        sync_run.status = "succeeded"
        sync_run.finished_at = utcnow()
        await db.flush()

        await record_audit_event(
            db,
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="gbp.reviews_synced",
            resource_type="location",
            resource_id=location.id,
            request=request,
            details={
                "sync_run_id": str(sync_run.id),
                "sync_mode": sync_mode,
                "data_origin": active_provider.data_origin.value,
                "pages_fetched": sync_run.pages_fetched,
                "reviews_created": sync_run.reviews_created,
                "reviews_updated": sync_run.reviews_updated,
                "replies_synced": sync_run.replies_synced,
            },
        )
        return sync_run
    except AppError as exc:
        if sync_run.status == "running":
            sync_run.status = "failed"
            sync_run.error_message = exc.message
        sync_run.finished_at = utcnow()
        integration.last_error = exc.message
        await db.flush()
        raise
    except GoogleProviderError as exc:
        sync_run.status = "failed"
        sync_run.error_message = str(exc)
        sync_run.finished_at = utcnow()
        integration.last_error = str(exc)
        await db.flush()
        raise AppError(
            code="GBP_SYNC_FAILED",
            message=str(exc),
            status_code=status.HTTP_502_BAD_GATEWAY,
        ) from exc


async def fetch_single_review_detail(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    review: Review,
    integration: Integration,
    settings: Settings,
    provider: GoogleReviewsProvider | None = None,
) -> Review:
    """Refresh single review details (including live reply moderation state) from GBP."""
    if not review.google_location_id or not review.google_review_id:
        return review
    active_provider = provider or resolve_gbp_provider(settings)
    remote: GbpReview = await _call_with_auth_and_retry(
        db,
        integration=integration,
        settings=settings,
        operation=lambda tok: active_provider.get_review(
            access_token=tok,
            google_location_id=review.google_location_id or "",
            google_review_id=review.google_review_id or "",
        ),
    )
    location = (
        await db.execute(
            select(Location).where(
                Location.id == review.location_id,
                Location.tenant_id == tenant_id,
            )
        )
    ).scalar_one()
    await _upsert_gbp_review(
        db,
        tenant_id=tenant_id,
        location=location,
        integration_id=integration.id,
        gbp_review=remote,
        synced_at=utcnow(),
    )
    await db.refresh(review)
    return review


async def publish_approved_owner_reply(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    review: Review,
    integration: Integration,
    settings: Settings,
    reply_comment: str,
    actor_user_id: UUID,
    approved: bool = True,
    existing_response: ReviewResponse | None = None,
    provider: GoogleReviewsProvider | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    """Publish or update an approved owner reply via Google Business Profile Reviews API.

    Strictly manages owner replies ONLY; Google's API does not support deleting customer reviews.
    """
    if not approved:
        raise AppError(
            code="REPLY_APPROVAL_REQUIRED",
            message="Owner replies must be explicitly approved before publishing to Google.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if not review.google_location_id or not review.google_review_id:
        raise AppError(
            code="REVIEW_NOT_LINKED_TO_GBP",
            message="This review is not linked to a Google Business Profile location/review ID.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    active_provider = provider or resolve_gbp_provider(settings)
    reply_result = await _call_with_auth_and_retry(
        db,
        integration=integration,
        settings=settings,
        actor_user_id=actor_user_id,
        request=request,
        operation=lambda tok: active_provider.upsert_owner_reply(
            access_token=tok,
            google_location_id=review.google_location_id or "",
            google_review_id=review.google_review_id or "",
            comment=reply_comment.strip(),
        ),
    )

    now = utcnow()
    review.owner_reply_text = reply_result.comment
    review.owner_reply_updated_at = (
        _as_utc(reply_result.updated_at) if reply_result.updated_at else now
    )
    review.reply_moderation_status = reply_result.moderation_status
    review.last_synced_at = now

    if existing_response is not None:
        existing_response.published_body = reply_result.comment
        existing_response.status = "published"
        existing_response.published_at = now
        existing_response.approved_by_user_id = existing_response.approved_by_user_id or actor_user_id
        existing_response.google_reply_synced = True
        existing_response.google_moderation_status = reply_result.moderation_status
    else:
        response_row = ReviewResponse(
            tenant_id=tenant_id,
            review_id=review.id,
            author_user_id=actor_user_id,
            approved_by_user_id=actor_user_id,
            tone="professional",
            draft_body=reply_comment.strip(),
            published_body=reply_result.comment,
            status="published",
            google_reply_synced=True,
            google_moderation_status=reply_result.moderation_status,
            published_at=now,
        )
        db.add(response_row)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="gbp.owner_reply_published",
        resource_type="review",
        resource_id=review.id,
        request=request,
        details={
            "google_review_id": review.google_review_id,
            "moderation_status": reply_result.moderation_status,
            "data_origin": active_provider.data_origin.value,
        },
    )
    return {
        "review_id": str(review.id),
        "google_review_id": review.google_review_id,
        "owner_reply_text": review.owner_reply_text,
        "owner_reply_updated_at": review.owner_reply_updated_at.isoformat()
        if review.owner_reply_updated_at
        else None,
        "reply_moderation_status": review.reply_moderation_status,
        "data_origin": active_provider.data_origin.value,
    }


async def import_csv_reviews_for_location(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    location: Location,
    csv_text: str,
    actor_user_id: UUID,
    request: Request | None = None,
) -> dict[str, Any]:
    """Import reviews from CSV clearly tagged with `data_origin='csv_import'`."""
    google_loc_key = location.google_location_id or f"local-{location.id.hex[:12]}"
    parsed = parse_reviews_csv(csv_text, google_location_id=google_loc_key)

    sync_run = SyncRun(
        tenant_id=tenant_id,
        integration_id=location.integration_id,
        location_id=location.id,
        sync_mode="csv_import",
        data_origin=DataOrigin.CSV_IMPORT.value,
        status="running",
        started_at=utcnow(),
    )
    db.add(sync_run)
    await db.flush()

    synced_at = utcnow()
    for item in parsed.reviews:
        created, updated, reply_synced = await _upsert_gbp_review(
            db,
            tenant_id=tenant_id,
            location=location,
            integration_id=location.integration_id,
            gbp_review=item,
            synced_at=synced_at,
        )
        if created:
            sync_run.reviews_created += 1
        elif updated:
            sync_run.reviews_updated += 1
        if reply_synced:
            sync_run.replies_synced += 1

    # Recompute location summary across persisted reviews
    avg_rating, total_cnt = (
        await db.execute(
            select(func.avg(Review.rating), func.count(Review.id)).where(
                Review.tenant_id == tenant_id,
                Review.location_id == location.id,
            )
        )
    ).one()
    location.review_total_count = int(total_cnt or 0)
    location.review_average_rating = (
        Decimal(str(round(float(avg_rating), 2))) if avg_rating is not None else None
    )
    location.last_synced_at = synced_at

    sync_run.pages_fetched = 1
    sync_run.status = "partial_failure" if parsed.errors and parsed.reviews else (
        "failed" if parsed.errors and not parsed.reviews else "succeeded"
    )
    sync_run.error_message = "; ".join(parsed.errors[:5]) if parsed.errors else None
    sync_run.finished_at = utcnow()
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="reviews.csv_imported",
        resource_type="location",
        resource_id=location.id,
        request=request,
        details={
            "sync_run_id": str(sync_run.id),
            "created": sync_run.reviews_created,
            "updated": sync_run.reviews_updated,
            "skipped": parsed.skipped_rows,
            "data_origin": DataOrigin.CSV_IMPORT.value,
        },
    )
    return {
        "sync_run_id": str(sync_run.id),
        "status": sync_run.status,
        "data_origin": DataOrigin.CSV_IMPORT.value,
        "reviews_created": sync_run.reviews_created,
        "reviews_updated": sync_run.reviews_updated,
        "replies_synced": sync_run.replies_synced,
        "skipped_rows": parsed.skipped_rows,
        "errors": parsed.errors,
    }


async def get_tenant_gbp_integration(
    db: AsyncSession, *, tenant_id: UUID, integration_id: UUID | None = None
) -> Integration:
    stmt = select(Integration).where(
        Integration.tenant_id == tenant_id,
        Integration.oauth_purpose == "google_business_profile",
    )
    if integration_id is not None:
        stmt = stmt.where(Integration.id == integration_id)
    stmt = stmt.order_by(Integration.created_at.desc())
    integration = (await db.execute(stmt)).scalars().first()
    if integration is None:
        raise ResourceNotFoundError(
            "Google Business Profile Integration",
            str(integration_id) if integration_id else None,
        )
    return integration
