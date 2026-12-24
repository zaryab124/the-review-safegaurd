"""Versioned Phase 5 Evidence Management REST APIs (`/api/v1/evidence/*`).

Supports:
- Multipart screenshot & business document uploads with MIME/magic-byte/size/malware checks
- Structured transaction/appointment references and internal investigation notes
- Evidence source & date recording, review/report linking, and append-only evidence history
- Tenant-isolated, RBAC-gated file downloads (`X-Content-Type-Options: nosniff`)
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from pydantic import BaseModel, Field
from reporting import EvidenceKind, EvidenceRole
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.session import get_db_session
from app.services import reporting_service

router = APIRouter(prefix="/evidence", tags=["Evidence Management"])


class CreateStructuredEvidenceRequest(BaseModel):
    review_id: UUID
    report_id: UUID | None = None
    evidence_type: Literal[
        "transaction_reference",
        "appointment_reference",
        "investigation_note",
        "outcome_evidence",
    ]
    evidence_role: Literal["supporting", "outcome"] = "supporting"
    title: str = Field(min_length=2, max_length=180)
    summary: str = Field(min_length=3, max_length=3000)
    source_label: str = Field(default="internal_investigation", min_length=2, max_length=120)
    evidence_date: datetime | None = None
    reference_code: str | None = Field(default=None, max_length=120)


class UpdateEvidenceRequest(BaseModel):
    verification_status: Literal["pending", "verified", "rejected"] | None = None
    report_id: UUID | None = None
    note: str | None = Field(default=None, max_length=500)


@router.post(
    "/upload",
    status_code=status.HTTP_201_CREATED,
    summary="Upload supporting screenshot, business document, or outcome evidence file",
)
async def upload_evidence(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.EVIDENCE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
    file: Annotated[UploadFile, File(...)],
    review_id: Annotated[UUID, Form(...)],
    evidence_type: Annotated[
        Literal["screenshot", "business_document", "outcome_evidence"], Form(...)
    ] = "screenshot",
    evidence_role: Annotated[Literal["supporting", "outcome"], Form(...)] = "supporting",
    title: Annotated[str, Form(min_length=2, max_length=180)] = "Uploaded Evidence",
    summary: Annotated[str, Form(min_length=3, max_length=3000)] = "Supporting file attachment.",
    source_label: Annotated[str, Form(min_length=2, max_length=120)] = "business_owner",
    evidence_date: Annotated[datetime | None, Form()] = None,
    reference_code: Annotated[str | None, Form(max_length=120)] = None,
    report_id: Annotated[UUID | None, Form()] = None,
) -> dict[str, Any]:
    raw_bytes = await file.read()
    try:
        created = await reporting_service.upload_evidence_file(
            session,
            tenant_id=principal.tenant_id,
            review_id=review_id,
            actor_user_id=principal.user_id,
            settings=settings,
            filename=file.filename or "upload.bin",
            content_type=file.content_type or "application/octet-stream",
            data=raw_bytes,
            evidence_type=EvidenceKind(evidence_type),
            evidence_role=EvidenceRole(evidence_role),
            title=title,
            summary=summary,
            source_label=source_label,
            evidence_date=evidence_date,
            reference_code=reference_code,
            report_id=report_id,
        )
    except AppError:
        # Persist the denied security/validation audit log before re-raising
        await session.commit()
        raise
    await session.commit()
    return created


@router.post(
    "/records",
    status_code=status.HTTP_201_CREATED,
    summary="Add transaction/appointment reference or internal investigation note",
)
async def create_evidence_record(
    payload: CreateStructuredEvidenceRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.EVIDENCE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await reporting_service.create_structured_evidence(
        session,
        tenant_id=principal.tenant_id,
        review_id=payload.review_id,
        actor_user_id=principal.user_id,
        evidence_type=EvidenceKind(payload.evidence_type),
        evidence_role=EvidenceRole(payload.evidence_role),
        title=payload.title,
        summary=payload.summary,
        source_label=payload.source_label,
        evidence_date=payload.evidence_date,
        reference_code=payload.reference_code,
        report_id=payload.report_id,
    )
    await session.commit()
    return created


@router.get(
    "/reviews/{review_id}",
    summary="List evidence items and append-only history linked to a review",
)
async def list_review_evidence(
    review_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.EVIDENCE_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    report_id: Annotated[UUID | None, Query()] = None,
    evidence_role: Annotated[Literal["supporting", "outcome"] | None, Query()] = None,
) -> dict[str, Any]:
    items = await reporting_service.list_review_evidence(
        session,
        tenant_id=principal.tenant_id,
        review_id=review_id,
        report_id=report_id,
        evidence_role=evidence_role,
    )
    return {"review_id": str(review_id), "count": len(items), "items": items}


@router.get(
    "/{evidence_id}/history",
    summary="View append-only history for an evidence item",
)
async def get_evidence_history(
    evidence_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.EVIDENCE_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await reporting_service.get_evidence_history(
        session, tenant_id=principal.tenant_id, evidence_id=evidence_id
    )


@router.patch(
    "/{evidence_id}",
    summary="Verify, reject, or link an evidence item to a report",
)
async def update_evidence(
    evidence_id: UUID,
    payload: UpdateEvidenceRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.EVIDENCE_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.update_evidence_record(
        session,
        tenant_id=principal.tenant_id,
        evidence_id=evidence_id,
        actor_user_id=principal.user_id,
        verification_status=payload.verification_status,
        report_id=payload.report_id,
        note=payload.note,
    )
    await session.commit()
    return updated


@router.get(
    "/{evidence_id}/download",
    summary="Securely download a tenant-owned evidence file",
)
async def download_evidence(
    evidence_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.EVIDENCE_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Response:
    data, content_type, filename = await reporting_service.download_evidence_file(
        session,
        tenant_id=principal.tenant_id,
        evidence_id=evidence_id,
        actor_user_id=principal.user_id,
        settings=settings,
    )
    await session.commit()
    return Response(
        content=data,
        media_type=content_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )
