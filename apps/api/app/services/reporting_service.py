"""Phase 5 Evidence Management, AI Report Preparation, 11-State Workflow & Reporting Analytics."""
from __future__ import annotations

from datetime import UTC, datetime
from statistics import median
from typing import Any
from uuid import UUID

from fastapi import status
from reporting import (
    EvidenceKind,
    EvidenceRole,
    MalwareScanVerdict,
    ReportDraftingService,
    ReportingAnalyticsSummary,
    ReportWorkflowState,
    SupportingEvidenceSummary,
    build_google_reporting_guidance,
    parse_workflow_state,
    validate_and_scan_evidence_file,
    validate_report_transition,
)
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ResourceNotFoundError
from app.db.models import (
    AuditLog,
    Evidence,
    EvidenceEvent,
    Location,
    Report,
    ReportEvent,
    Review,
    ReviewAnalysis,
    Tenant,
)
from app.services.evidence_storage import get_evidence_storage

_LOCKED_EDIT_STATES = frozenset(
    {
        ReportWorkflowState.SUBMITTED_EXTERNALLY,
        ReportWorkflowState.UNDER_REVIEW,
        ReportWorkflowState.REMOVED,
        ReportWorkflowState.CLOSED,
    }
)


def serialize_evidence(
    ev: Evidence, *, events: list[EvidenceEvent] | None = None
) -> dict[str, Any]:
    return {
        "id": str(ev.id),
        "tenant_id": str(ev.tenant_id),
        "review_id": str(ev.review_id),
        "report_id": str(ev.report_id) if ev.report_id else None,
        "uploaded_by_user_id": str(ev.uploaded_by_user_id) if ev.uploaded_by_user_id else None,
        "evidence_type": ev.evidence_type,
        "evidence_role": ev.evidence_role,
        "title": ev.title,
        "summary": ev.summary,
        "source_label": ev.source_label,
        "evidence_date": ev.evidence_date.isoformat() if ev.evidence_date else None,
        "reference_code": ev.reference_code,
        "original_filename": ev.original_filename,
        "content_type": ev.content_type,
        "file_size_bytes": ev.file_size_bytes,
        "has_file": bool(ev.storage_uri),
        "checksum_sha256": ev.checksum_sha256,
        "malware_scan_status": ev.malware_scan_status,
        "malware_scan_details": ev.malware_scan_details,
        "verification_status": ev.verification_status,
        "created_at": ev.created_at.isoformat(),
        "updated_at": ev.updated_at.isoformat(),
        "history": [
            {
                "id": str(e.id),
                "event_type": e.event_type,
                "actor_user_id": str(e.actor_user_id) if e.actor_user_id else None,
                "note": e.note,
                "metadata": e.metadata_json,
                "created_at": e.created_at.isoformat(),
            }
            for e in (events or [])
        ],
    }


def _to_supporting_summary(ev: Evidence) -> SupportingEvidenceSummary:
    return SupportingEvidenceSummary(
        evidence_id=str(ev.id),
        evidence_type=ev.evidence_type,
        evidence_role=EvidenceRole(ev.evidence_role),
        title=ev.title,
        summary=ev.summary,
        source_label=ev.source_label,
        evidence_date=ev.evidence_date,
        reference_code=ev.reference_code,
        verification_status=ev.verification_status,
        malware_scan_status=ev.malware_scan_status,
        original_filename=ev.original_filename,
    )


