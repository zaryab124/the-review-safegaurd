"""Versioned Google Business Profile Integration, Sync, Reply, and CSV Import APIs.

Strictly enforces:
- Tenant isolation and granular permissions on every route
- Separate Google Business Profile OAuth 2.0 (`business.manage`) from user sign-in
- Encrypted refresh-token storage, refresh, revocation, and reauthorization
- Clear separation of `data_origin` (`google_gbp` vs `mock_provider` vs `csv_import`)
- Owner-reply management ONLY (no customer-review deletion endpoint, no scraping)
"""
from __future__ import annotations

import math
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from review_ingestion import GbpLocation
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AuthorizationError, ResourceNotFoundError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.base import utcnow
from app.db.models import Client, Integration, Location, Review, SyncRun
from app.db.session import get_db_session
from app.services import auth_service, gbp_sync_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/gbp", tags=["Google Business Profile"])


class GbpOAuthCallbackBody(BaseModel):
    state: str = Field(min_length=16, max_length=256)
    code: str | None = None
    external_account_id: str | None = None


class ConnectLocationsBody(BaseModel):
    client_id: UUID | None = None
    locations: list[GbpLocation] = Field(min_length=1, max_length=100)


class TriggerSyncBody(BaseModel):
    sync_mode: Literal["initial", "incremental", "manual", "scheduled"] = "incremental"
    page_size: int = Field(default=25, ge=1, le=50)
    max_pages: int = Field(default=20, ge=1, le=100)


class PublishOwnerReplyBody(BaseModel):
    comment: str = Field(min_length=2, max_length=4096)
    approved: bool = True


class CsvImportBody(BaseModel):
    csv_content: str = Field(min_length=10, max_length=500_000)


class ManualReviewCreateBody(BaseModel):
    reviewer_display_name: str = Field(min_length=1, max_length=140)
    rating: int = Field(ge=1, le=5)
    body: str = Field(min_length=2, max_length=10_000)
    platform: str = Field(default="google_business_profile", min_length=2, max_length=48)
    published_at: str | None = None


def _serialize_integration(item: Integration) -> dict[str, Any]:
    return {
        "id": str(item.id),
        "tenant_id": str(item.tenant_id),
        "provider": item.provider,
        "oauth_purpose": item.oauth_purpose,
        "status": item.status,
        "data_origin": item.data_origin,
        "external_account_id": item.external_account_id,
        "scopes": item.scopes,
        "credentials_stored": bool(item.credentials_encrypted),
        "credentials_key_version": item.credentials_key_version,
        "token_expires_at": item.token_expires_at.isoformat() if item.token_expires_at else None,
        "last_synced_at": item.last_synced_at.isoformat() if item.last_synced_at else None,
        "last_error": item.last_error,
        "reauth_required": item.status == "reauth_required",
        "created_at": item.created_at.isoformat(),
    }


def _serialize_location(loc: Location) -> dict[str, Any]:
    return {
        "id": str(loc.id),
        "tenant_id": str(loc.tenant_id),
        "client_id": str(loc.client_id) if loc.client_id else None,
        "integration_id": str(loc.integration_id) if loc.integration_id else None,
        "name": loc.name,
        "google_account_name": loc.google_account_name,
        "google_location_id": loc.google_location_id,
        "address_line1": loc.address_line1,
        "city": loc.city,
        "region": loc.region,
        "country_code": loc.country_code,
        "is_active": loc.is_active,
        "is_verified": loc.is_verified,
        "verification_status": loc.verification_status,
        "data_origin": loc.data_origin,
        "review_average_rating": float(loc.review_average_rating)
        if loc.review_average_rating is not None
        else None,
        "review_total_count": loc.review_total_count,
        "last_synced_at": loc.last_synced_at.isoformat() if loc.last_synced_at else None,
        "last_incremental_watermark": loc.last_incremental_watermark.isoformat()
        if loc.last_incremental_watermark
        else None,
    }


def _serialize_review(rev: Review) -> dict[str, Any]:
    return {
        "id": str(rev.id),
        "tenant_id": str(rev.tenant_id),
        "location_id": str(rev.location_id),
        "integration_id": str(rev.integration_id) if rev.integration_id else None,
        "platform": rev.platform,
        "google_review_id": rev.google_review_id,
        "google_location_id": rev.google_location_id,
        "reviewer_display_name": rev.reviewer_name,
        "star_rating": rev.rating,
        "comment": rev.body,
        "sentiment": rev.sentiment,
        "workflow_status": rev.workflow_status,
        "created_at": rev.published_at.isoformat(),
        "updated_at": rev.external_updated_at.isoformat()
        if rev.external_updated_at
        else rev.updated_at.isoformat(),
        "owner_reply": {
            "comment": rev.owner_reply_text,
            "updated_at": rev.owner_reply_updated_at.isoformat()
            if rev.owner_reply_updated_at
            else None,
            "moderation_status": rev.reply_moderation_status,
        }
        if rev.owner_reply_text is not None
        else None,
        "data_origin": rev.data_origin,
        "is_real_google_data": rev.data_origin == "google_gbp",
        "last_synced_at": rev.last_synced_at.isoformat() if rev.last_synced_at else None,
    }


