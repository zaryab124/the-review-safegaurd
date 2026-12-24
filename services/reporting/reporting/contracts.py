"""Pydantic v2 contracts for AI ReviewGuard Reporting & Evidence Center (Phase 0 + Phase 5)."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

# ---------------------------------------------------------------------------
# Backwards-compatible Phase 0 contracts (preserved for existing tests)
# ---------------------------------------------------------------------------


class ReviewReportStatus(StrEnum):
    DRAFT = "draft"
    EVIDENCE_COLLECTING = "evidence_collecting"
    READY_FOR_SUBMISSION = "ready_for_submission"
    SUBMITTED = "submitted"
    RESOLVED = "resolved"


class EvidenceItem(BaseModel):
    evidence_type: str
    summary: str
    reference_uri: str | None = None
    captured_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class ReviewReportDossier(BaseModel):
    tenant_id: UUID
    location_id: UUID
    review_id: str
    platform: str
    policy_categories: list[str]
    status: ReviewReportStatus
    evidence_items: list[EvidenceItem]
    executive_summary: str
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


# ---------------------------------------------------------------------------
# Phase 5: Exact 11-State Workflow, Evidence Security & Structured Report Drafts
# ---------------------------------------------------------------------------


class ReportWorkflowState(StrEnum):
    """Exact 11 lifecycle states for AI ReviewGuard reporting workflow."""

    DETECTED = "DETECTED"
    INVESTIGATING = "INVESTIGATING"
    NEEDS_EVIDENCE = "NEEDS_EVIDENCE"
    READY_FOR_APPROVAL = "READY_FOR_APPROVAL"
    APPROVED = "APPROVED"
    SUBMITTED_EXTERNALLY = "SUBMITTED_EXTERNALLY"
    UNDER_REVIEW = "UNDER_REVIEW"
    REMOVED = "REMOVED"
    NOT_REMOVED = "NOT_REMOVED"
    APPEALED = "APPEALED"
    CLOSED = "CLOSED"


class EvidenceKind(StrEnum):
    SCREENSHOT = "screenshot"
    BUSINESS_DOCUMENT = "business_document"
    TRANSACTION_REFERENCE = "transaction_reference"
    APPOINTMENT_REFERENCE = "appointment_reference"
    INVESTIGATION_NOTE = "investigation_note"
    OUTCOME_EVIDENCE = "outcome_evidence"


class EvidenceRole(StrEnum):
    SUPPORTING = "supporting"
    OUTCOME = "outcome"


class MalwareScanVerdict(StrEnum):
    CLEAN = "clean"
    REJECTED = "rejected"
    QUARANTINED = "quarantined"
    NOT_APPLICABLE = "not_applicable"


class FileValidationResult(BaseModel):
    valid: bool
    sanitized_filename: str
    detected_extension: str
    content_type: str
    file_size_bytes: int = Field(ge=0)
    sha256_checksum: str
    scan_verdict: MalwareScanVerdict
    findings: list[str] = Field(default_factory=list)


class GoogleReportingGuidance(BaseModel):
    """Official human-operated Google reporting links and instructions (never automated)."""

    official_review_management_tool_url: str = (
        "https://support.google.com/business/workflow/9945796"
    )
    official_flag_review_help_url: str = (
        "https://support.google.com/business/answer/4596773"
    )
    official_policy_reference_url: str = (
        "https://support.google.com/contributionpolicy/answer/7400114"
    )
    applicable_policy_code: str | None = None
    applicable_policy_name: str | None = None
    google_location_id: str | None = None
    google_review_id: str | None = None
    step_by_step_instructions: list[str] = Field(default_factory=list)
    appeal_instructions: list[str] = Field(default_factory=list)
    automated_submission_supported: Literal[False] = False
    compliance_notice: str = (
        "AI ReviewGuard prepares structured documentation and official Google reporting "
        "links for authorized human operators. It never simulates Google submissions, "
        "never automates browser bots, and never guarantees review removal."
    )


class RelevantGooglePolicySummary(BaseModel):
    policy_code: str
    policy_version: str
    policy_name: str
    policy_explanation: str
    official_policy_url: str = (
        "https://support.google.com/contributionpolicy/answer/7400114"
    )


class ReviewReferenceSummary(BaseModel):
    review_id: str
    google_review_id: str | None = None
    platform: str = "google_business_profile"
    reviewer_display_name: str | None = None
    star_rating: int = Field(ge=1, le=5)
    published_at: datetime | None = None


class SupportingEvidenceSummary(BaseModel):
    evidence_id: str
    evidence_type: str
    evidence_role: EvidenceRole = EvidenceRole.SUPPORTING
    title: str
    summary: str
    source_label: str
    evidence_date: datetime | None = None
    reference_code: str | None = None
    verification_status: str = "pending"
    malware_scan_status: str = "not_applicable"
    original_filename: str | None = None


class StructuredReportDraft(BaseModel):
    """Complete 11-field AI-prepared report dossier for human review and approval."""

    business_name: str
    google_location: str
    review_reference: ReviewReferenceSummary
    original_review_text: str
    suspected_policy_category: str
    relevant_google_policy: RelevantGooglePolicySummary | None = None
    exact_content_supporting_concern: str
    supporting_evidence: list[SupportingEvidenceSummary] = Field(default_factory=list)
    violation_explanation: str
    missing_information: list[str] = Field(default_factory=list)
    recommended_reporting_action: str
    google_reporting_guidance: GoogleReportingGuidance
    non_guarantee_disclaimer: str = (
        "Internal AI ReviewGuard policy assessment only. AI predictions and report "
        "recommendations are NOT guaranteed removal results; Google retains sole "
        "moderation authority."
    )


class ReportingAnalyticsSummary(BaseModel):
    cases_detected: int = 0
    cases_approved: int = 0
    reports_prepared: int = 0
    reports_submitted_externally: int = 0
    cases_under_review: int = 0
    cases_resolved: int = 0
    cases_removed: int = 0
    cases_not_removed: int = 0
    appeals: int = 0
    avg_time_to_resolution_hours: float | None = None
    median_time_to_resolution_hours: float | None = None
    status_breakdown: dict[str, int] = Field(default_factory=dict)
    disclaimer: str = (
        "Reporting metrics track internal case operations and owner-recorded Google "
        "outcomes. AI predictions are never advertised as guaranteed removal results."
    )
