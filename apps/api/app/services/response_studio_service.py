"""Phase 6 DB-backed AI Response Studio Service connected to official Google GBP APIs."""
from __future__ import annotations

from collections import defaultdict
from datetime import UTC, datetime
from statistics import median
from typing import Any
from uuid import UUID

from ai_intelligence import (
    AiResponseStudioEngine,
    BrandVoiceConfig,
    ResponseCategory,
    ResponseGenerationRequest,
    ResponseLength,
    ResponseTone,
    assess_human_intervention,
    assess_response_repetition,
    scan_response_privacy_risks,
)
from fastapi import Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ResourceNotFoundError
from app.db.models import (
    AuditLog,
    BrandVoiceProfile,
    Location,
    ResponseEvent,
    Review,
    ReviewResponse,
    Tenant,
)
from app.services import gbp_sync_service, intelligence_service


def build_response_engine(settings: Settings) -> AiResponseStudioEngine:
    return AiResponseStudioEngine(
        mode=settings.ai_provider_mode,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
    )


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


# ---------------------------------------------------------------------------
# Brand Voice Management
# ---------------------------------------------------------------------------


async def get_brand_voice_profile(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    location_id: UUID | None = None,
) -> tuple[BrandVoiceConfig, BrandVoiceProfile | None]:
    row: BrandVoiceProfile | None = None
    if location_id is not None:
        row = (
            await session.execute(
                select(BrandVoiceProfile).where(
                    BrandVoiceProfile.tenant_id == tenant_id,
                    BrandVoiceProfile.location_id == location_id,
                )
            )
        ).scalar_one_or_none()
    if row is None:
        row = (
            await session.execute(
                select(BrandVoiceProfile).where(
                    BrandVoiceProfile.tenant_id == tenant_id,
                    BrandVoiceProfile.location_id.is_(None),
                )
            )
        ).scalar_one_or_none()
    if row is None:
        return BrandVoiceConfig(), None
    return (
        BrandVoiceConfig(
            brand_personality=row.brand_personality,
            preferred_language=row.preferred_language,
            communication_style=row.communication_style,
            default_tone=ResponseTone(row.default_tone),
            words_to_avoid=list(row.words_to_avoid or []),
            customer_service_guidelines=row.customer_service_guidelines,
            support_contact_instruction=row.support_contact_instruction,
        ),
        row,
    )


def serialize_brand_voice(
    config: BrandVoiceConfig,
    *,
    tenant_id: UUID,
    row: BrandVoiceProfile | None = None,
) -> dict[str, Any]:
    return {
        "id": str(row.id) if row else None,
        "tenant_id": str(tenant_id),
        "location_id": str(row.location_id) if (row and row.location_id) else None,
        **config.model_dump(mode="json"),
        "updated_at": row.updated_at.isoformat() if row else None,
    }