async def _require_tenant_review(
    session: AsyncSession, *, tenant_id: UUID, review_id: UUID
) -> Review:
    review = (
        await session.execute(
            select(Review).where(Review.id == review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Review", str(review_id))
    return review


async def _require_tenant_report(
    session: AsyncSession, *, tenant_id: UUID, report_id: UUID
) -> Report:
    report = (
        await session.execute(
            select(Report).where(Report.id == report_id, Report.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if report is None:
        raise ResourceNotFoundError("Report", str(report_id))
    return report


# ---------------------------------------------------------------------------
# Evidence Management (Uploads, Malware Scan, Structured Records, History)
# ---------------------------------------------------------------------------


async def upload_evidence_file(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
    actor_user_id: UUID | None,
    settings: Settings,
    filename: str,
    content_type: str,
    data: bytes,
    evidence_type: EvidenceKind,
    evidence_role: EvidenceRole,
    title: str,
    summary: str,
    source_label: str = "business_owner",
    evidence_date: datetime | None = None,
    reference_code: str | None = None,
    report_id: UUID | None = None,
) -> dict[str, Any]:
    await _require_tenant_review(session, tenant_id=tenant_id, review_id=review_id)
    if report_id is not None:
        rep = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
        if rep.review_id != review_id:
            raise AppError(
                code="EVIDENCE_REPORT_MISMATCH",
                message="The specified report_id does not belong to the target review_id.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    validation = validate_and_scan_evidence_file(
        filename=filename,
        content_type=content_type,
        data=data,
        max_size_bytes=settings.evidence_max_file_size_bytes,
        require_image_only=(evidence_type == EvidenceKind.SCREENSHOT),
    )

    if not validation.valid:
        session.add(
            AuditLog(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="evidence.upload_blocked",
                resource_type="review",
                resource_id=str(review_id),
                outcome="denied",
                details={
                    "filename": filename,
                    "content_type": content_type,
                    "file_size_bytes": len(data),
                    "scan_verdict": validation.scan_verdict.value,
                    "findings": validation.findings,
                },
            )
        )
        await session.flush()
        error_code = (
            "EVIDENCE_MALWARE_RISK"
            if validation.scan_verdict == MalwareScanVerdict.QUARANTINED
            else "EVIDENCE_VALIDATION_FAILED"
        )
        raise AppError(
            code=error_code,
            message="; ".join(validation.findings),
            status_code=status.HTTP_400_BAD_REQUEST,
            details=validation.model_dump(mode="json"),
        )

    storage = get_evidence_storage(settings)
    storage_uri = storage.save_bytes(
        tenant_id=tenant_id,
        review_id=review_id,
        sanitized_filename=validation.sanitized_filename,
        data=data,
    )

    ev = Evidence(
        tenant_id=tenant_id,
        review_id=review_id,
        report_id=report_id,
        uploaded_by_user_id=actor_user_id,
        evidence_type=evidence_type.value,
        evidence_role=evidence_role.value,
        title=title.strip(),
        summary=summary.strip(),
        source_label=source_label.strip() or "business_owner",
        evidence_date=evidence_date or datetime.now(UTC),
        reference_code=reference_code.strip() if reference_code else None,
        original_filename=validation.sanitized_filename,
        content_type=validation.content_type,
        file_size_bytes=validation.file_size_bytes,
        storage_uri=storage_uri,
        checksum_sha256=validation.sha256_checksum,
        malware_scan_status=validation.scan_verdict.value,
        malware_scan_details="Passed file signature, size, and active-content malware scan.",
        verification_status="pending",
    )
    session.add(ev)
    await session.flush()

    ev_event = EvidenceEvent(
        tenant_id=tenant_id,
        evidence_id=ev.id,
        review_id=review_id,
        actor_user_id=actor_user_id,
        event_type="file_uploaded",
        note=f"Uploaded {validation.sanitized_filename} ({validation.file_size_bytes} bytes, scan=clean).",
        metadata_json={
            "sha256": validation.sha256_checksum,
            "content_type": validation.content_type,
            "evidence_role": evidence_role.value,
            "report_id": str(report_id) if report_id else None,
        },
    )
    session.add(ev_event)

    if report_id is not None:
        session.add(
            ReportEvent(
                tenant_id=tenant_id,
                report_id=report_id,
                actor_user_id=actor_user_id,
                event_type=(
                    "outcome_evidence_uploaded"
                    if evidence_role == EvidenceRole.OUTCOME
                    else "supporting_evidence_attached"
                ),
                note=f"Attached evidence file '{ev.title}' ({validation.sanitized_filename}).",
                metadata_json={"evidence_id": str(ev.id), "evidence_role": evidence_role.value},
            )
        )

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="evidence.file_uploaded",
            resource_type="evidence",
            resource_id=str(ev.id),
            outcome="success",
            details={
                "review_id": str(review_id),
                "report_id": str(report_id) if report_id else None,
                "evidence_type": evidence_type.value,
                "evidence_role": evidence_role.value,
                "sha256": validation.sha256_checksum,
                "file_size_bytes": validation.file_size_bytes,
            },
        )
    )
    await session.flush()
    return serialize_evidence(ev, events=[ev_event])


async def create_structured_evidence(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
    actor_user_id: UUID | None,
    evidence_type: EvidenceKind,
    evidence_role: EvidenceRole,
    title: str,
    summary: str,
    source_label: str,
    evidence_date: datetime | None = None,
    reference_code: str | None = None,
    report_id: UUID | None = None,
) -> dict[str, Any]:
    await _require_tenant_review(session, tenant_id=tenant_id, review_id=review_id)
    if report_id is not None:
        rep = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
        if rep.review_id != review_id:
            raise AppError(
                code="EVIDENCE_REPORT_MISMATCH",
                message="The specified report_id does not belong to the target review_id.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

    ev = Evidence(
        tenant_id=tenant_id,
        review_id=review_id,
        report_id=report_id,
        uploaded_by_user_id=actor_user_id,
        evidence_type=evidence_type.value,
        evidence_role=evidence_role.value,
        title=title.strip(),
        summary=summary.strip(),
        source_label=source_label.strip() or "internal_investigation",
        evidence_date=evidence_date or datetime.now(UTC),
        reference_code=reference_code.strip() if reference_code else None,
        malware_scan_status=MalwareScanVerdict.NOT_APPLICABLE.value,
        verification_status="verified"
        if evidence_type
        in {EvidenceKind.TRANSACTION_REFERENCE, EvidenceKind.APPOINTMENT_REFERENCE}
        else "pending",
    )
    session.add(ev)
    await session.flush()

    ev_event = EvidenceEvent(
        tenant_id=tenant_id,
        evidence_id=ev.id,
        review_id=review_id,
        actor_user_id=actor_user_id,
        event_type="record_created",
        note=f"Added {evidence_type.value} from source '{ev.source_label}'.",
        metadata_json={
            "reference_code": ev.reference_code,
            "evidence_role": evidence_role.value,
            "report_id": str(report_id) if report_id else None,
        },
    )
    session.add(ev_event)

    if report_id is not None:
        session.add(
            ReportEvent(
                tenant_id=tenant_id,
                report_id=report_id,
                actor_user_id=actor_user_id,
                event_type="supporting_evidence_attached",
                note=f"Linked {evidence_type.value} '{ev.title}'.",
                metadata_json={"evidence_id": str(ev.id)},
            )
        )

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="evidence.record_created",
            resource_type="evidence",
            resource_id=str(ev.id),
            outcome="success",
            details={
                "review_id": str(review_id),
                "evidence_type": evidence_type.value,
                "source_label": ev.source_label,
                "reference_code": ev.reference_code,
            },
        )
    )
    await session.flush()
    return serialize_evidence(ev, events=[ev_event])


async def list_review_evidence(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
    report_id: UUID | None = None,
    evidence_role: str | None = None,
) -> list[dict[str, Any]]:
    await _require_tenant_review(session, tenant_id=tenant_id, review_id=review_id)

    stmt = (
        select(Evidence)
        .where(Evidence.tenant_id == tenant_id, Evidence.review_id == review_id)
        .order_by(Evidence.created_at.desc())
    )
    if report_id is not None:
        stmt = stmt.where(Evidence.report_id == report_id)
    if evidence_role is not None:
        stmt = stmt.where(Evidence.evidence_role == evidence_role)

    rows = (await session.execute(stmt)).scalars().all()
    if not rows:
        return []

    ev_ids = [r.id for r in rows]
    events = (
        await session.execute(
            select(EvidenceEvent)
            .where(
                EvidenceEvent.tenant_id == tenant_id,
                EvidenceEvent.evidence_id.in_(ev_ids),
            )
            .order_by(EvidenceEvent.created_at.asc())
        )
    ).scalars().all()
    by_ev: dict[UUID, list[EvidenceEvent]] = {}
    for e in events:
        by_ev.setdefault(e.evidence_id, []).append(e)

    return [serialize_evidence(r, events=by_ev.get(r.id, [])) for r in rows]


async def get_evidence_history(
    session: AsyncSession, *, tenant_id: UUID, evidence_id: UUID
) -> dict[str, Any]:
    ev = (
        await session.execute(
            select(Evidence).where(
                Evidence.id == evidence_id, Evidence.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if ev is None:
        raise ResourceNotFoundError("Evidence", str(evidence_id))

    events = (
        await session.execute(
            select(EvidenceEvent)
            .where(
                EvidenceEvent.tenant_id == tenant_id,
                EvidenceEvent.evidence_id == evidence_id,
            )
            .order_by(EvidenceEvent.created_at.asc())
        )
    ).scalars().all()
    return serialize_evidence(ev, events=list(events))


async def update_evidence_record(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    evidence_id: UUID,
    actor_user_id: UUID | None,
    verification_status: str | None = None,
    report_id: UUID | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    ev = (
        await session.execute(
            select(Evidence).where(
                Evidence.id == evidence_id, Evidence.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if ev is None:
        raise ResourceNotFoundError("Evidence", str(evidence_id))

    changes: dict[str, Any] = {}
    if verification_status is not None:
        changes["from_verification_status"] = ev.verification_status
        ev.verification_status = verification_status
        changes["to_verification_status"] = verification_status
    if report_id is not None:
        rep = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
        if rep.review_id != ev.review_id:
            raise AppError(
                code="EVIDENCE_REPORT_MISMATCH",
                message="Report does not match evidence review_id.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ev.report_id = report_id
        changes["linked_report_id"] = str(report_id)

    session.add(
        EvidenceEvent(
            tenant_id=tenant_id,
            evidence_id=ev.id,
            review_id=ev.review_id,
            actor_user_id=actor_user_id,
            event_type="evidence_updated",
            note=note or "Updated evidence verification status or report link.",
            metadata_json=changes,
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="evidence.updated",
            resource_type="evidence",
            resource_id=str(ev.id),
            outcome="success",
            details=changes,
        )
    )
    await session.flush()
    return await get_evidence_history(session, tenant_id=tenant_id, evidence_id=ev.id)


async def download_evidence_file(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    evidence_id: UUID,
    actor_user_id: UUID | None,
    settings: Settings,
) -> tuple[bytes, str, str]:
    ev = (
        await session.execute(
            select(Evidence).where(
                Evidence.id == evidence_id, Evidence.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    if ev is None:
        raise ResourceNotFoundError("Evidence", str(evidence_id))
    if not ev.storage_uri:
        raise AppError(
            code="EVIDENCE_NO_FILE",
            message="This evidence record has no attached binary file.",
            status_code=status.HTTP_404_NOT_FOUND,
        )

    storage = get_evidence_storage(settings)
    data = storage.read_bytes(tenant_id=tenant_id, storage_uri=ev.storage_uri)

    session.add(
        EvidenceEvent(
            tenant_id=tenant_id,
            evidence_id=ev.id,
            review_id=ev.review_id,
            actor_user_id=actor_user_id,
            event_type="file_downloaded",
            note=f"Downloaded {ev.original_filename or 'evidence'}.",
            metadata_json={"sha256": ev.checksum_sha256},
        )
    )
    await session.flush()
    return (
        data,
        ev.content_type or "application/octet-stream",
        ev.original_filename or f"evidence_{ev.id}",
    )


# ---------------------------------------------------------------------------
# AI Report Preparation, Human Approval, External Submission & Outcomes
# ---------------------------------------------------------------------------


async def serialize_report_detail(
    session: AsyncSession, *, tenant_id: UUID, report: Report
) -> dict[str, Any]:
    review = (
        await session.execute(
            select(Review).where(Review.id == report.review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    location = (
        await session.execute(
            select(Location).where(
                Location.id == report.location_id, Location.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    analysis = (
        await session.execute(
            select(ReviewAnalysis)
            .where(
                ReviewAnalysis.tenant_id == tenant_id,
                ReviewAnalysis.review_id == report.review_id,
            )
            .order_by(ReviewAnalysis.is_latest.desc(), ReviewAnalysis.analyzed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    evidence_rows = (
        await session.execute(
            select(Evidence)
            .where(
                Evidence.tenant_id == tenant_id,
                Evidence.review_id == report.review_id,
            )
            .order_by(Evidence.created_at.desc())
        )
    ).scalars().all()
    ev_ids = [e.id for e in evidence_rows]
    ev_events_map: dict[UUID, list[EvidenceEvent]] = {}
    if ev_ids:
        all_ev_events = (
            await session.execute(
                select(EvidenceEvent)
                .where(
                    EvidenceEvent.tenant_id == tenant_id,
                    EvidenceEvent.evidence_id.in_(ev_ids),
                )
                .order_by(EvidenceEvent.created_at.asc())
            )
        ).scalars().all()
        for item in all_ev_events:
            ev_events_map.setdefault(item.evidence_id, []).append(item)

    report_events = (
        await session.execute(
            select(ReportEvent)
            .where(
                ReportEvent.tenant_id == tenant_id,
                ReportEvent.report_id == report.id,
            )
            .order_by(ReportEvent.created_at.asc())
        )
    ).scalars().all()

    policy = report.relevant_google_policy or {}
    guidance = build_google_reporting_guidance(
        policy_code=policy.get("policy_code"),
        policy_name=policy.get("policy_name"),
        google_location_id=location.google_location_id if location else None,
        google_review_id=review.google_review_id if review else None,
    )

    supporting_items = [
        serialize_evidence(e, events=ev_events_map.get(e.id, []))
        for e in evidence_rows
        if e.evidence_role == EvidenceRole.SUPPORTING.value
    ]
    outcome_items = [
        serialize_evidence(e, events=ev_events_map.get(e.id, []))
        for e in evidence_rows
        if e.evidence_role == EvidenceRole.OUTCOME.value
    ]

    return {
        "id": str(report.id),
        "tenant_id": str(report.tenant_id),
        "review_id": str(report.review_id),
        "location_id": str(report.location_id),
        "review_analysis_id": str(report.review_analysis_id)
        if report.review_analysis_id
        else None,
        "status": parse_workflow_state(report.status).value,
        "draft_version": report.draft_version,
        # Exact 11 structured report fields
        "business_name": report.business_name or "Unknown Business",
        "google_location": report.google_location_label
        or (location.name if location else "Unknown Location"),
        "review_reference": {
            "review_id": str(report.review_id),
            "google_review_id": review.google_review_id if review else None,
            "platform": review.platform if review else "google_business_profile",
            "reviewer_display_name": review.reviewer_name if review else None,
            "star_rating": review.rating if review else 1,
            "published_at": review.published_at.isoformat() if review else None,
        },
        "original_review_text": review.body if review else "",
        "suspected_policy_category": report.suspected_policy_category
        or (analysis.primary_category if analysis else "UNCERTAIN"),
        "relevant_google_policy": policy or None,
        "exact_content_supporting_concern": report.exact_content_supporting_concern or "",
        "supporting_evidence": supporting_items,
        "outcome_evidence": outcome_items,
        "violation_explanation": report.violation_explanation or report.executive_summary,
        "missing_information": list(report.missing_information or []),
        "recommended_reporting_action": report.recommended_reporting_action or "HUMAN_REVIEW",
        "executive_summary": report.executive_summary,
        # AI Classification telemetry (for human owner verification)
        "ai_classification": (
            {
                "analysis_id": str(analysis.id),
                "primary_classification": analysis.primary_category,
                "secondary_classifications": list(analysis.secondary_categories or []),
                "violation_likelihood": analysis.violation_likelihood,
                "evidence_strength": analysis.evidence_strength,
                "model_confidence": analysis.model_confidence,
                "recommended_action": analysis.recommended_action,
                "prompt_version": analysis.prompt_version,
                "model_name": analysis.model_name,
                "adapter_mode": analysis.adapter_mode,
            }
            if analysis is not None
            else None
        ),
        # Official Google guidance (no simulated submission)
        "google_reporting_guidance": guidance.model_dump(mode="json"),
        "non_guarantee_disclaimer": (
            "Internal AI ReviewGuard policy assessment only. AI predictions and report "
            "recommendations are NOT guaranteed removal results; Google retains sole moderation authority."
        ),
        # Human approval, external submission & Google response fields
        "approved_by_user_id": str(report.approved_by_user_id)
        if report.approved_by_user_id
        else None,
        "approved_at": report.approved_at.isoformat() if report.approved_at else None,
        "rejected_by_user_id": str(report.rejected_by_user_id)
        if report.rejected_by_user_id
        else None,
        "rejected_at": report.rejected_at.isoformat() if report.rejected_at else None,
        "rejection_reason": report.rejection_reason,
        "submitted_by_user_id": str(report.submitted_by_user_id)
        if report.submitted_by_user_id
        else None,
        "submitted_externally_at": report.submitted_externally_at.isoformat()
        if report.submitted_externally_at
        else None,
        "human_submission_confirmed": report.human_submission_confirmed,
        "platform_case_id": report.platform_case_id,
        "google_response_summary": report.google_response_summary,
        "google_response_at": report.google_response_at.isoformat()
        if report.google_response_at
        else None,
        "appealed_at": report.appealed_at.isoformat() if report.appealed_at else None,
        "appeal_notes": report.appeal_notes,
        "resolved_at": report.resolved_at.isoformat() if report.resolved_at else None,
        "closed_at": report.closed_at.isoformat() if report.closed_at else None,
        "created_at": report.created_at.isoformat(),
        "updated_at": report.updated_at.isoformat(),
        # Full audit history
        "audit_history": [
            {
                "id": str(ev.id),
                "event_type": ev.event_type,
                "from_status": ev.from_status,
                "to_status": ev.to_status,
                "actor_user_id": str(ev.actor_user_id) if ev.actor_user_id else None,
                "note": ev.note,
                "metadata": ev.metadata_json,
                "created_at": ev.created_at.isoformat(),
            }
            for ev in report_events
        ],
    }


async def prepare_ai_report(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
    actor_user_id: UUID | None,
    business_name_override: str | None = None,
    suspected_policy_category_override: str | None = None,
    initial_status: ReportWorkflowState = ReportWorkflowState.DETECTED,
) -> dict[str, Any]:
    if initial_status not in {
        ReportWorkflowState.DETECTED,
        ReportWorkflowState.INVESTIGATING,
        ReportWorkflowState.NEEDS_EVIDENCE,
        ReportWorkflowState.READY_FOR_APPROVAL,
    }:
        raise AppError(
            code="INVALID_INITIAL_STATUS",
            message=(
                "Prepared reports may only start in DETECTED, INVESTIGATING, "
                "NEEDS_EVIDENCE, or READY_FOR_APPROVAL."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    review = await _require_tenant_review(session, tenant_id=tenant_id, review_id=review_id)
    location = (
        await session.execute(
            select(Location).where(
                Location.id == review.location_id, Location.tenant_id == tenant_id
            )
        )
    ).scalar_one_or_none()
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    analysis = (
        await session.execute(
            select(ReviewAnalysis)
            .where(
                ReviewAnalysis.tenant_id == tenant_id,
                ReviewAnalysis.review_id == review.id,
            )
            .order_by(ReviewAnalysis.is_latest.desc(), ReviewAnalysis.analyzed_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()

    evidence_rows = (
        await session.execute(
            select(Evidence).where(
                Evidence.tenant_id == tenant_id,
                Evidence.review_id == review.id,
                Evidence.evidence_role == EvidenceRole.SUPPORTING.value,
            )
        )
    ).scalars().all()

    business_name = (
        (business_name_override or "").strip()
        or (tenant.name if tenant else "Business Account")
    )
    loc_parts = [location.name] if location else ["Primary Location"]
    if location and location.city:
        loc_parts.append(location.city)
    if location and location.google_location_id:
        loc_parts.append(f"({location.google_location_id})")
    google_location_label = " — ".join(loc_parts)

    category = (
        suspected_policy_category_override
        or (analysis.primary_category if analysis else "UNCERTAIN")
    )

    drafter = ReportDraftingService()
    draft = drafter.build_structured_report(
        business_name=business_name,
        google_location_label=google_location_label,
        google_location_id=location.google_location_id if location else None,
        review_id=str(review.id),
        google_review_id=review.google_review_id,
        platform=review.platform,
        reviewer_display_name=review.reviewer_name,
        star_rating=review.rating,
        published_at=review.published_at,
        original_review_text=review.body or "",
        suspected_policy_category=category,
        policy_references=list(analysis.policy_references or []) if analysis else None,
        violation_explanation=analysis.summary if analysis else None,
        missing_information=list(analysis.missing_evidence or []) if analysis else None,
        recommended_reporting_action=analysis.recommended_action if analysis else None,
        supporting_evidence=[_to_supporting_summary(e) for e in evidence_rows],
    )

    report = Report(
        tenant_id=tenant_id,
        review_id=review.id,
        review_analysis_id=analysis.id if analysis else None,
        client_id=review.client_id,
        location_id=review.location_id,
        created_by_user_id=actor_user_id,
        status=initial_status.value,
        business_name=draft.business_name,
        google_location_label=draft.google_location,
        suspected_policy_category=draft.suspected_policy_category,
        relevant_google_policy=(
            draft.relevant_google_policy.model_dump(mode="json")
            if draft.relevant_google_policy
            else {}
        ),
        exact_content_supporting_concern=draft.exact_content_supporting_concern,
        violation_explanation=draft.violation_explanation,
        missing_information=draft.missing_information,
        recommended_reporting_action=draft.recommended_reporting_action,
        draft_version=1,
        executive_summary=draft.violation_explanation[:500],
        human_submission_confirmed=False,
    )
    session.add(report)
    await session.flush()

    # Link unlinked supporting evidence for this review to the newly prepared report
    for ev in evidence_rows:
        if ev.report_id is None:
            ev.report_id = report.id

    session.add(
        ReportEvent(
            tenant_id=tenant_id,
            report_id=report.id,
            actor_user_id=actor_user_id,
            event_type="report_prepared",
            from_status=None,
            to_status=initial_status.value,
            note=f"AI report draft v1 prepared for suspected category '{category}'.",
            metadata_json={
                "review_id": str(review.id),
                "analysis_id": str(analysis.id) if analysis else None,
                "supporting_evidence_count": len(evidence_rows),
            },
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="report.prepared",
            resource_type="report",
            resource_id=str(report.id),
            outcome="success",
            details={
                "review_id": str(review.id),
                "initial_status": initial_status.value,
                "suspected_policy_category": category,
            },
        )
    )
    await session.flush()
    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def update_report_draft(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    report_id: UUID,
    actor_user_id: UUID | None,
    updates: dict[str, Any],
    edit_note: str | None = None,
) -> dict[str, Any]:
    report = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
    current_state = parse_workflow_state(report.status)
    if current_state in _LOCKED_EDIT_STATES:
        raise AppError(
            code="REPORT_DRAFT_LOCKED",
            message=f"Report draft cannot be edited while in state '{current_state.value}'.",
            status_code=status.HTTP_409_CONFLICT,
        )

    editable_fields = {
        "business_name",
        "google_location_label",
        "suspected_policy_category",
        "exact_content_supporting_concern",
        "violation_explanation",
        "missing_information",
        "recommended_reporting_action",
        "executive_summary",
    }
    changed: list[str] = []
    for field_name, val in updates.items():
        if field_name in editable_fields and val is not None:
            setattr(report, field_name, val)
            changed.append(field_name)

    if changed:
        report.draft_version += 1
        session.add(
            ReportEvent(
                tenant_id=tenant_id,
                report_id=report.id,
                actor_user_id=actor_user_id,
                event_type="draft_edited",
                from_status=current_state.value,
                to_status=current_state.value,
                note=edit_note or f"Owner edited draft v{report.draft_version}: {', '.join(changed)}.",
                metadata_json={"draft_version": report.draft_version, "fields_changed": changed},
            )
        )
        session.add(
            AuditLog(
                tenant_id=tenant_id,
                actor_user_id=actor_user_id,
                action="report.draft_edited",
                resource_type="report",
                resource_id=str(report.id),
                outcome="success",
                details={"draft_version": report.draft_version, "fields_changed": changed},
            )
        )
        await session.flush()

    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def transition_report_state(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    report_id: UUID,
    actor_user_id: UUID | None,
    target_state: ReportWorkflowState,
    note: str | None = None,
) -> dict[str, Any]:
    if target_state == ReportWorkflowState.APPROVED:
        raise AppError(
            code="USE_APPROVAL_ENDPOINT",
            message="Approving a report requires the dedicated human approval endpoint.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if target_state == ReportWorkflowState.SUBMITTED_EXTERNALLY:
        raise AppError(
            code="USE_SUBMISSION_ENDPOINT",
            message=(
                "Marking a report SUBMITTED_EXTERNALLY requires explicit human confirmation "
                "and submission date via the record-submission endpoint."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    report = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
    current_state = parse_workflow_state(report.status)
    allowed, reason = validate_report_transition(current_state, target_state)
    if not allowed:
        raise AppError(
            code="INVALID_WORKFLOW_TRANSITION",
            message=reason or "Transition not allowed.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    now = datetime.now(UTC)
    report.status = target_state.value
    if target_state == ReportWorkflowState.CLOSED:
        report.closed_at = now
        if report.resolved_at is None:
            report.resolved_at = now
    elif target_state in {ReportWorkflowState.REMOVED, ReportWorkflowState.NOT_REMOVED}:
        report.resolved_at = now

    session.add(
        ReportEvent(
            tenant_id=tenant_id,
            report_id=report.id,
            actor_user_id=actor_user_id,
            event_type="status_transitioned",
            from_status=current_state.value,
            to_status=target_state.value,
            note=note or f"Workflow moved from {current_state.value} to {target_state.value}.",
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="report.transitioned",
            resource_type="report",
            resource_id=str(report.id),
            outcome="success",
            details={"from": current_state.value, "to": target_state.value},
        )
    )
    await session.flush()
    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def approve_report(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    report_id: UUID,
    actor_user_id: UUID | None,
    approval_note: str | None = None,
) -> dict[str, Any]:
    report = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
    current_state = parse_workflow_state(report.status)
    allowed, reason = validate_report_transition(current_state, ReportWorkflowState.APPROVED)
    if not allowed:
        raise AppError(
            code="INVALID_WORKFLOW_TRANSITION",
            message=reason or "Report must be in READY_FOR_APPROVAL before human approval.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    now = datetime.now(UTC)
    report.status = ReportWorkflowState.APPROVED.value
    report.approved_by_user_id = actor_user_id
    report.approved_at = now
    report.rejection_reason = None

    session.add(
        ReportEvent(
            tenant_id=tenant_id,
            report_id=report.id,
            actor_user_id=actor_user_id,
            event_type="report_approved",
            from_status=current_state.value,
            to_status=ReportWorkflowState.APPROVED.value,
            note=approval_note
            or "Business owner reviewed classification, evidence, and draft and approved report.",
            metadata_json={"draft_version": report.draft_version},
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="report.approved",
            resource_type="report",
            resource_id=str(report.id),
            outcome="success",
            details={"draft_version": report.draft_version},
        )
    )
    await session.flush()
    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def reject_report(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    report_id: UUID,
    actor_user_id: UUID | None,
    rejection_reason: str,
    target_state: ReportWorkflowState = ReportWorkflowState.NEEDS_EVIDENCE,
) -> dict[str, Any]:
    if target_state not in {
        ReportWorkflowState.NEEDS_EVIDENCE,
        ReportWorkflowState.INVESTIGATING,
        ReportWorkflowState.CLOSED,
    }:
        raise AppError(
            code="INVALID_REJECTION_TARGET",
            message="Rejection target state must be NEEDS_EVIDENCE, INVESTIGATING, or CLOSED.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    report = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
    current_state = parse_workflow_state(report.status)
    if current_state not in {
        ReportWorkflowState.DETECTED,
        ReportWorkflowState.INVESTIGATING,
        ReportWorkflowState.NEEDS_EVIDENCE,
        ReportWorkflowState.READY_FOR_APPROVAL,
        ReportWorkflowState.APPROVED,
    }:
        raise AppError(
            code="INVALID_WORKFLOW_TRANSITION",
            message=f"Cannot reject a report already in state '{current_state.value}'.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    now = datetime.now(UTC)
    report.status = target_state.value
    report.rejected_by_user_id = actor_user_id
    report.rejected_at = now
    report.rejection_reason = rejection_reason.strip()
    if target_state == ReportWorkflowState.CLOSED:
        report.closed_at = now
        report.resolved_at = now

    session.add(
        ReportEvent(
            tenant_id=tenant_id,
            report_id=report.id,
            actor_user_id=actor_user_id,
            event_type="report_rejected",
            from_status=current_state.value,
            to_status=target_state.value,
            note=rejection_reason.strip(),
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="report.rejected",
            resource_type="report",
            resource_id=str(report.id),
            outcome="success",
            details={"to": target_state.value, "reason": rejection_reason.strip()},
        )
    )
    await session.flush()
    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def record_external_submission(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    report_id: UUID,
    actor_user_id: UUID | None,
    human_submission_confirmed: bool,
    submitted_externally_at: datetime,
    platform_case_id: str | None = None,
    submission_note: str | None = None,
) -> dict[str, Any]:
    if not human_submission_confirmed:
        raise AppError(
            code="HUMAN_SUBMISSION_CONFIRMATION_REQUIRED",
            message=(
                "AI ReviewGuard does not simulate or automate Google submissions. "
                "You must explicitly confirm (human_submission_confirmed=true) that an "
                "authorized human submitted this report via Google's official portal."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    report = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
    current_state = parse_workflow_state(report.status)
    allowed, reason = validate_report_transition(
        current_state, ReportWorkflowState.SUBMITTED_EXTERNALLY
    )
    if not allowed:
        raise AppError(
            code="INVALID_WORKFLOW_TRANSITION",
            message=reason or "Report must be APPROVED before recording external submission.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    report.status = ReportWorkflowState.SUBMITTED_EXTERNALLY.value
    report.submitted_by_user_id = actor_user_id
    report.submitted_externally_at = submitted_externally_at
    report.submitted_at = submitted_externally_at
    report.human_submission_confirmed = True
    if platform_case_id:
        report.platform_case_id = platform_case_id.strip()

    session.add(
        ReportEvent(
            tenant_id=tenant_id,
            report_id=report.id,
            actor_user_id=actor_user_id,
            event_type="submitted_externally",
            from_status=current_state.value,
            to_status=ReportWorkflowState.SUBMITTED_EXTERNALLY.value,
            note=submission_note
            or "Authorized human operator confirmed manual submission via Google's official reporting workflow.",
            metadata_json={
                "submitted_externally_at": submitted_externally_at.isoformat(),
                "platform_case_id": report.platform_case_id,
                "human_submission_confirmed": True,
            },
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="report.submitted_externally_recorded",
            resource_type="report",
            resource_id=str(report.id),
            outcome="success",
            details={
                "submitted_externally_at": submitted_externally_at.isoformat(),
                "platform_case_id": report.platform_case_id,
            },
        )
    )
    await session.flush()
    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def record_google_outcome(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    report_id: UUID,
    actor_user_id: UUID | None,
    outcome_status: ReportWorkflowState,
    google_response_summary: str,
    google_response_at: datetime | None = None,
    appeal_notes: str | None = None,
) -> dict[str, Any]:
    if outcome_status not in {
        ReportWorkflowState.UNDER_REVIEW,
        ReportWorkflowState.REMOVED,
        ReportWorkflowState.NOT_REMOVED,
        ReportWorkflowState.APPEALED,
        ReportWorkflowState.CLOSED,
    }:
        raise AppError(
            code="INVALID_OUTCOME_STATUS",
            message="Outcome status must be UNDER_REVIEW, REMOVED, NOT_REMOVED, APPEALED, or CLOSED.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    report = await _require_tenant_report(session, tenant_id=tenant_id, report_id=report_id)
    current_state = parse_workflow_state(report.status)
    allowed, reason = validate_report_transition(current_state, outcome_status)
    if not allowed:
        raise AppError(
            code="INVALID_WORKFLOW_TRANSITION",
            message=reason or "Outcome transition not allowed from current state.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    now = google_response_at or datetime.now(UTC)
    report.status = outcome_status.value
    report.google_response_summary = google_response_summary.strip()
    report.google_response_at = now

    if outcome_status == ReportWorkflowState.APPEALED:
        report.appealed_at = now
        if appeal_notes:
            report.appeal_notes = appeal_notes.strip()
    elif outcome_status in {ReportWorkflowState.REMOVED, ReportWorkflowState.NOT_REMOVED}:
        report.resolved_at = now
    elif outcome_status == ReportWorkflowState.CLOSED:
        report.closed_at = now
        if report.resolved_at is None:
            report.resolved_at = now

    session.add(
        ReportEvent(
            tenant_id=tenant_id,
            report_id=report.id,
            actor_user_id=actor_user_id,
            event_type="google_outcome_recorded",
            from_status=current_state.value,
            to_status=outcome_status.value,
            note=google_response_summary.strip(),
            metadata_json={
                "google_response_at": now.isoformat(),
                "appeal_notes": appeal_notes,
            },
        )
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="report.google_outcome_recorded",
            resource_type="report",
            resource_id=str(report.id),
            outcome="success",
            details={"from": current_state.value, "to": outcome_status.value},
        )
    )
    await session.flush()
    return await serialize_report_detail(session, tenant_id=tenant_id, report=report)


async def list_reports(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    stmt = (
        select(Report)
        .where(Report.tenant_id == tenant_id)
        .order_by(Report.updated_at.desc())
    )
    if status_filter:
        normalized = parse_workflow_state(status_filter).value
        stmt = stmt.where(Report.status == normalized)

    rows = (await session.execute(stmt)).scalars().all()
    return [
        await serialize_report_detail(session, tenant_id=tenant_id, report=rep)
        for rep in rows
    ]


# ---------------------------------------------------------------------------
# Reporting Analytics
# ---------------------------------------------------------------------------


def _ensure_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


async def compute_reporting_analytics(
    session: AsyncSession, *, tenant_id: UUID
) -> ReportingAnalyticsSummary:
    reports = (
        await session.execute(select(Report).where(Report.tenant_id == tenant_id))
    ).scalars().all()

    breakdown: dict[str, int] = {state.value: 0 for state in ReportWorkflowState}
    resolution_hours: list[float] = []

    cases_approved = 0
    reports_submitted_externally = 0
    cases_under_review = 0
    cases_removed = 0
    cases_not_removed = 0
    appeals = 0
    cases_resolved = 0

    for rep in reports:
        st = parse_workflow_state(rep.status)
        breakdown[st.value] = breakdown.get(st.value, 0) + 1

        if rep.approved_at is not None or st in {
            ReportWorkflowState.APPROVED,
            ReportWorkflowState.SUBMITTED_EXTERNALLY,
            ReportWorkflowState.UNDER_REVIEW,
            ReportWorkflowState.REMOVED,
            ReportWorkflowState.NOT_REMOVED,
            ReportWorkflowState.APPEALED,
        }:
            cases_approved += 1

        if rep.human_submission_confirmed or rep.submitted_externally_at is not None:
            reports_submitted_externally += 1

        if st == ReportWorkflowState.UNDER_REVIEW:
            cases_under_review += 1
        elif st == ReportWorkflowState.REMOVED:
            cases_removed += 1
            cases_resolved += 1
        elif st == ReportWorkflowState.NOT_REMOVED:
            cases_not_removed += 1
            cases_resolved += 1
        elif st == ReportWorkflowState.CLOSED:
            cases_resolved += 1

        if rep.appealed_at is not None or st == ReportWorkflowState.APPEALED:
            appeals += 1

        if rep.resolved_at is not None and rep.created_at is not None:
            delta_hrs = (
                _ensure_utc(rep.resolved_at) - _ensure_utc(rep.created_at)
            ).total_seconds() / 3600.0
            resolution_hours.append(max(0.0, round(delta_hrs, 2)))

    avg_hrs = (
        round(sum(resolution_hours) / len(resolution_hours), 2)
        if resolution_hours
        else None
    )
    med_hrs = round(float(median(resolution_hours)), 2) if resolution_hours else None

    return ReportingAnalyticsSummary(
        cases_detected=len(reports),
        cases_approved=cases_approved,
        reports_prepared=len(reports),
        reports_submitted_externally=reports_submitted_externally,
        cases_under_review=cases_under_review,
        cases_resolved=cases_resolved,
        cases_removed=cases_removed,
        cases_not_removed=cases_not_removed,
        appeals=appeals,
        avg_time_to_resolution_hours=avg_hrs,
        median_time_to_resolution_hours=med_hrs,
        status_breakdown=breakdown,
    )
