"""Report dossier drafting (Phase 0 compatibility + Phase 5 11-field AI report generator)."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from .contracts import (
    EvidenceItem,
    RelevantGooglePolicySummary,
    ReviewReferenceSummary,
    ReviewReportDossier,
    ReviewReportStatus,
    StructuredReportDraft,
    SupportingEvidenceSummary,
)
from .workflow import build_google_reporting_guidance

# Mirror of versioned Google policy catalog so services/reporting stays decoupled
_POLICY_FALLBACK_CATALOG: dict[str, tuple[str, str, str, list[str]]] = {
    "POTENTIAL_FAKE_ENGAGEMENT": (
        "GBP-POL-FAKE-01",
        "Fake Engagement & Coordinated Manipulation",
        "Contributions must reflect genuine customer experiences; coordinated bursts or duplicated copy violate Google policy.",
        [
            "Timestamped comparison of duplicated or clustered reviews",
            "Authorized operational log showing no matching booking/transaction",
        ],
    ),
    "POTENTIAL_SPAM": (
        "GBP-POL-SPAM-02",
        "Spam, Promotional Links & Commercial Solicitation",
        "Reviews must not contain promotional URLs, coupon codes, commercial solicitation, or repetitive spam.",
        ["Screenshot of review text highlighting promotional URL or solicitation"],
    ),
    "POTENTIAL_COMPETITOR_CONFLICT": (
        "GBP-POL-COMP-03",
        "Conflict of Interest — Competitor Manipulation",
        "Posting negative content about a competitor to manipulate ratings or redirect customers violates Conflict of Interest guidelines.",
        ["Public registry or explicit text evidence linking the reviewer to a competitor"],
    ),
    "POTENTIAL_CONFLICT_OF_INTEREST": (
        "GBP-POL-COI-04",
        "Conflict of Interest — Current or Former Employment Dispute",
        "Reviews posted by current or former employees or contractors regarding employment disputes violate Conflict of Interest policy.",
        ["Redacted HR employment verification or self-disclosure excerpt"],
    ),
    "HARASSMENT_OR_THREATS": (
        "GBP-POL-HARASS-05",
        "Harassment, Threats & Personal Safety",
        "Threats of violence, targeted harassment, intimidation, or personal doxxing are strictly prohibited.",
        ["Timestamped screenshot capturing exact threatening or harassing wording"],
    ),
    "HATE_OR_DISCRIMINATORY_CONTENT": (
        "GBP-POL-HATE-06",
        "Hate Speech & Discriminatory Content",
        "Content promoting hatred, slurs, or discrimination against protected groups violates Google's Hate Speech policy.",
        ["Timestamped screenshot preserving exact discriminatory language"],
    ),
    "UNSUPPORTED_FACTUAL_ALLEGATION": (
        "GBP-POL-ALLEG-07",
        "Defamation, Misrepresentation & Unverified Factual Claims",
        "Severe factual or criminal accusations require authoritative documentation and manual legal/policy assessment.",
        ["Authoritative licensing, inspection, or billing records addressing the factual claim"],
    ),
}


class ReportDraftingService:
    """Assembles structured, verifiable review reports from verified evidence."""

    def build_dossier(
        self,
        *,
        tenant_id: UUID,
        location_id: UUID,
        review_id: str,
        platform: str,
        policy_categories: list[str],
        evidence_items: list[EvidenceItem],
    ) -> ReviewReportDossier:
        status = (
            ReviewReportStatus.READY_FOR_SUBMISSION
            if evidence_items
            else ReviewReportStatus.EVIDENCE_COLLECTING
        )
        categories_label = ", ".join(policy_categories) if policy_categories else "unclassified"
        summary = (
            f"Prepared legitimate policy-review dossier for review '{review_id}' "
            f"on {platform} referencing [{categories_label}] with "
            f"{len(evidence_items)} supporting evidence item(s)."
        )
        return ReviewReportDossier(
            tenant_id=tenant_id,
            location_id=location_id,
            review_id=review_id,
            platform=platform,
            policy_categories=policy_categories,
            status=status,
            evidence_items=evidence_items,
            executive_summary=summary,
        )

    def build_structured_report(
        self,
        *,
        business_name: str,
        google_location_label: str,
        google_location_id: str | None,
        review_id: str,
        google_review_id: str | None,
        platform: str,
        reviewer_display_name: str | None,
        star_rating: int,
        published_at: datetime | None,
        original_review_text: str,
        suspected_policy_category: str,
        policy_references: list[dict[str, Any]] | None = None,
        violation_explanation: str | None = None,
        missing_information: list[str] | None = None,
        recommended_reporting_action: str | None = None,
        supporting_evidence: list[SupportingEvidenceSummary] | None = None,
        policy_catalog_version: str = "google-gbp-policy-2026.1",
    ) -> StructuredReportDraft:
        """Build the complete 11-field AI-prepared report draft for human review."""
        evidence_list = list(supporting_evidence or [])
        excerpt = " ".join(original_review_text.strip().split())[:240]

        policy_obj: RelevantGooglePolicySummary | None = None
        fallback_missing: list[str] = []

        if policy_references:
            first_ref = policy_references[0]
            policy_obj = RelevantGooglePolicySummary(
                policy_code=str(first_ref.get("policy_code", "GBP-POL-GENERAL")),
                policy_version=str(first_ref.get("policy_version", policy_catalog_version)),
                policy_name=str(first_ref.get("policy_name", suspected_policy_category)),
                policy_explanation=str(first_ref.get("policy_explanation", "")),
            )
            if first_ref.get("relevant_review_excerpt"):
                excerpt = str(first_ref["relevant_review_excerpt"])
        elif suspected_policy_category in _POLICY_FALLBACK_CATALOG:
            code, name, expl, req_ev = _POLICY_FALLBACK_CATALOG[suspected_policy_category]
            policy_obj = RelevantGooglePolicySummary(
                policy_code=code,
                policy_version=policy_catalog_version,
                policy_name=name,
                policy_explanation=expl,
            )
            fallback_missing = list(req_ev)

        combined_missing = list(dict.fromkeys(list(missing_information or [])))
        if not evidence_list and not combined_missing:
            combined_missing = fallback_missing or [
                "Upload at least one supporting screenshot, operational record, or investigation note before human approval."
            ]

        explanation = (violation_explanation or "").strip()
        if not explanation:
            if policy_obj is not None:
                explanation = (
                    f"AI analysis flagged this review under {suspected_policy_category}, "
                    f"referencing {policy_obj.policy_name} ({policy_obj.policy_code}). "
                    "Human verification of the quoted excerpt and supporting records is required prior to reporting."
                )
            else:
                explanation = (
                    f"Review flagged for internal investigation under {suspected_policy_category}. "
                    "Verify whether an applicable Google Business Profile policy violation exists before reporting."
                )

        action = (recommended_reporting_action or "").strip()
        if not action:
            if suspected_policy_category in {
                "GENUINE_NEGATIVE_FEEDBACK",
                "GENUINE_POSITIVE_FEEDBACK",
            }:
                action = "RESPOND_TO_REVIEW — Do not report genuine customer feedback to Google."
            elif combined_missing and not evidence_list:
                action = "REQUEST_MORE_EVIDENCE — Collect verifiable supporting documentation before approval."
            else:
                action = "HUMAN_REVIEW — Business owner should review draft, approve, and submit manually via Google's official Reviews Management Tool."

        guidance = build_google_reporting_guidance(
            policy_code=policy_obj.policy_code if policy_obj else None,
            policy_name=policy_obj.policy_name if policy_obj else None,
            google_location_id=google_location_id,
            google_review_id=google_review_id,
        )

        return StructuredReportDraft(
            business_name=business_name,
            google_location=google_location_label,
            review_reference=ReviewReferenceSummary(
                review_id=review_id,
                google_review_id=google_review_id,
                platform=platform,
                reviewer_display_name=reviewer_display_name,
                star_rating=star_rating,
                published_at=published_at,
            ),
            original_review_text=original_review_text,
            suspected_policy_category=suspected_policy_category,
            relevant_google_policy=policy_obj,
            exact_content_supporting_concern=excerpt,
            supporting_evidence=evidence_list,
            violation_explanation=explanation,
            missing_information=combined_missing,
            recommended_reporting_action=action,
            google_reporting_guidance=guidance,
        )