async def upsert_brand_voice_profile(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    actor_user_id: UUID | None,
    config: BrandVoiceConfig,
    location_id: UUID | None = None,
) -> dict[str, Any]:
    if location_id is not None:
        loc = (
            await session.execute(
                select(Location.id).where(
                    Location.id == location_id, Location.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if loc is None:
            raise ResourceNotFoundError("Location", str(location_id))

    stmt = select(BrandVoiceProfile).where(BrandVoiceProfile.tenant_id == tenant_id)
    stmt = (
        stmt.where(BrandVoiceProfile.location_id == location_id)
        if location_id is not None
        else stmt.where(BrandVoiceProfile.location_id.is_(None))
    )
    row = (await session.execute(stmt)).scalar_one_or_none()

    if row is None:
        row = BrandVoiceProfile(
            tenant_id=tenant_id,
            location_id=location_id,
            brand_personality=config.brand_personality.strip(),
            preferred_language=config.preferred_language.strip().lower(),
            communication_style=config.communication_style.strip(),
            default_tone=config.default_tone.value,
            words_to_avoid=[w.strip() for w in config.words_to_avoid if w.strip()],
            customer_service_guidelines=config.customer_service_guidelines.strip(),
            support_contact_instruction=config.support_contact_instruction.strip(),
        )
        session.add(row)
    else:
        row.brand_personality = config.brand_personality.strip()
        row.preferred_language = config.preferred_language.strip().lower()
        row.communication_style = config.communication_style.strip()
        row.default_tone = config.default_tone.value
        row.words_to_avoid = [w.strip() for w in config.words_to_avoid if w.strip()]
        row.customer_service_guidelines = config.customer_service_guidelines.strip()
        row.support_contact_instruction = config.support_contact_instruction.strip()

    await session.flush()
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="response_studio.brand_voice_updated",
            resource_type="brand_voice_profile",
            resource_id=str(row.id),
            outcome="success",
            details={
                "location_id": str(location_id) if location_id else None,
                "default_tone": row.default_tone,
                "preferred_language": row.preferred_language,
                "words_to_avoid_count": len(row.words_to_avoid or []),
            },
        )
    )
    await session.flush()
    resolved, _ = await get_brand_voice_profile(
        session, tenant_id=tenant_id, location_id=location_id
    )
    return serialize_brand_voice(resolved, tenant_id=tenant_id, row=row)


# ---------------------------------------------------------------------------
# Serialization Helpers
# ---------------------------------------------------------------------------


async def serialize_response(
    session: AsyncSession, *, tenant_id: UUID, row: ReviewResponse
) -> dict[str, Any]:
    review = (
        await session.execute(
            select(Review).where(Review.id == row.review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    location = (
        (
            await session.execute(
                select(Location).where(
                    Location.id == review.location_id, Location.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if review is not None
        else None
    )
    events = (
        await session.execute(
            select(ResponseEvent)
            .where(
                ResponseEvent.tenant_id == tenant_id,
                ResponseEvent.response_id == row.id,
            )
            .order_by(ResponseEvent.created_at.asc())
        )
    ).scalars().all()

    return {
        "id": str(row.id),
        "tenant_id": str(row.tenant_id),
        "review_id": str(row.review_id),
        "location_name": location.name if location else None,
        "google_review_id": review.google_review_id if review else None,
        "google_location_id": review.google_location_id if review else None,
        "reviewer_display_name": review.reviewer_name if review else None,
        "star_rating": review.rating if review else None,
        "review_sentiment": review.sentiment if review else None,
        "original_review_text": review.body if review else "",
        "response_category": row.response_category,
        "tone": row.tone,
        "selected_length": row.selected_length,
        "language_code": row.language_code,
        "variants": {
            "short": row.short_variant or row.draft_body,
            "medium": row.medium_variant or row.draft_body,
            "detailed": row.detailed_variant or row.draft_body,
        },
        "draft_body": row.draft_body,
        "draft_version": row.draft_version,
        "published_body": row.published_body,
        "status": row.status,
        "requires_human_intervention": row.requires_human_intervention,
        "sensitivity_flags": list(row.sensitivity_flags or []),
        "intervention_reasons": list(row.intervention_reasons or []),
        "human_reviewed_sensitive": row.human_reviewed_sensitive,
        "privacy_risk_detected": row.privacy_risk_detected,
        "privacy_findings": list(row.privacy_findings or []),
        "avoided_words_found": list(row.avoided_words_found or []),
        "uniqueness_score": row.uniqueness_score,
        "google_reply_synced": row.google_reply_synced,
        "google_moderation_status": row.google_moderation_status,
        "model_name": row.model_name,
        "adapter_mode": row.adapter_mode,
        "approved_by_user_id": str(row.approved_by_user_id) if row.approved_by_user_id else None,
        "approved_at": row.approved_at.isoformat() if row.approved_at else None,
        "published_at": row.published_at.isoformat() if row.published_at else None,
        "created_at": row.created_at.isoformat(),
        "updated_at": row.updated_at.isoformat(),
        "history": [
            {
                "id": str(e.id),
                "event_type": e.event_type,
                "draft_version": e.draft_version,
                "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
                "note": e.note,
                "metadata": e.metadata_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


async def _get_recent_tenant_replies(
    session: AsyncSession, *, tenant_id: UUID, exclude_response_id: UUID | None = None
) -> list[str]:
    stmt = (
        select(ReviewResponse.published_body, ReviewResponse.draft_body)
        .where(ReviewResponse.tenant_id == tenant_id)
        .order_by(ReviewResponse.created_at.desc())
        .limit(12)
    )
    if exclude_response_id is not None:
        stmt = stmt.where(ReviewResponse.id != exclude_response_id)
    rows = (await session.execute(stmt)).all()
    return [pub or draft for pub, draft in rows if (pub or draft)]


# ---------------------------------------------------------------------------
# Generation, Editing, Privacy Re-Scanning, Approval & Official GBP Publishing
# ---------------------------------------------------------------------------


async def generate_review_response(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
    settings: Settings,
    actor_user_id: UUID | None,
    tone: ResponseTone | None = None,
    preferred_length: ResponseLength = ResponseLength.MEDIUM,
    language_override: str | None = None,
    engine_override: AiResponseStudioEngine | None = None,
) -> dict[str, Any]:
    review = (
        await session.execute(
            select(Review).where(Review.id == review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Review", str(review_id))

    await intelligence_service.assert_tenant_ai_budget(session, tenant_id=tenant_id)

    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    location = (
        await session.execute(
            select(Location).where(
                Location.id == review.location_id, Location.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()

    brand_voice, _ = await get_brand_voice_profile(
        session, tenant_id=tenant_id, location_id=review.location_id
    )
    recent_replies = await _get_recent_tenant_replies(session, tenant_id=tenant_id)

    req = ResponseGenerationRequest(
        tenant_id=tenant_id,
        review_id=str(review.id),
        business_name=tenant.name if tenant else "Our Team",
        location_name=location.name if location else None,
        reviewer_display_name=review.reviewer_name,
        rating=review.rating,
        review_text=(review.body or f"{review.rating}-star rating without written comment."),
        tone=tone,
        preferred_length=preferred_length,
        language_override=language_override,
        brand_voice=brand_voice,
        recent_replies=recent_replies,
    )

    engine = engine_override or build_response_engine(settings)
    generated = await engine.generate(req)

    row = ReviewResponse(
        tenant_id=tenant_id,
        review_id=review.id,
        author_user_id=actor_user_id,
        response_category=generated.response_category.value,
        tone=generated.tone.value,
        selected_length=generated.preferred_length.value,
        language_code=generated.target_language,
        short_variant=generated.variants.short,
        medium_variant=generated.variants.medium,
        detailed_variant=generated.variants.detailed,
        draft_body=generated.selected_reply,
        draft_version=1,
        status="draft",
        requires_human_intervention=generated.human_intervention.requires_human_intervention,
        sensitivity_flags=generated.human_intervention.sensitivity_flags,
        intervention_reasons=generated.human_intervention.reasons,
        privacy_risk_detected=generated.privacy_scan.privacy_risk_detected,
        privacy_findings=[f.model_dump(mode="json") for f in generated.privacy_scan.findings],
        avoided_words_found=generated.privacy_scan.avoided_words_found,
        uniqueness_score=generated.repetition.uniqueness_score,
        human_reviewed_sensitive=False,
        model_name=generated.model_name,
        adapter_mode=generated.adapter_mode,
    )
    session.add(row)
    await session.flush()

    session.add(
        ResponseEvent(
            tenant_id=tenant_id,
            response_id=row.id,
            review_id=review.id,
            actor_user_id=actor_user_id,
            event_type="draft_generated",
            draft_version=1,
            note=(
                f"Generated {generated.tone.value} {generated.target_language.upper()} reply "
                f"variants ({generated.response_category.value})."
            ),
            metadata_json={
                "category": generated.response_category.value,
                "uniqueness_score": generated.repetition.uniqueness_score,
                "requires_human_intervention": generated.human_intervention.requires_human_intervention,
                "privacy_risk_detected": generated.privacy_scan.privacy_risk_detected,
            },
        )
    )

    await intelligence_service.record_ai_usage(
        session,
        tenant_id=tenant_id,
        token_usage=generated.token_usage,
        review_id=str(review.id),
        prompt_version="response-studio-v1",
        model_name=generated.model_name,
    )

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="response_studio.draft_generated",
            resource_type="response",
            resource_id=str(row.id),
            outcome="success",
            details={
                "review_id": str(review.id),
                "category": generated.response_category.value,
                "tone": generated.tone.value,
                "language": generated.target_language,
                "requires_human_intervention": generated.human_intervention.requires_human_intervention,
            },
        )
    )
    await session.flush()
    return await serialize_response(session, tenant_id=tenant_id, row=row)


async def update_response_draft(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    response_id: UUID,
    actor_user_id: UUID | None,
    draft_body: str | None = None,
    selected_length: ResponseLength | None = None,
    tone: ResponseTone | None = None,
    edit_note: str | None = None,
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(ReviewResponse).where(
                ReviewResponse.id == response_id, ReviewResponse.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("ReviewResponse", str(response_id))
    if row.status == "published":
        raise AppError(
            code="RESPONSE_ALREADY_PUBLISHED",
            message="Published responses cannot be edited directly; generate a new reply revision.",
            status_code=status.HTTP_409_CONFLICT,
        )

    review = (
        await session.execute(
            select(Review).where(Review.id == row.review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one()
    brand_voice, _ = await get_brand_voice_profile(
        session, tenant_id=tenant_id, location_id=review.location_id
    )

    if selected_length is not None:
        row.selected_length = selected_length.value
        if draft_body is None:
            variant_text = getattr(row, f"{selected_length.value}_variant", None)
            if variant_text:
                draft_body = variant_text

    if tone is not None:
        row.tone = tone.value
    if draft_body is not None:
        row.draft_body = draft_body.strip()

    # Re-scan privacy risks, brand avoided words, human intervention & repetition on every edit
    privacy = scan_response_privacy_risks(
        row.draft_body, words_to_avoid=brand_voice.words_to_avoid
    )
    intervention = assess_human_intervention(
        review_text=review.body or "",
        rating=review.rating,
        response_category=ResponseCategory(row.response_category),
        privacy_scan=privacy,
    )
    recent_replies = await _get_recent_tenant_replies(
        session, tenant_id=tenant_id, exclude_response_id=row.id
    )
    rep = assess_response_repetition(row.draft_body, recent_replies)

    row.privacy_risk_detected = privacy.privacy_risk_detected
    row.privacy_findings = [f.model_dump(mode="json") for f in privacy.findings]
    row.avoided_words_found = privacy.avoided_words_found
    row.requires_human_intervention = intervention.requires_human_intervention
    row.sensitivity_flags = intervention.sensitivity_flags
    row.intervention_reasons = intervention.reasons
    row.uniqueness_score = rep.uniqueness_score
    row.draft_version += 1

    # Editing an approved draft resets approval so human must re-approve edited text
    if row.status == "approved":
        row.status = "draft"
        row.approved_at = None
        row.approved_by_user_id = None
        row.human_reviewed_sensitive = False

    session.add(
        ResponseEvent(
            tenant_id=tenant_id,
            response_id=row.id,
            review_id=row.review_id,
            actor_user_id=actor_user_id,
            event_type="draft_edited",
            draft_version=row.draft_version,
            note=edit_note or f"Edited draft to v{row.draft_version}.",
            metadata_json={
                "privacy_risk_detected": privacy.privacy_risk_detected,
                "avoided_words_found": privacy.avoided_words_found,
                "uniqueness_score": rep.uniqueness_score,
            },
        )
    )
    await session.flush()
    return await serialize_response(session, tenant_id=tenant_id, row=row)


async def approve_response(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    response_id: UUID,
    actor_user_id: UUID,
    human_reviewed_sensitive: bool = False,
    approval_note: str | None = None,
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(ReviewResponse).where(
                ReviewResponse.id == response_id, ReviewResponse.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("ReviewResponse", str(response_id))
    if row.status == "published":
        raise AppError(
            code="RESPONSE_ALREADY_PUBLISHED",
            message="This response has already been published.",
            status_code=status.HTTP_409_CONFLICT,
        )

    review = (
        await session.execute(
            select(Review).where(Review.id == row.review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one()
    brand_voice, _ = await get_brand_voice_profile(
        session, tenant_id=tenant_id, location_id=review.location_id
    )

    privacy = scan_response_privacy_risks(
        row.draft_body, words_to_avoid=brand_voice.words_to_avoid
    )
    row.privacy_risk_detected = privacy.privacy_risk_detected
    row.privacy_findings = [f.model_dump(mode="json") for f in privacy.findings]
    row.avoided_words_found = privacy.avoided_words_found

    if privacy.has_blocking_high_risk:
        session.add(
            ResponseEvent(
                tenant_id=tenant_id,
                response_id=row.id,
                review_id=row.review_id,
                actor_user_id=actor_user_id,
                event_type="privacy_check_blocked",
                draft_version=row.draft_version,
                note="Blocked approval due to high-severity privacy risk in proposed reply.",
                metadata_json={"findings": row.privacy_findings},
            )
        )
        await session.flush()
        raise AppError(
            code="PRIVACY_RISK_BLOCKED",
            message=(
                "Proposed response contains personal, medical, or account privacy risks "
                "and cannot be approved until redacted."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            details={"findings": row.privacy_findings},
        )

    if row.requires_human_intervention and not human_reviewed_sensitive:
        raise AppError(
            code="SENSITIVE_REVIEW_CONFIRMATION_REQUIRED",
            message=(
                "This review involves a sensitive dispute, threat, personal data, or serious "
                "allegation. Explicit human review confirmation (human_reviewed_sensitive=true) "
                "is required before approval."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
            details={
                "sensitivity_flags": row.sensitivity_flags,
                "intervention_reasons": row.intervention_reasons,
            },
        )

    now = datetime.now(UTC)
    row.status = "approved"
    row.approved_by_user_id = actor_user_id
    row.approved_at = now
    row.human_reviewed_sensitive = human_reviewed_sensitive or not row.requires_human_intervention

    session.add(
        ResponseEvent(
            tenant_id=tenant_id,
            response_id=row.id,
            review_id=row.review_id,
            actor_user_id=actor_user_id,
            event_type="response_approved",
            draft_version=row.draft_version,
            note=approval_note or "Authorized reviewer approved response draft for publication.",
            metadata_json={"human_reviewed_sensitive": row.human_reviewed_sensitive},
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="response_studio.approved",
            resource_type="response",
            resource_id=str(row.id),
            outcome="success",
            details={
                "review_id": str(row.review_id),
                "draft_version": row.draft_version,
                "requires_human_intervention": row.requires_human_intervention,
            },
        )
    )
    await session.flush()
    return await serialize_response(session, tenant_id=tenant_id, row=row)


async def publish_response(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    response_id: UUID,
    actor_user_id: UUID,
    settings: Settings,
    publish_to_google: bool = True,
    request: Request | None = None,
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(ReviewResponse).where(
                ReviewResponse.id == response_id, ReviewResponse.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("ReviewResponse", str(response_id))

    if row.status != "approved" or row.approved_by_user_id is None:
        raise AppError(
            code="HUMAN_APPROVAL_REQUIRED",
            message=(
                "Responses must be explicitly approved by an authorized human before publishing."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if row.requires_human_intervention and not row.human_reviewed_sensitive:
        raise AppError(
            code="HUMAN_APPROVAL_REQUIRED_FOR_SENSITIVE",
            message=(
                "Sensitive responses involving legal disputes, personal data, threats, or "
                "serious allegations can never be published without explicit human review approval."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    review = (
        await session.execute(
            select(Review).where(Review.id == row.review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one()
    brand_voice, _ = await get_brand_voice_profile(
        session, tenant_id=tenant_id, location_id=review.location_id
    )

    privacy = scan_response_privacy_risks(
        row.draft_body, words_to_avoid=brand_voice.words_to_avoid
    )
    if privacy.has_blocking_high_risk:
        raise AppError(
            code="PRIVACY_RISK_BLOCKED",
            message="High-severity privacy risk detected at publish time; redact before publishing.",
            status_code=status.HTTP_400_BAD_REQUEST,
            details={"findings": [f.model_dump(mode="json") for f in privacy.findings]},
        )

    if publish_to_google:
        integration = await gbp_sync_service.get_tenant_gbp_integration(
            session, tenant_id=tenant_id, integration_id=review.integration_id
        )
        pub_result = await gbp_sync_service.publish_approved_owner_reply(
            session,
            tenant_id=tenant_id,
            review=review,
            integration=integration,
            settings=settings,
            reply_comment=row.draft_body,
            actor_user_id=actor_user_id,
            approved=True,
            existing_response=row,
            request=request,
        )
        session.add(
            ResponseEvent(
                tenant_id=tenant_id,
                response_id=row.id,
                review_id=row.review_id,
                actor_user_id=actor_user_id,
                event_type="published_to_google",
                draft_version=row.draft_version,
                note="Published approved owner reply via official Google Business Profile Reviews API.",
                metadata_json=pub_result,
            )
        )
    else:
        now = datetime.now(UTC)
        row.published_body = row.draft_body
        row.status = "published"
        row.published_at = now
        review.owner_reply_text = row.draft_body
        review.owner_reply_updated_at = now
        session.add(
            ResponseEvent(
                tenant_id=tenant_id,
                response_id=row.id,
                review_id=row.review_id,
                actor_user_id=actor_user_id,
                event_type="published_locally",
                draft_version=row.draft_version,
                note="Marked approved reply as published (no GBP API sync requested).",
            )
        )

    await session.flush()
    return await serialize_response(session, tenant_id=tenant_id, row=row)


async def list_responses(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID | None = None,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(ReviewResponse)
        .where(ReviewResponse.tenant_id == tenant_id)
        .order_by(ReviewResponse.updated_at.desc())
    )
    if review_id is not None:
        stmt = stmt.where(ReviewResponse.review_id == review_id)
    if status_filter is not None:
        stmt = stmt.where(ReviewResponse.status == status_filter)
    rows = (await session.execute(stmt)).scalars().all()
    return [await serialize_response(session, tenant_id=tenant_id, row=r) for r in rows]


# ---------------------------------------------------------------------------
# Response Analytics
# ---------------------------------------------------------------------------


async def compute_response_analytics(
    session: AsyncSession, *, tenant_id: UUID
) -> dict[str, Any]:
    reviews = (
        await session.execute(
            select(Review)
            .where(Review.tenant_id == tenant_id)
            .order_by(Review.published_at.asc())
        )
    ).scalars().all()
    responses = (
        await session.execute(
            select(ReviewResponse).where(ReviewResponse.tenant_id == tenant_id)
        )
    ).scalars().all()

    total_reviews = len(reviews)
    answered_reviews = [r for r in reviews if bool((r.owner_reply_text or "").strip())]
    unanswered = [r for r in reviews if not bool((r.owner_reply_text or "").strip())]

    response_rate_pct = (
        round((len(answered_reviews) / total_reviews) * 100.0, 1)
        if total_reviews > 0
        else 0.0
    )

    response_hours: list[float] = []
    sentiment_counts: dict[str, int] = {"positive": 0, "neutral": 0, "negative": 0}
    period_buckets: dict[str, dict[str, Any]] = defaultdict(
        lambda: {"reviews_received": 0, "responses_published": 0, "hours": []}
    )

    for rev in reviews:
        day_key = _ensure_utc(rev.published_at).strftime("%Y-%m-%d")
        bucket = period_buckets[day_key]
        bucket["reviews_received"] += 1
        if rev.owner_reply_text and rev.owner_reply_text.strip():
            bucket["responses_published"] += 1
            sentiment_counts[rev.sentiment] = sentiment_counts.get(rev.sentiment, 0) + 1
            if rev.owner_reply_updated_at is not None:
                delta_h = (
                    _ensure_utc(rev.owner_reply_updated_at) - _ensure_utc(rev.published_at)
                ).total_seconds() / 3600.0
                clamped = max(0.0, round(delta_h, 2))
                response_hours.append(clamped)
                bucket["hours"].append(clamped)

    tone_breakdown: dict[str, int] = {t.value: 0 for t in ResponseTone}
    category_breakdown: dict[str, int] = {c.value: 0 for c in ResponseCategory}
    sensitive_held = 0
    privacy_flagged = 0
    for resp in responses:
        if resp.tone in tone_breakdown:
            tone_breakdown[resp.tone] += 1
        if resp.response_category in category_breakdown:
            category_breakdown[resp.response_category] += 1
        if resp.requires_human_intervention and resp.status != "published":
            sensitive_held += 1
        if resp.privacy_risk_detected:
            privacy_flagged += 1

    performance_series = []
    for period_key in sorted(period_buckets.keys()):
        b = period_buckets[period_key]
        rate = (
            round((b["responses_published"] / b["reviews_received"]) * 100.0, 1)
            if b["reviews_received"] > 0
            else 0.0
        )
        avg_h = round(sum(b["hours"]) / len(b["hours"]), 2) if b["hours"] else None
        performance_series.append(
            {
                "period": period_key,
                "reviews_received": b["reviews_received"],
                "responses_published": b["responses_published"],
                "response_rate_pct": rate,
                "avg_response_time_hours": avg_h,
            }
        )

    return {
        "total_reviews": total_reviews,
        "answered_reviews": len(answered_reviews),
        "unanswered_reviews": len(unanswered),
        "response_rate_pct": response_rate_pct,
        "avg_response_time_hours": (
            round(sum(response_hours) / len(response_hours), 2) if response_hours else None
        ),
        "median_response_time_hours": (
            round(float(median(response_hours)), 2) if response_hours else None
        ),
        "response_sentiment": sentiment_counts,
        "tone_breakdown": tone_breakdown,
        "category_breakdown": category_breakdown,
        "sensitive_held_for_human_approval": sensitive_held,
        "privacy_risks_flagged": privacy_flagged,
        "performance_over_time": performance_series,
        "oldest_unanswered_reviews": [
            {
                "review_id": str(r.id),
                "reviewer_display_name": r.reviewer_name,
                "star_rating": r.rating,
                "sentiment": r.sentiment,
                "published_at": r.published_at.isoformat(),
                "excerpt": (r.body or "")[:140],
            }
            for r in unanswered[:5]
        ],
    }
