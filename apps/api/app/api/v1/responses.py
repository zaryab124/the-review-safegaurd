"""Versioned Phase 6 AI Response Studio REST APIs (`/api/v1/responses/*`)."""
from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from ai_intelligence import (
    BrandVoiceConfig,
    ResponseLength,
    ResponseTone,
    scan_response_privacy_risks,
)
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ResourceNotFoundError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.models import ReviewResponse
from app.db.session import get_db_session
from app.services import response_studio_service

router = APIRouter(prefix="/responses", tags=["AI Response Studio"])


class BrandVoiceUpsertRequest(BaseModel):
    location_id: UUID | None = None
    brand_personality: str = Field(min_length=5, max_length=1000)
    preferred_language: str = Field(default="auto", min_length=2, max_length=16)
    communication_style: str = Field(min_length=5, max_length=1000)
    default_tone: ResponseTone = ResponseTone.PROFESSIONAL
    words_to_avoid: list[str] = Field(default_factory=list, max_length=100)
    customer_service_guidelines: str = Field(min_length=5, max_length=2500)
    support_contact_instruction: str = Field(
        default="reach out to our customer care team directly",
        min_length=3,
        max_length=300,
    )


class GenerateResponseRequest(BaseModel):
    tone: ResponseTone | None = None
    preferred_length: ResponseLength = ResponseLength.MEDIUM
    language_override: str | None = Field(default=None, max_length=16)


class UpdateResponseDraftRequest(BaseModel):
    draft_body: str | None = Field(default=None, min_length=5, max_length=4096)
    selected_length: ResponseLength | None = None
    tone: ResponseTone | None = None
    edit_note: str | None = Field(default=None, max_length=400)


class ApproveResponseRequest(BaseModel):
    human_reviewed_sensitive: bool = False
    approval_note: str | None = Field(default=None, max_length=500)


class PublishResponseRequest(BaseModel):
    publish_to_google: bool = True


class PrivacyCheckRequest(BaseModel):
    reply_text: str = Field(min_length=1, max_length=4096)
    location_id: UUID | None = None


@router.get(
    "/brand-voice",
    summary="Retrieve active tenant or location Brand Voice configuration",
)
async def get_brand_voice(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    location_id: Annotated[UUID | None, Query()] = None,
) -> dict[str, Any]:
    config, row = await response_studio_service.get_brand_voice_profile(
        session, tenant_id=principal.tenant_id, location_id=location_id
    )
    return response_studio_service.serialize_brand_voice(
        config, tenant_id=principal.tenant_id, row=row
    )


@router.put(
    "/brand-voice",
    summary="Configure Brand Voice personality, language, communication style, avoided words & guidelines",
)
async def update_brand_voice(
    payload: BrandVoiceUpsertRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    config = BrandVoiceConfig(
        brand_personality=payload.brand_personality,
        preferred_language=payload.preferred_language,
        communication_style=payload.communication_style,
        default_tone=payload.default_tone,
        words_to_avoid=payload.words_to_avoid,
        customer_service_guidelines=payload.customer_service_guidelines,
        support_contact_instruction=payload.support_contact_instruction,
    )
    saved = await response_studio_service.upsert_brand_voice_profile(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        config=config,
        location_id=payload.location_id,
    )
    await session.commit()
    return saved


@router.get(
    "/analytics",
    summary="Response rate, avg response time, unanswered reviews, sentiment & performance over time",
)
async def response_analytics(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await response_studio_service.compute_response_analytics(
        session, tenant_id=principal.tenant_id
    )


@router.post(
    "/privacy-check",
    summary="Run real-time privacy risk and brand avoided-word scan on proposed reply text",
)
async def privacy_check_reply(
    payload: PrivacyCheckRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    config, _ = await response_studio_service.get_brand_voice_profile(
        session, tenant_id=principal.tenant_id, location_id=payload.location_id
    )
    result = scan_response_privacy_risks(
        payload.reply_text, words_to_avoid=config.words_to_avoid
    )
    return result.model_dump(mode="json")


@router.post(
    "/reviews/{review_id}/generate",
    status_code=status.HTTP_201_CREATED,
    summary="Generate short, medium & detailed multilingual AI replies aligned with Brand Voice",
)
async def generate_response(
    review_id: UUID,
    payload: GenerateResponseRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    created = await response_studio_service.generate_review_response(
        session,
        tenant_id=principal.tenant_id,
        review_id=review_id,
        settings=settings,
        actor_user_id=principal.user_id,
        tone=payload.tone,
        preferred_length=payload.preferred_length,
        language_override=payload.language_override,
    )
    await session.commit()
    return created


@router.get(
    "",
    summary="List response drafts and published replies with versioned history",
)
async def list_responses(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    review_id: Annotated[UUID | None, Query()] = None,
    response_status: Annotated[
        Literal["draft", "approved", "published", "archived"] | None,
        Query(alias="status"),
    ] = None,
) -> dict[str, Any]:
    items = await response_studio_service.list_responses(
        session,
        tenant_id=principal.tenant_id,
        review_id=review_id,
        status_filter=response_status,
    )
    return {"count": len(items), "items": items}


@router.get(
    "/{response_id}",
    summary="Get a single response draft/published record with full edit & approval history",
)
async def get_response_detail(
    response_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    row = (
        await session.execute(
            select(ReviewResponse).where(
                ReviewResponse.id == response_id,
                ReviewResponse.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise ResourceNotFoundError("ReviewResponse", str(response_id))
    return await response_studio_service.serialize_response(
        session, tenant_id=principal.tenant_id, row=row
    )


@router.patch(
    "/{response_id}",
    summary="Edit response draft or switch variant length (auto re-runs privacy & repetition checks)",
)
async def edit_response_draft(
    response_id: UUID,
    payload: UpdateResponseDraftRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await response_studio_service.update_response_draft(
        session,
        tenant_id=principal.tenant_id,
        response_id=response_id,
        actor_user_id=principal.user_id,
        draft_body=payload.draft_body,
        selected_length=payload.selected_length,
        tone=payload.tone,
        edit_note=payload.edit_note,
    )
    await session.commit()
    return updated


@router.post(
    "/{response_id}/approve",
    summary="Human approval of response draft (blocks unresolved high-risk privacy leaks)",
)
async def approve_response(
    response_id: UUID,
    payload: ApproveResponseRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    try:
        approved = await response_studio_service.approve_response(
            session,
            tenant_id=principal.tenant_id,
            response_id=response_id,
            actor_user_id=principal.user_id,
            human_reviewed_sensitive=payload.human_reviewed_sensitive,
            approval_note=payload.approval_note,
        )
    except AppError:
        await session.commit()
        raise
    await session.commit()
    return approved


@router.post(
    "/{response_id}/publish",
    summary="Publish human-approved owner reply via official Google Business Profile API",
)
async def publish_response(
    response_id: UUID,
    payload: PublishResponseRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.RESPONSES_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    published = await response_studio_service.publish_response(
        session,
        tenant_id=principal.tenant_id,
        response_id=response_id,
        actor_user_id=principal.user_id,
        settings=settings,
        publish_to_google=payload.publish_to_google,
        request=request,
    )
    await session.commit()
    return published