def _serialize_sync_run(run: SyncRun) -> dict[str, Any]:
    return {
        "id": str(run.id),
        "tenant_id": str(run.tenant_id),
        "integration_id": str(run.integration_id) if run.integration_id else None,
        "location_id": str(run.location_id) if run.location_id else None,
        "sync_mode": run.sync_mode,
        "data_origin": run.data_origin,
        "status": run.status,
        "pages_fetched": run.pages_fetched,
        "reviews_created": run.reviews_created,
        "reviews_updated": run.reviews_updated,
        "replies_synced": run.replies_synced,
        "retry_count": run.retry_count,
        "rate_limit_hits": run.rate_limit_hits,
        "next_page_token": run.next_page_token,
        "error_message": run.error_message,
        "started_at": run.started_at.isoformat(),
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


# ---------------------------------------------------------------------------
# OAuth Connection, Token Refresh, Revocation & Reauthorization
# ---------------------------------------------------------------------------


@router.get("/oauth/start", summary="Start Google Business Profile OAuth 2.0 flow")
async def start_gbp_oauth(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    client_id: UUID | None = None,
    location_id: UUID | None = None,
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    res = await auth_service.start_google_gbp_integration_oauth(
        db,
        settings=settings,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        client_id=client_id,
        location_id=location_id,
    )
    await db.commit()
    return res


@router.post("/oauth/callback", summary="Complete GBP OAuth callback and store encrypted tokens")
async def complete_gbp_oauth(
    payload: GbpOAuthCallbackBody,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    integration = await auth_service.complete_google_gbp_integration_oauth(
        db,
        settings=settings,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        state=payload.state,
        code=payload.code,
        external_account_id=payload.external_account_id,
        request=request,
    )
    await db.commit()
    return _serialize_integration(integration)


@router.get("/integrations", summary="List tenant Google Business Profile integrations")
async def list_gbp_integrations(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(Integration)
            .where(
                Integration.tenant_id == principal.tenant_id,
                Integration.oauth_purpose == "google_business_profile",
            )
            .order_by(Integration.created_at.desc())
        )
    ).scalars().all()
    return {"items": [_serialize_integration(row) for row in rows]}


@router.post(
    "/integrations/{integration_id}/refresh-token",
    summary="Refresh OAuth access token using stored encrypted refresh token",
)
async def refresh_gbp_token(
    integration_id: UUID,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=integration_id
    )
    await gbp_sync_service.refresh_gbp_access_token(
        db,
        integration=integration,
        settings=settings,
        actor_user_id=principal.user_id,
        request=request,
    )
    await db.commit()
    return _serialize_integration(integration)


@router.post(
    "/integrations/{integration_id}/disconnect",
    summary="Revoke Google OAuth tokens and disconnect GBP integration",
)
async def disconnect_gbp_integration(
    integration_id: UUID,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=integration_id
    )
    result = await gbp_sync_service.revoke_and_disconnect_gbp(
        db,
        integration=integration,
        settings=settings,
        actor_user_id=principal.user_id,
        request=request,
    )
    await db.commit()
    return result


# ---------------------------------------------------------------------------
# Accounts, Accessible Locations, Verification & Location Selector
# ---------------------------------------------------------------------------


@router.get(
    "/integrations/{integration_id}/accounts",
    summary="List authorized Google Business Profile accounts",
)
async def get_gbp_accounts(
    integration_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_READ))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=integration_id
    )
    accounts = await gbp_sync_service.list_authorized_accounts(
        db, integration=integration, settings=settings
    )
    await db.commit()
    return {
        "integration_id": str(integration.id),
        "data_origin": integration.data_origin,
        "items": [acct.model_dump(mode="json") for acct in accounts],
    }


@router.get(
    "/integrations/{integration_id}/locations",
    summary="Discover accessible GBP locations with VoiceOfMerchant verification status",
)
async def discover_gbp_locations(
    integration_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_READ))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    account_name: str = Query(min_length=3),
    page_size: int = Query(default=50, ge=1, le=100),
    page_token: str | None = Query(default=None),
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=integration_id
    )
    res = await gbp_sync_service.list_accessible_locations(
        db,
        integration=integration,
        settings=settings,
        account_name=account_name,
        page_size=page_size,
        page_token=page_token,
    )
    await db.commit()
    return res


