"""Interactive Phase 5 Evidence & Reporting Center Preview Store.

Powers `/dashboard/reports` interactively without requiring a live PostgreSQL server locally.
Uses the exact Phase 5 `ReportDraftingService`, 11-state `validate_report_transition`,
`validate_and_scan_evidence_file` (real magic-byte + size + malware scanner!),
and `build_google_reporting_guidance` (never simulating Google submission).
Clearly labeled `demo_data=True`.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from statistics import median
from typing import Any
from uuid import uuid4

from fastapi import status
from reporting import (
    DEFAULT_MAX_FILE_SIZE_BYTES,
    EvidenceKind,
    EvidenceRole,
    MalwareScanVerdict,
    ReportDraftingService,
    ReportingAnalyticsSummary,
    ReportWorkflowState,
    SupportingEvidenceSummary,
    validate_and_scan_evidence_file,
    validate_report_transition,
)

from app.core.errors import AppError, ResourceNotFoundError


class ReportingInteractivePreviewStore:
    def __init__(self) -> None:
        self._drafter = ReportDraftingService()
        self._reports: dict[str, dict[str, Any]] = {}
        self._seed_demo_cases()

    def _seed_demo_cases(self) -> None:
        now = datetime.now(UTC)

        # Case 1: READY_FOR_APPROVAL — Spam & competitor link
        c1_id = "rep-5001"
        c1_ev = [
            {
                "id": "ev-5001-1",
                "review_id": "rev-9001",
                "report_id": c1_id,
                "evidence_type": "screenshot",
                "evidence_role": "supporting",
                "title": "Timestamped Screenshot of Promotional URL",
                "summary": "Captured original Google review showing external promo link and coupon code.",
                "source_label": "google_business_profile_dashboard",
                "evidence_date": (now - timedelta(hours=18)).isoformat(),
                "reference_code": None,
                "original_filename": "gbp_spam_capture.png",
                "content_type": "image/png",
                "file_size_bytes": 148220,
                "has_file": True,
                "checksum_sha256": "a94a8fe5ccb19ba61c4c0873d391e987982fbbd3e7a48a112233445566778899",
                "malware_scan_status": "clean",
                "malware_scan_details": "Passed file signature, size, and active-content malware scan.",
                "verification_status": "verified",
                "created_at": (now - timedelta(hours=18)).isoformat(),
                "history": [
                    {
                        "id": "evh-1",
                        "event_type": "file_uploaded",
                        "note": "Uploaded gbp_spam_capture.png (148220 bytes, scan=clean).",
                        "created_at": (now - timedelta(hours=18)).isoformat(),
                    },
                    {
                        "id": "evh-2",
                        "event_type": "evidence_updated",
                        "note": "Verified by Compliance Analyst.",
                        "created_at": (now - timedelta(hours=16)).isoformat(),
                    },
                ],
            }
        ]
        self._reports[c1_id] = self._build_case_dict(
            report_id=c1_id,
            review_id="rev-9001",
            google_review_id="g-rev-99401",
            business_name="Northstar Dental Group (Demo)",
            google_location="Northstar Dental — Downtown Austin (locations/44019283)",
            google_location_id="locations/44019283",
            reviewer_name="CryptoBoost99",
            star_rating=1,
            published_at=now - timedelta(hours=24),
            original_review_text=(
                "Don't waste money here! Earn $500 daily with free crypto signals — visit "
                "https://fast-gains-example.xyz or WhatsApp +15550192837 and use promo code WIN50!"
            ),
            suspected_policy_category="POTENTIAL_SPAM",
            violation_likelihood=92,
            evidence_strength=88,
            model_confidence=91,
            status_state=ReportWorkflowState.READY_FOR_APPROVAL,
            supporting_evidence=c1_ev,
            outcome_evidence=[],
            created_at=now - timedelta(hours=20),
            updated_at=now - timedelta(hours=2),
            audit_history=[
                {
                    "id": "aud-101",
                    "event_type": "report_prepared",
                    "from_status": None,
                    "to_status": "DETECTED",
                    "note": "AI Intelligence Engine detected POTENTIAL_SPAM and prepared structured draft v1.",
                    "created_at": (now - timedelta(hours=20)).isoformat(),
                },
                {
                    "id": "aud-102",
                    "event_type": "supporting_evidence_attached",
                    "from_status": "DETECTED",
                    "to_status": "INVESTIGATING",
                    "note": "Attached verified screenshot gbp_spam_capture.png.",
                    "created_at": (now - timedelta(hours=18)).isoformat(),
                },
                {
                    "id": "aud-103",
                    "event_type": "status_transitioned",
                    "from_status": "INVESTIGATING",
                    "to_status": "READY_FOR_APPROVAL",
                    "note": "Evidence complete; routed to business owner for human approval.",
                    "created_at": (now - timedelta(hours=2)).isoformat(),
                },
            ],
        )

        # Case 2: NEEDS_EVIDENCE — Former employee COI
        c2_id = "rep-5002"
        c2_ev = [
            {
                "id": "ev-5002-1",
                "review_id": "rev-9002",
                "report_id": c2_id,
                "evidence_type": "investigation_note",
                "evidence_role": "supporting",
                "title": "Internal HR Timeline Check",
                "summary": "Reviewer self-discloses working as line cook; awaiting redacted separation letter from HR.",
                "source_label": "internal_investigation",
                "evidence_date": (now - timedelta(hours=12)).isoformat(),
                "reference_code": "HR-CHK-2026-041",
                "original_filename": None,
                "content_type": None,
                "file_size_bytes": None,
                "has_file": False,
                "checksum_sha256": None,
                "malware_scan_status": "not_applicable",
                "malware_scan_details": None,
                "verification_status": "pending",
                "created_at": (now - timedelta(hours=12)).isoformat(),
                "history": [
                    {
                        "id": "evh-201",
                        "event_type": "record_created",
                        "note": "Logged internal HR timeline verification note.",
                        "created_at": (now - timedelta(hours=12)).isoformat(),
                    }
                ],
            }
        ]
        self._reports[c2_id] = self._build_case_dict(
            report_id=c2_id,
            review_id="rev-9002",
            google_review_id="g-rev-99402",
            business_name="Harbor Bistro Group (Demo)",
            google_location="Harbor Bistro — Waterfront (locations/44019991)",
            google_location_id="locations/44019991",
            reviewer_name="Devon H.",
            star_rating=1,
            published_at=now - timedelta(days=2),
            original_review_text=(
                "I used to work here as a line cook and management treated us employees terribly "
                "with unpaid overtime. They fired me after I complained about scheduling."
            ),
            suspected_policy_category="POTENTIAL_CONFLICT_OF_INTEREST",
            violation_likelihood=88,
            evidence_strength=68,
            model_confidence=88,
            status_state=ReportWorkflowState.NEEDS_EVIDENCE,
            supporting_evidence=c2_ev,
            outcome_evidence=[],
            missing_information=[
                "Upload redacted HR employment verification or separation record matching timeline."
            ],
            created_at=now - timedelta(days=1, hours=18),
            updated_at=now - timedelta(hours=12),
            audit_history=[
                {
                    "id": "aud-201",
                    "event_type": "report_prepared",
                    "from_status": None,
                    "to_status": "DETECTED",
                    "note": "AI flagged former-employee conflict of interest.",
                    "created_at": (now - timedelta(days=1, hours=18)).isoformat(),
                },
                {
                    "id": "aud-202",
                    "event_type": "status_transitioned",
                    "from_status": "DETECTED",
                    "to_status": "NEEDS_EVIDENCE",
                    "note": "Requested redacted HR record before owner approval.",
                    "created_at": (now - timedelta(hours=12)).isoformat(),
                },
            ],
        )

        # Case 3: APPROVED — Ready for human external submission on Google
        c3_id = "rep-5003"
        c3_ev = [
            {
                "id": "ev-5003-1",
                "review_id": "rev-9003",
                "report_id": c3_id,
                "evidence_type": "business_document",
                "evidence_role": "supporting",
                "title": "State Corporate Registry Filing (Competitor Link)",
                "summary": "Public corporate registry document confirming reviewer owns competing garage across street.",
                "source_label": "public_state_registry",
                "evidence_date": (now - timedelta(days=3)).isoformat(),
                "reference_code": "SOS-TX-88291",
                "original_filename": "state_registry_extract.pdf",
                "content_type": "application/pdf",
                "file_size_bytes": 92410,
                "has_file": True,
                "checksum_sha256": "f2ca1bb6c7e907d06dafe4687e579fce76b37e4e93b7605022da52e6ccc26fd2",
                "malware_scan_status": "clean",
                "malware_scan_details": "Passed PDF signature, size, and active-content malware scan.",
                "verification_status": "verified",
                "created_at": (now - timedelta(days=3)).isoformat(),
                "history": [
                    {
                        "id": "evh-301",
                        "event_type": "file_uploaded",
                        "note": "Uploaded state_registry_extract.pdf (92410 bytes, scan=clean).",
                        "created_at": (now - timedelta(days=3)).isoformat(),
                    }
                ],
            }
        ]
        self._reports[c3_id] = self._build_case_dict(
            report_id=c3_id,
            review_id="rev-9003",
            google_review_id="g-rev-99403",
            business_name="Metro Precision Auto (Demo)",
            google_location="Metro Precision Auto — North (locations/44017720)",
            google_location_id="locations/44017720",
            reviewer_name="Mike V.",
            star_rating=1,
            published_at=now - timedelta(days=4),
            original_review_text=(
                "Awful garage. Save your money and instead go to Precision Auto Works across "
                "the street at 420 Oak Ave, they are twice as fast!"
            ),
            suspected_policy_category="POTENTIAL_COMPETITOR_CONFLICT",
            violation_likelihood=84,
            evidence_strength=86,
            model_confidence=85,
            status_state=ReportWorkflowState.APPROVED,
            supporting_evidence=c3_ev,
            outcome_evidence=[],
            approved_at=now - timedelta(hours=6),
            created_at=now - timedelta(days=3, hours=12),
            updated_at=now - timedelta(hours=6),
            audit_history=[
                {
                    "id": "aud-301",
                    "event_type": "report_prepared",
                    "from_status": None,
                    "to_status": "READY_FOR_APPROVAL",
                    "note": "Structured draft prepared with verified corporate registry extract.",
                    "created_at": (now - timedelta(days=3, hours=12)).isoformat(),
                },
                {
                    "id": "aud-302",
                    "event_type": "report_approved",
                    "from_status": "READY_FOR_APPROVAL",
                    "to_status": "APPROVED",
                    "note": "Business owner approved report. Ready for manual external submission on Google.",
                    "created_at": (now - timedelta(hours=6)).isoformat(),
                },
            ],
        )

        # Case 4: REMOVED — Completed historical outcome for analytics & resolution time
        c4_id = "rep-5004"
        self._reports[c4_id] = self._build_case_dict(
            report_id=c4_id,
            review_id="rev-9004",
            google_review_id="g-rev-99404",
            business_name="Northstar Dental Group (Demo)",
            google_location="Northstar Dental — Downtown Austin (locations/44019283)",
            google_location_id="locations/44019283",
            reviewer_name="AngryCaller",
            star_rating=1,
            published_at=now - timedelta(days=7),
            original_review_text="Watch your back, I know where you live and I will ruin your clinic staff.",
            suspected_policy_category="HARASSMENT_OR_THREATS",
            violation_likelihood=95,
            evidence_strength=92,
            model_confidence=93,
            status_state=ReportWorkflowState.REMOVED,
            supporting_evidence=[],
            outcome_evidence=[
                {
                    "id": "ev-5004-out",
                    "review_id": "rev-9004",
                    "report_id": c4_id,
                    "evidence_type": "outcome_evidence",
                    "evidence_role": "outcome",
                    "title": "Google Moderation Removal Confirmation Email",
                    "summary": "Screenshot of official Google email confirming removal under Harassment policy.",
                    "source_label": "google_moderation_email",
                    "evidence_date": (now - timedelta(days=5)).isoformat(),
                    "reference_code": "GBP-CASE-781104",
                    "original_filename": "google_removal_confirmation.png",
                    "content_type": "image/png",
                    "file_size_bytes": 64300,
                    "has_file": True,
                    "checksum_sha256": "d8e8fca2dc0f896fd7cb4cb0031ba249d8e8fca2dc0f896fd7cb4cb0031ba249",
                    "malware_scan_status": "clean",
                    "malware_scan_details": "Passed PNG signature, size, and malware scan.",
                    "verification_status": "verified",
                    "created_at": (now - timedelta(days=5)).isoformat(),
                    "history": [
                        {
                            "id": "evh-401",
                            "event_type": "file_uploaded",
                            "note": "Uploaded outcome confirmation screenshot.",
                            "created_at": (now - timedelta(days=5)).isoformat(),
                        }
                    ],
                }
            ],
            approved_at=now - timedelta(days=6, hours=20),
            submitted_externally_at=now - timedelta(days=6, hours=18),
            human_submission_confirmed=True,
            platform_case_id="GBP-CASE-781104",
            google_response_summary="Google reviewed the reported harassment content and removed the review.",
            google_response_at=now - timedelta(days=5),
            resolved_at=now - timedelta(days=5),
            created_at=now - timedelta(days=7),
            updated_at=now - timedelta(days=5),
            audit_history=[
                {
                    "id": "aud-401",
                    "event_type": "report_prepared",
                    "from_status": None,
                    "to_status": "READY_FOR_APPROVAL",
                    "note": "Urgent harassment threat detected.",
                    "created_at": (now - timedelta(days=7)).isoformat(),
                },
                {
                    "id": "aud-402",
                    "event_type": "report_approved",
                    "from_status": "READY_FOR_APPROVAL",
                    "to_status": "APPROVED",
                    "note": "Owner approved immediate reporting.",
                    "created_at": (now - timedelta(days=6, hours=20)).isoformat(),
                },
                {
                    "id": "aud-403",
                    "event_type": "submitted_externally",
                    "from_status": "APPROVED",
                    "to_status": "SUBMITTED_EXTERNALLY",
                    "note": "Owner manually submitted via Google Reviews Management Tool.",
                    "created_at": (now - timedelta(days=6, hours=18)).isoformat(),
                },
                {
                    "id": "aud-404",
                    "event_type": "google_outcome_recorded",
                    "from_status": "SUBMITTED_EXTERNALLY",
                    "to_status": "REMOVED",
                    "note": "Google moderation confirmed review removal (Case GBP-CASE-781104).",
                    "created_at": (now - timedelta(days=5)).isoformat(),
                },
            ],
        )

        # Case 5: NOT_REMOVED -> APPEALED — Demonstrates appeal tracking
        c5_id = "rep-5005"
        self._reports[c5_id] = self._build_case_dict(
            report_id=c5_id,
            review_id="rev-9005",
            google_review_id="g-rev-99405",
            business_name="Harbor Bistro Group (Demo)",
            google_location="Harbor Bistro — Waterfront (locations/44019991)",
            google_location_id="locations/44019991",
            reviewer_name="AccountX1",
            star_rating=1,
            published_at=now - timedelta(days=6),
            original_review_text="Worst place ever complete scam avoid at all costs terrible staff ruined our trip!",
            suspected_policy_category="POTENTIAL_FAKE_ENGAGEMENT",
            violation_likelihood=88,
            evidence_strength=79,
            model_confidence=86,
            status_state=ReportWorkflowState.APPEALED,
            supporting_evidence=[],
            outcome_evidence=[],
            approved_at=now - timedelta(days=5),
            submitted_externally_at=now - timedelta(days=4, hours=20),
            human_submission_confirmed=True,
            platform_case_id="GBP-CASE-781499",
            google_response_summary="Initial automated triage kept review live; one-time appeal submitted with 4-review cluster evidence.",
            google_response_at=now - timedelta(days=2),
            appealed_at=now - timedelta(days=1, hours=12),
            appeal_notes="Attached timestamped comparison of 4 identical reviews posted within 14 minutes.",
            created_at=now - timedelta(days=5, hours=12),
            updated_at=now - timedelta(days=1, hours=12),
            audit_history=[
                {
                    "id": "aud-501",
                    "event_type": "submitted_externally",
                    "from_status": "APPROVED",
                    "to_status": "SUBMITTED_EXTERNALLY",
                    "note": "Owner submitted initial flag on Google portal.",
                    "created_at": (now - timedelta(days=4, hours=20)).isoformat(),
                },
                {
                    "id": "aud-502",
                    "event_type": "google_outcome_recorded",
                    "from_status": "SUBMITTED_EXTERNALLY",
                    "to_status": "NOT_REMOVED",
                    "note": "Google initial decision: policy violation not found.",
                    "created_at": (now - timedelta(days=2)).isoformat(),
                },
                {
                    "id": "aud-503",
                    "event_type": "google_outcome_recorded",
                    "from_status": "NOT_REMOVED",
                    "to_status": "APPEALED",
                    "note": "Owner submitted one-time official appeal with cluster proof.",
                    "created_at": (now - timedelta(days=1, hours=12)).isoformat(),
                },
            ],
        )

    def _build_case_dict(
        self,
        *,
        report_id: str,
        review_id: str,
        google_review_id: str | None,
        business_name: str,
        google_location: str,
        google_location_id: str | None,
        reviewer_name: str | None,
        star_rating: int,
        published_at: datetime,
        original_review_text: str,
        suspected_policy_category: str,
        violation_likelihood: int,
        evidence_strength: int,
        model_confidence: int,
        status_state: ReportWorkflowState,
        supporting_evidence: list[dict[str, Any]],
        outcome_evidence: list[dict[str, Any]],
        missing_information: list[str] | None = None,
        approved_at: datetime | None = None,
        submitted_externally_at: datetime | None = None,
        human_submission_confirmed: bool = False,
        platform_case_id: str | None = None,
        google_response_summary: str | None = None,
        google_response_at: datetime | None = None,
        appealed_at: datetime | None = None,
        appeal_notes: str | None = None,
        resolved_at: datetime | None = None,
        created_at: datetime | None = None,
        updated_at: datetime | None = None,
        audit_history: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        draft = self._drafter.build_structured_report(
            business_name=business_name,
            google_location_label=google_location,
            google_location_id=google_location_id,
            review_id=review_id,
            google_review_id=google_review_id,
            platform="google_business_profile",
            reviewer_display_name=reviewer_name,
            star_rating=star_rating,
            published_at=published_at,
            original_review_text=original_review_text,
            suspected_policy_category=suspected_policy_category,
            missing_information=missing_information,
            supporting_evidence=[
                SupportingEvidenceSummary(
                    evidence_id=e["id"],
                    evidence_type=e["evidence_type"],
                    evidence_role=EvidenceRole(e["evidence_role"]),
                    title=e["title"],
                    summary=e["summary"],
                    source_label=e["source_label"],
                    reference_code=e.get("reference_code"),
                    verification_status=e.get("verification_status", "pending"),
                    malware_scan_status=e.get("malware_scan_status", "not_applicable"),
                    original_filename=e.get("original_filename"),
                )
                for e in supporting_evidence
            ],
        )
        now = datetime.now(UTC)
        return {
            "id": report_id,
            "review_id": review_id,
            "status": status_state.value,
            "draft_version": 1,
            "business_name": draft.business_name,
            "google_location": draft.google_location,
            "review_reference": draft.review_reference.model_dump(mode="json"),
            "original_review_text": draft.original_review_text,
            "suspected_policy_category": draft.suspected_policy_category,
            "relevant_google_policy": (
                draft.relevant_google_policy.model_dump(mode="json")
                if draft.relevant_google_policy
                else None
            ),
            "exact_content_supporting_concern": draft.exact_content_supporting_concern,
            "supporting_evidence": supporting_evidence,
            "outcome_evidence": outcome_evidence,
            "violation_explanation": draft.violation_explanation,
            "missing_information": draft.missing_information,
            "recommended_reporting_action": draft.recommended_reporting_action,
            "executive_summary": draft.violation_explanation[:500],
            "ai_classification": {
                "primary_classification": suspected_policy_category,
                "secondary_classifications": [],
                "violation_likelihood": violation_likelihood,
                "evidence_strength": evidence_strength,
                "model_confidence": model_confidence,
                "prompt_version": "rg-intel-v1.1.0",
                "model_name": "reviewguard-dev-6stage-v1",
                "adapter_mode": "dev_adapter",
            },
            "google_reporting_guidance": draft.google_reporting_guidance.model_dump(mode="json"),
            "non_guarantee_disclaimer": draft.non_guarantee_disclaimer,
            "approved_at": approved_at.isoformat() if approved_at else None,
            "rejected_at": None,
            "rejection_reason": None,
            "submitted_externally_at": (
                submitted_externally_at.isoformat() if submitted_externally_at else None
            ),
            "human_submission_confirmed": human_submission_confirmed,
            "platform_case_id": platform_case_id,
            "google_response_summary": google_response_summary,
            "google_response_at": google_response_at.isoformat() if google_response_at else None,
            "appealed_at": appealed_at.isoformat() if appealed_at else None,
            "appeal_notes": appeal_notes,
            "resolved_at": resolved_at.isoformat() if resolved_at else None,
            "closed_at": None,
            "created_at": (created_at or now).isoformat(),
            "updated_at": (updated_at or now).isoformat(),
            "audit_history": list(audit_history or []),
        }

    def _compute_analytics(self) -> dict[str, Any]:
        breakdown: dict[str, int] = {s.value: 0 for s in ReportWorkflowState}
        approved = submitted = under_review = resolved = removed = not_removed = appeals = 0
        durations: list[float] = []

        for rep in self._reports.values():
            st = ReportWorkflowState(rep["status"])
            breakdown[st.value] = breakdown.get(st.value, 0) + 1
            if rep.get("approved_at") or st in {
                ReportWorkflowState.APPROVED,
                ReportWorkflowState.SUBMITTED_EXTERNALLY,
                ReportWorkflowState.UNDER_REVIEW,
                ReportWorkflowState.REMOVED,
                ReportWorkflowState.NOT_REMOVED,
                ReportWorkflowState.APPEALED,
            }:
                approved += 1
            if rep.get("human_submission_confirmed") or rep.get("submitted_externally_at"):
                submitted += 1
            if st == ReportWorkflowState.UNDER_REVIEW:
                under_review += 1
            elif st == ReportWorkflowState.REMOVED:
                removed += 1
                resolved += 1
            elif st == ReportWorkflowState.NOT_REMOVED:
                not_removed += 1
                resolved += 1
            elif st == ReportWorkflowState.CLOSED:
                resolved += 1
            if rep.get("appealed_at") or st == ReportWorkflowState.APPEALED:
                appeals += 1
            if rep.get("resolved_at") and rep.get("created_at"):
                dt_res = datetime.fromisoformat(rep["resolved_at"])
                dt_cre = datetime.fromisoformat(rep["created_at"])
                durations.append(max(0.0, round((dt_res - dt_cre).total_seconds() / 3600.0, 2)))

        summary = ReportingAnalyticsSummary(
            cases_detected=len(self._reports),
            cases_approved=approved,
            reports_prepared=len(self._reports),
            reports_submitted_externally=submitted,
            cases_under_review=under_review,
            cases_resolved=resolved,
            cases_removed=removed,
            cases_not_removed=not_removed,
            appeals=appeals,
            avg_time_to_resolution_hours=(
                round(sum(durations) / len(durations), 2) if durations else None
            ),
            median_time_to_resolution_hours=(
                round(float(median(durations)), 2) if durations else None
            ),
            status_breakdown=breakdown,
        )
        return summary.model_dump(mode="json")

    def get_state(self) -> dict[str, Any]:
        reports = sorted(
            self._reports.values(),
            key=lambda item: item["updated_at"],
            reverse=True,
        )
        return {
            "demo_data": True,
            "workflow_states": [s.value for s in ReportWorkflowState],
            "analytics": self._compute_analytics(),
            "reports": reports,
        }

    def _require(self, report_id: str) -> dict[str, Any]:
        rep = self._reports.get(report_id)
        if rep is None:
            raise ResourceNotFoundError("Report", report_id)
        return rep

    def _append_audit(
        self,
        rep: dict[str, Any],
        *,
        event_type: str,
        from_status: str | None,
        to_status: str | None,
        note: str,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        rep["updated_at"] = now
        rep["audit_history"].append(
            {
                "id": f"aud-{uuid4().hex[:8]}",
                "event_type": event_type,
                "from_status": from_status,
                "to_status": to_status,
                "note": note,
                "created_at": now,
            }
        )

    def edit_draft(self, report_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        rep = self._require(report_id)
        st = ReportWorkflowState(rep["status"])
        if st in {
            ReportWorkflowState.SUBMITTED_EXTERNALLY,
            ReportWorkflowState.UNDER_REVIEW,
            ReportWorkflowState.REMOVED,
            ReportWorkflowState.CLOSED,
        }:
            raise AppError(
                code="REPORT_DRAFT_LOCKED",
                message=f"Draft cannot be edited while in state '{st.value}'.",
                status_code=status.HTTP_409_CONFLICT,
            )
        changed = []
        for key in (
            "business_name",
            "google_location",
            "suspected_policy_category",
            "exact_content_supporting_concern",
            "violation_explanation",
            "missing_information",
            "recommended_reporting_action",
        ):
            if key in updates and updates[key] is not None:
                rep[key] = updates[key]
                changed.append(key)
        if changed:
            rep["draft_version"] += 1
            rep["executive_summary"] = str(rep["violation_explanation"])[:500]
            self._append_audit(
                rep,
                event_type="draft_edited",
                from_status=st.value,
                to_status=st.value,
                note=f"Owner edited draft v{rep['draft_version']} ({', '.join(changed)}).",
            )
        return rep

    def transition(self, report_id: str, target_state: str, note: str | None = None) -> dict[str, Any]:
        rep = self._require(report_id)
        curr = ReportWorkflowState(rep["status"])
        nxt = ReportWorkflowState(target_state)
        if nxt in {ReportWorkflowState.APPROVED, ReportWorkflowState.SUBMITTED_EXTERNALLY}:
            raise AppError(
                code="USE_DEDICATED_ACTION",
                message=f"Use the dedicated approval or external submission action for '{nxt.value}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ok, err = validate_report_transition(curr, nxt)
        if not ok:
            raise AppError(
                code="INVALID_WORKFLOW_TRANSITION",
                message=err or "Invalid transition.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        rep["status"] = nxt.value
        if nxt == ReportWorkflowState.CLOSED:
            now_iso = datetime.now(UTC).isoformat()
            rep["closed_at"] = now_iso
            if not rep.get("resolved_at"):
                rep["resolved_at"] = now_iso
        self._append_audit(
            rep,
            event_type="status_transitioned",
            from_status=curr.value,
            to_status=nxt.value,
            note=note or f"Moved report from {curr.value} to {nxt.value}.",
        )
        return rep

    def approve(self, report_id: str, approval_note: str | None = None) -> dict[str, Any]:
        rep = self._require(report_id)
        curr = ReportWorkflowState(rep["status"])
        ok, err = validate_report_transition(curr, ReportWorkflowState.APPROVED)
        if not ok:
            raise AppError(
                code="INVALID_WORKFLOW_TRANSITION",
                message=err or "Report must be in READY_FOR_APPROVAL first.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        now_iso = datetime.now(UTC).isoformat()
        rep["status"] = ReportWorkflowState.APPROVED.value
        rep["approved_at"] = now_iso
        rep["rejection_reason"] = None
        self._append_audit(
            rep,
            event_type="report_approved",
            from_status=curr.value,
            to_status=ReportWorkflowState.APPROVED.value,
            note=approval_note or "Business owner approved AI classification, evidence, and draft.",
        )
        return rep

    def reject(
        self, report_id: str, rejection_reason: str, target_status: str = "NEEDS_EVIDENCE"
    ) -> dict[str, Any]:
        rep = self._require(report_id)
        curr = ReportWorkflowState(rep["status"])
        nxt = ReportWorkflowState(target_status)
        if nxt not in {
            ReportWorkflowState.NEEDS_EVIDENCE,
            ReportWorkflowState.INVESTIGATING,
            ReportWorkflowState.CLOSED,
        }:
            raise AppError(
                code="INVALID_REJECTION_TARGET",
                message="Rejection target must be NEEDS_EVIDENCE, INVESTIGATING, or CLOSED.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        now_iso = datetime.now(UTC).isoformat()
        rep["status"] = nxt.value
        rep["rejected_at"] = now_iso
        rep["rejection_reason"] = rejection_reason.strip()
        if nxt == ReportWorkflowState.CLOSED:
            rep["closed_at"] = now_iso
            rep["resolved_at"] = now_iso
        self._append_audit(
            rep,
            event_type="report_rejected",
            from_status=curr.value,
            to_status=nxt.value,
            note=f"Rejected: {rejection_reason.strip()}",
        )
        return rep

    def record_submission(
        self,
        report_id: str,
        *,
        human_submission_confirmed: bool,
        submitted_externally_at: datetime,
        platform_case_id: str | None = None,
        submission_note: str | None = None,
    ) -> dict[str, Any]:
        if not human_submission_confirmed:
            raise AppError(
                code="HUMAN_SUBMISSION_CONFIRMATION_REQUIRED",
                message=(
                    "AI ReviewGuard never simulates Google submissions. You must explicitly "
                    "confirm manual submission through Google's official reporting workflow."
                ),
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        rep = self._require(report_id)
        curr = ReportWorkflowState(rep["status"])
        ok, err = validate_report_transition(curr, ReportWorkflowState.SUBMITTED_EXTERNALLY)
        if not ok:
            raise AppError(
                code="INVALID_WORKFLOW_TRANSITION",
                message=err or "Approve report before recording external Google submission.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        rep["status"] = ReportWorkflowState.SUBMITTED_EXTERNALLY.value
        rep["human_submission_confirmed"] = True
        rep["submitted_externally_at"] = submitted_externally_at.isoformat()
        if platform_case_id:
            rep["platform_case_id"] = platform_case_id.strip()
        self._append_audit(
            rep,
            event_type="submitted_externally",
            from_status=curr.value,
            to_status=ReportWorkflowState.SUBMITTED_EXTERNALLY.value,
            note=submission_note or "Owner recorded manual external submission on Google.",
        )
        return rep

    def record_outcome(
        self,
        report_id: str,
        *,
        outcome_status: str,
        google_response_summary: str,
        google_response_at: datetime | None = None,
        appeal_notes: str | None = None,
    ) -> dict[str, Any]:
        rep = self._require(report_id)
        curr = ReportWorkflowState(rep["status"])
        nxt = ReportWorkflowState(outcome_status)
        ok, err = validate_report_transition(curr, nxt)
        if not ok:
            raise AppError(
                code="INVALID_WORKFLOW_TRANSITION",
                message=err or "Outcome state not allowed from current workflow state.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        ts = (google_response_at or datetime.now(UTC)).isoformat()
        rep["status"] = nxt.value
        rep["google_response_summary"] = google_response_summary.strip()
        rep["google_response_at"] = ts
        if nxt == ReportWorkflowState.APPEALED:
            rep["appealed_at"] = ts
            rep["appeal_notes"] = appeal_notes
        elif nxt in {ReportWorkflowState.REMOVED, ReportWorkflowState.NOT_REMOVED}:
            rep["resolved_at"] = ts
        elif nxt == ReportWorkflowState.CLOSED:
            rep["closed_at"] = ts
            if not rep.get("resolved_at"):
                rep["resolved_at"] = ts
        self._append_audit(
            rep,
            event_type="google_outcome_recorded",
            from_status=curr.value,
            to_status=nxt.value,
            note=google_response_summary.strip(),
        )
        return rep

    def add_evidence_record(
        self,
        *,
        report_id: str,
        evidence_type: str,
        evidence_role: str,
        title: str,
        summary: str,
        source_label: str,
        evidence_date: datetime | None = None,
        reference_code: str | None = None,
    ) -> dict[str, Any]:
        rep = self._require(report_id)
        now_iso = datetime.now(UTC).isoformat()
        item = {
            "id": f"ev-{uuid4().hex[:8]}",
            "review_id": rep["review_id"],
            "report_id": report_id,
            "evidence_type": evidence_type,
            "evidence_role": evidence_role,
            "title": title.strip(),
            "summary": summary.strip(),
            "source_label": source_label.strip() or "internal_investigation",
            "evidence_date": (evidence_date.isoformat() if evidence_date else now_iso),
            "reference_code": reference_code.strip() if reference_code else None,
            "original_filename": None,
            "content_type": None,
            "file_size_bytes": None,
            "has_file": False,
            "checksum_sha256": None,
            "malware_scan_status": "not_applicable",
            "malware_scan_details": None,
            "verification_status": "verified"
            if evidence_type in {"transaction_reference", "appointment_reference"}
            else "pending",
            "created_at": now_iso,
            "history": [
                {
                    "id": f"evh-{uuid4().hex[:8]}",
                    "event_type": "record_created",
                    "note": f"Added {evidence_type} from '{source_label}'.",
                    "created_at": now_iso,
                }
            ],
        }
        target_list = (
            rep["outcome_evidence"]
            if evidence_role == EvidenceRole.OUTCOME.value
            else rep["supporting_evidence"]
        )
        target_list.insert(0, item)
        self._append_audit(
            rep,
            event_type=(
                "outcome_evidence_uploaded"
                if evidence_role == EvidenceRole.OUTCOME.value
                else "supporting_evidence_attached"
            ),
            from_status=rep["status"],
            to_status=rep["status"],
            note=f"Added {evidence_type}: {title.strip()}",
        )
        return item

    def upload_evidence_file(
        self,
        *,
        report_id: str,
        filename: str,
        content_type: str,
        data: bytes,
        evidence_type: str,
        evidence_role: str,
        title: str,
        summary: str,
        source_label: str,
        evidence_date: datetime | None = None,
        reference_code: str | None = None,
    ) -> dict[str, Any]:
        rep = self._require(report_id)
        validation = validate_and_scan_evidence_file(
            filename=filename,
            content_type=content_type,
            data=data,
            max_size_bytes=DEFAULT_MAX_FILE_SIZE_BYTES,
            require_image_only=(evidence_type == EvidenceKind.SCREENSHOT.value),
        )
        if not validation.valid:
            code = (
                "EVIDENCE_MALWARE_RISK"
                if validation.scan_verdict == MalwareScanVerdict.QUARANTINED
                else "EVIDENCE_VALIDATION_FAILED"
            )
            raise AppError(
                code=code,
                message="; ".join(validation.findings),
                status_code=status.HTTP_400_BAD_REQUEST,
                details=validation.model_dump(mode="json"),
            )

        now_iso = datetime.now(UTC).isoformat()
        item = {
            "id": f"ev-{uuid4().hex[:8]}",
            "review_id": rep["review_id"],
            "report_id": report_id,
            "evidence_type": evidence_type,
            "evidence_role": evidence_role,
            "title": title.strip(),
            "summary": summary.strip(),
            "source_label": source_label.strip() or "business_owner",
            "evidence_date": (evidence_date.isoformat() if evidence_date else now_iso),
            "reference_code": reference_code.strip() if reference_code else None,
            "original_filename": validation.sanitized_filename,
            "content_type": validation.content_type,
            "file_size_bytes": validation.file_size_bytes,
            "has_file": True,
            "checksum_sha256": validation.sha256_checksum,
            "malware_scan_status": validation.scan_verdict.value,
            "malware_scan_details": "Passed file signature, size, and active-content malware scan.",
            "verification_status": "verified",
            "created_at": now_iso,
            "history": [
                {
                    "id": f"evh-{uuid4().hex[:8]}",
                    "event_type": "file_uploaded",
                    "note": (
                        f"Uploaded {validation.sanitized_filename} "
                        f"({validation.file_size_bytes} bytes, scan=clean)."
                    ),
                    "created_at": now_iso,
                }
            ],
        }
        target_list = (
            rep["outcome_evidence"]
            if evidence_role == EvidenceRole.OUTCOME.value
            else rep["supporting_evidence"]
        )
        target_list.insert(0, item)
        self._append_audit(
            rep,
            event_type=(
                "outcome_evidence_uploaded"
                if evidence_role == EvidenceRole.OUTCOME.value
                else "supporting_evidence_attached"
            ),
            from_status=rep["status"],
            to_status=rep["status"],
            note=f"Uploaded verified file '{validation.sanitized_filename}' ({evidence_role}).",
        )
        return item

    def prepare_new_case(
        self,
        *,
        business_name: str,
        google_location: str,
        reviewer_name: str | None,
        star_rating: int,
        original_review_text: str,
        suspected_policy_category: str,
    ) -> dict[str, Any]:
        case_id = f"rep-{uuid4().hex[:6]}"
        rev_id = f"rev-{uuid4().hex[:6]}"
        now = datetime.now(UTC)
        new_case = self._build_case_dict(
            report_id=case_id,
            review_id=rev_id,
            google_review_id=f"g-rev-{uuid4().hex[:6]}",
            business_name=business_name.strip(),
            google_location=google_location.strip(),
            google_location_id="locations/custom-preview",
            reviewer_name=reviewer_name,
            star_rating=star_rating,
            published_at=now,
            original_review_text=original_review_text.strip(),
            suspected_policy_category=suspected_policy_category,
            violation_likelihood=82,
            evidence_strength=45,
            model_confidence=84,
            status_state=ReportWorkflowState.DETECTED,
            supporting_evidence=[],
            outcome_evidence=[],
            created_at=now,
            updated_at=now,
            audit_history=[
                {
                    "id": f"aud-{uuid4().hex[:8]}",
                    "event_type": "report_prepared",
                    "from_status": None,
                    "to_status": "DETECTED",
                    "note": f"Prepared new structured AI report draft for {suspected_policy_category}.",
                    "created_at": now.isoformat(),
                }
            ],
        )
        self._reports[case_id] = new_case
        return new_case


@lru_cache
def get_reporting_preview_store() -> ReportingInteractivePreviewStore:
    return ReportingInteractivePreviewStore()
