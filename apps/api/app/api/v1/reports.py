"""Versioned Phase 5 AI Report Preparation, 11-State Workflow & Reporting Analytics APIs."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel, Field
from reporting import ReportWorkflowState
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.session import get_db_session
from app.services import reporting_service

router = APIRouter(prefix="/reports", tags=["Reporting Center"])


class PrepareReportRequest(BaseModel):
    review_id: UUID
    business_name: str | None = Field(default=None, max_length=180)
    suspected_policy_category: str | None = Field(default=None, max_length=80)
    initial_status: Literal[
        "DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"
    ] = "DETECTED"


class UpdateReportDraftRequest(BaseModel):
    business_name: str | None = Field(default=None, min_length=2, max_length=180)
    google_location_label: str | None = Field(default=None, min_length=2, max_length=240)
    suspected_policy_category: str | None = Field(default=None, min_length=2, max_length=80)
    exact_content_supporting_concern: str | None = Field(default=None, min_length=2, max_length=4000)
    violation_explanation: str | None = Field(default=None, min_length=5, max_length=5000)
    missing_information: list[str] | None = None
    recommended_reporting_action: str | None = Field(default=None, min_length=2, max_length=500)
    executive_summary: str | None = Field(default=None, min_length=5, max_length=2000)
    edit_note: str | None = Field(default=None, max_length=400)


class TransitionReportRequest(BaseModel):
    target_status: ReportWorkflowState
    note: str | None = Field(default=None, max_length=500)


class ApproveReportRequest(BaseModel):
    approval_note: str | None = Field(default=None, max_length=500)


class RejectReportRequest(BaseModel):
    rejection_reason: str = Field(min_length=5, max_length=1000)
    target_status: Literal["NEEDS_EVIDENCE", "INVESTIGATING", "CLOSED"] = "NEEDS_EVIDENCE"


class RecordExternalSubmissionRequest(BaseModel):
    human_submission_confirmed: bool
    submitted_externally_at: datetime
    platform_case_id: str | None = Field(default=None, max_length=120)
    submission_note: str | None = Field(default=None, max_length=1000)


class RecordGoogleOutcomeRequest(BaseModel):
    outcome_status: Literal[
        "UNDER_REVIEW", "REMOVED", "NOT_REMOVED", "APPEALED", "CLOSED"
    ]
    google_response_summary: str = Field(min_length=3, max_length=3000)
    google_response_at: datetime | None = None
    appeal_notes: str | None = Field(default=None, max_length=2000)


@router.post(
    "/prepare",
    status_code=status.HTTP_201_CREATED,
    summary="Generate an 11-field AI-prepared report draft for a review",
)
async def prepare_report(
    payload: PrepareReportRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await reporting_service.prepare_ai_report(
        session,
        tenant_id=principal.tenant_id,
        review_id=payload.review_id,
        actor_user_id=principal.user_id,
        business_name_override=payload.business_name,
        suspected_policy_category_override=payload.suspected_policy_category,
        initial_status=ReportWorkflowState(payload.initial_status),
    )
    await session.commit()
    return created


@router.get(
    "",
    summary="List tenant reporting cases filterable by 11-state workflow status",
)
async def list_reports(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    workflow_status: Annotated[str | None, Query(alias="status")] = None,
) -> dict[str, Any]:
    items = await reporting_service.list_reports(
        session, tenant_id=principal.tenant_id, status_filter=workflow_status
    )
    return {"count": len(items), "items": items}


@router.get(
    "/analytics",
    summary="Reporting analytics across cases detected, approved, submitted, outcomes & resolution time",
)
async def reporting_analytics(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    summary = await reporting_service.compute_reporting_analytics(
        session, tenant_id=principal.tenant_id
    )
    return summary.model_dump(mode="json")


@router.get(
    "/{report_id}",
    summary="Retrieve full 11-field report dossier, linked evidence, Google guidance, and audit history",
)
async def get_report_detail(
    report_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    report = await reporting_service._require_tenant_report(
        session, tenant_id=principal.tenant_id, report_id=report_id
    )
    return await reporting_service.serialize_report_detail(
        session, tenant_id=principal.tenant_id, report=report
    )


@router.patch(
    "/{report_id}",
    summary="Edit report draft fields (increments draft_version and appends audit event)",
)
async def update_report_draft(
    report_id: UUID,
    payload: UpdateReportDraftRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.update_report_draft(
        session,
        tenant_id=principal.tenant_id,
        report_id=report_id,
        actor_user_id=principal.user_id,
        updates=payload.model_dump(exclude={"edit_note"}, exclude_none=True),
        edit_note=payload.edit_note,
    )
    await session.commit()
    return updated


@router.post(
    "/{report_id}/transition",
    summary="Advance report workflow state (validated against 11-state machine)",
)
async def transition_report(
    report_id: UUID,
    payload: TransitionReportRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.transition_report_state(
        session,
        tenant_id=principal.tenant_id,
        report_id=report_id,
        actor_user_id=principal.user_id,
        target_state=payload.target_status,
        note=payload.note,
    )
    await session.commit()
    return updated


@router.post(
    "/{report_id}/approve",
    summary="Human approval of a READY_FOR_APPROVAL report draft",
)
async def approve_report(
    report_id: UUID,
    payload: ApproveReportRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.approve_report(
        session,
        tenant_id=principal.tenant_id,
        report_id=report_id,
        actor_user_id=principal.user_id,
        approval_note=payload.approval_note,
    )
    await session.commit()
    return updated


@router.post(
    "/{report_id}/reject",
    summary="Human rejection of a report recommendation with mandatory reason",
)
async def reject_report(
    report_id: UUID,
    payload: RejectReportRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.reject_report(
        session,
        tenant_id=principal.tenant_id,
        report_id=report_id,
        actor_user_id=principal.user_id,
        rejection_reason=payload.rejection_reason,
        target_state=ReportWorkflowState(payload.target_status),
    )
    await session.commit()
    return updated


@router.post(
    "/{report_id}/record-submission",
    summary="Record explicit human-confirmed external submission via official Google portal",
)
async def record_submission(
    report_id: UUID,
    payload: RecordExternalSubmissionRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_SUBMIT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.record_external_submission(
        session,
        tenant_id=principal.tenant_id,
        report_id=report_id,
        actor_user_id=principal.user_id,
        human_submission_confirmed=payload.human_submission_confirmed,
        submitted_externally_at=payload.submitted_externally_at,
        platform_case_id=payload.platform_case_id,
        submission_note=payload.submission_note,
    )
    await session.commit()
    return updated


@router.post(
    "/{report_id}/record-outcome",
    summary="Record Google moderation response, outcome status, or appeal details",
)
async def record_outcome(
    report_id: UUID,
    payload: RecordGoogleOutcomeRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_SUBMIT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await reporting_service.record_google_outcome(
        session,
        tenant_id=principal.tenant_id,
        report_id=report_id,
        actor_user_id=principal.user_id,
        outcome_status=ReportWorkflowState(payload.outcome_status),
        google_response_summary=payload.google_response_summary,
        google_response_at=payload.google_response_at,
        appeal_notes=payload.appeal_notes,
    )
    await session.commit()
    return updated