@router.post(
    "/integrations/{integration_id}/locations/connect",
    status_code=status.HTTP_201_CREATED,
    summary="Connect selected Google Business Profile locations to this tenant",
)
async def connect_selected_locations(
    integration_id: UUID,
    payload: ConnectLocationsBody,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_CREATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=integration_id
    )
    if payload.client_id is not None:
        client = (
            await db.execute(
                select(Client.id).where(
                    Client.id == payload.client_id,
                    Client.tenant_id == principal.tenant_id,
                )
            )
        ).scalar_one_or_none()
        if client is None:
            raise AuthorizationError("Referenced client_id does not belong to active tenant.")

    saved = await gbp_sync_service.connect_gbp_locations(
        db,
        tenant_id=principal.tenant_id,
        integration=integration,
        locations_to_connect=payload.locations,
        client_id=payload.client_id,
        actor_user_id=principal.user_id,
        request=request,
    )
    await db.commit()
    return {"connected_count": len(saved), "items": [_serialize_location(loc) for loc in saved]}


# ---------------------------------------------------------------------------
# Synchronization, Summaries, Paginated Reviews, Details, Replies & CSV Import
# ---------------------------------------------------------------------------


@router.post(
    "/locations/{location_id}/sync",
    summary="Synchronize reviews, owner replies, and summary for a connected location",
)
async def sync_location(
    location_id: UUID,
    payload: TriggerSyncBody,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_TRIAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    location = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise ResourceNotFoundError("Location", str(location_id))

    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=location.integration_id
    )
    try:
        run = await gbp_sync_service.sync_location_reviews(
            db,
            tenant_id=principal.tenant_id,
            location=location,
            integration=integration,
            settings=settings,
            sync_mode=payload.sync_mode,
            page_size=payload.page_size,
            max_pages=payload.max_pages,
            actor_user_id=principal.user_id,
            request=request,
        )
        await db.commit()
        return {
            "sync_run": _serialize_sync_run(run),
            "location": _serialize_location(location),
        }
    except Exception:
        await db.commit()
        raise


@router.get(
    "/locations/{location_id}/summary",
    summary="Retrieve review summary & verification metadata for a location",
)
async def get_location_summary(
    location_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    location = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise ResourceNotFoundError("Location", str(location_id))
    return {
        "location_id": str(location.id),
        "google_location_id": location.google_location_id,
        "name": location.name,
        "is_verified": location.is_verified,
        "verification_status": location.verification_status,
        "average_rating": float(location.review_average_rating)
        if location.review_average_rating is not None
        else 0.0,
        "review_count": location.review_total_count,
        "data_origin": location.data_origin,
        "is_real_google_data": location.data_origin == "google_gbp",
        "last_synced_at": location.last_synced_at.isoformat() if location.last_synced_at else None,
    }


@router.get("/reviews", summary="List synchronized tenant reviews with pagination and origin filter")
async def list_synced_reviews(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    location_id: Annotated[UUID | None, Query()] = None,
    data_origin: Annotated[
        Literal["google_gbp", "mock_provider", "csv_import", "manual"] | None, Query()
    ] = None,
    min_rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    max_rating: Annotated[int | None, Query(ge=1, le=5)] = None,
    has_reply: Annotated[bool | None, Query()] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    conditions = [Review.tenant_id == principal.tenant_id]
    if location_id is not None:
        conditions.append(Review.location_id == location_id)
    if data_origin is not None:
        conditions.append(Review.data_origin == data_origin)
    if min_rating is not None:
        conditions.append(Review.rating >= min_rating)
    if max_rating is not None:
        conditions.append(Review.rating <= max_rating)
    if has_reply is True:
        conditions.append(Review.owner_reply_text.is_not(None))
    elif has_reply is False:
        conditions.append(Review.owner_reply_text.is_(None))

    total = (
        await db.execute(select(func.count(Review.id)).where(*conditions))
    ).scalar_one()
    total_pages = max(1, math.ceil(total / page_size))
    safe_page = min(page, total_pages)
    offset = (safe_page - 1) * page_size

    rows = (
        await db.execute(
            select(Review)
            .where(*conditions)
            .order_by(Review.published_at.desc())
            .offset(offset)
            .limit(page_size)
        )
    ).scalars().all()

    return {
        "pagination": {
            "page": safe_page,
            "page_size": page_size,
            "total_items": total,
            "total_pages": total_pages,
        },
        "items": [_serialize_review(r) for r in rows],
    }


@router.get("/reviews/{review_id}", summary="Retrieve single review detail (with optional live GBP refresh)")
async def get_review_detail(
    review_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    refresh_from_google: bool = Query(default=False),
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    review = (
        await db.execute(
            select(Review).where(
                Review.id == review_id,
                Review.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Review", str(review_id))

    if refresh_from_google and review.integration_id is not None:
        integration = await gbp_sync_service.get_tenant_gbp_integration(
            db, tenant_id=principal.tenant_id, integration_id=review.integration_id
        )
        review = await gbp_sync_service.fetch_single_review_detail(
            db,
            tenant_id=principal.tenant_id,
            review=review,
            integration=integration,
            settings=settings,
        )
        await db.commit()

    return _serialize_review(review)


@router.put(
    "/reviews/{review_id}/reply",
    summary="Publish or update an approved owner reply via Google Business Profile Reviews API",
)
async def upsert_review_owner_reply(
    review_id: UUID,
    payload: PublishOwnerReplyBody,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_APPROVE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    review = (
        await db.execute(
            select(Review).where(
                Review.id == review_id,
                Review.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Review", str(review_id))

    integration = await gbp_sync_service.get_tenant_gbp_integration(
        db, tenant_id=principal.tenant_id, integration_id=review.integration_id
    )
    result = await gbp_sync_service.publish_approved_owner_reply(
        db,
        tenant_id=principal.tenant_id,
        review=review,
        integration=integration,
        settings=settings,
        reply_comment=payload.comment,
        actor_user_id=principal.user_id,
        approved=payload.approved,
        request=request,
    )
    await db.commit()
    return result


@router.post(
    "/locations/{location_id}/reviews",
    status_code=status.HTTP_201_CREATED,
    summary="Add a single real customer review manually for a location",
)
async def create_manual_review(
    location_id: UUID,
    payload: ManualReviewCreateBody,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_TRIAGE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    location = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise ResourceNotFoundError("Location", str(location_id))

    published_dt = utcnow()
    if payload.published_at:
        try:
            parsed = datetime.fromisoformat(payload.published_at)
            published_dt = parsed if parsed.tzinfo else parsed.replace(tzinfo=UTC)
        except ValueError:
            published_dt = utcnow()

    sentiment = (
        "positive"
        if payload.rating >= 4
        else "negative"
        if payload.rating <= 2
        else "neutral"
    )
    now = utcnow()
    review = Review(
        tenant_id=principal.tenant_id,
        location_id=location.id,
        platform=payload.platform,
        external_review_id=f"manual-{uuid4().hex[:16]}",
        data_origin="manual",
        reviewer_name=payload.reviewer_display_name.strip(),
        rating=payload.rating,
        body=payload.body.strip(),
        sentiment=sentiment,
        workflow_status="new",
        published_at=published_dt,
        external_updated_at=published_dt,
        last_synced_at=now,
    )
    db.add(review)
    await db.flush()

    stats = (
        await db.execute(
            select(func.count(Review.id), func.avg(Review.rating)).where(
                Review.tenant_id == principal.tenant_id,
                Review.location_id == location.id,
            )
        )
    ).one()
    location.review_total_count = int(stats[0] or 0)
    location.review_average_rating = (
        Decimal(str(round(float(stats[1]), 2))) if stats[1] is not None else None
    )
    location.last_synced_at = now

    await record_audit_event(
        db,
        action="review.manual_created",
        resource_type="review",
        resource_id=str(review.id),
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        request=request,
        details={"location_id": str(location.id), "rating": payload.rating},
    )
    await db.commit()
    await db.refresh(review)
    return _serialize_review(review)


@router.post(
    "/locations/{location_id}/import-csv",
    summary="Import reviews via CSV (clearly tagged data_origin=csv_import, deduplicated)",
)
async def import_location_csv(
    location_id: UUID,
    payload: CsvImportBody,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_TRIAGE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active tenant required.")
    location = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if location is None:
        raise ResourceNotFoundError("Location", str(location_id))

    result = await gbp_sync_service.import_csv_reviews_for_location(
        db,
        tenant_id=principal.tenant_id,
        location=location,
        csv_text=payload.csv_content,
        actor_user_id=principal.user_id,
        request=request,
    )
    await db.commit()
    return result


@router.get("/sync-runs", summary="Monitor background and failed review sync runs")
async def list_sync_runs(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    location_id: Annotated[UUID | None, Query()] = None,
    run_status: Annotated[str | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
) -> dict[str, Any]:
    conditions = [SyncRun.tenant_id == principal.tenant_id]
    if location_id is not None:
        conditions.append(SyncRun.location_id == location_id)
    if run_status is not None:
        conditions.append(SyncRun.status == run_status)

    rows = (
        await db.execute(
            select(SyncRun)
            .where(*conditions)
            .order_by(SyncRun.started_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {"items": [_serialize_sync_run(run) for run in rows]}
