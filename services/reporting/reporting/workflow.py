"""11-state report workflow state machine and official Google reporting guidance."""
from __future__ import annotations

from .contracts import GoogleReportingGuidance, ReportWorkflowState

ALLOWED_REPORT_TRANSITIONS: dict[ReportWorkflowState, frozenset[ReportWorkflowState]] = {
    ReportWorkflowState.DETECTED: frozenset(
        {
            ReportWorkflowState.INVESTIGATING,
            ReportWorkflowState.NEEDS_EVIDENCE,
            ReportWorkflowState.READY_FOR_APPROVAL,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.INVESTIGATING: frozenset(
        {
            ReportWorkflowState.NEEDS_EVIDENCE,
            ReportWorkflowState.READY_FOR_APPROVAL,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.NEEDS_EVIDENCE: frozenset(
        {
            ReportWorkflowState.INVESTIGATING,
            ReportWorkflowState.READY_FOR_APPROVAL,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.READY_FOR_APPROVAL: frozenset(
        {
            ReportWorkflowState.APPROVED,
            ReportWorkflowState.NEEDS_EVIDENCE,
            ReportWorkflowState.INVESTIGATING,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.APPROVED: frozenset(
        {
            ReportWorkflowState.SUBMITTED_EXTERNALLY,
            ReportWorkflowState.READY_FOR_APPROVAL,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.SUBMITTED_EXTERNALLY: frozenset(
        {
            ReportWorkflowState.UNDER_REVIEW,
            ReportWorkflowState.REMOVED,
            ReportWorkflowState.NOT_REMOVED,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.UNDER_REVIEW: frozenset(
        {
            ReportWorkflowState.REMOVED,
            ReportWorkflowState.NOT_REMOVED,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.NOT_REMOVED: frozenset(
        {
            ReportWorkflowState.APPEALED,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.APPEALED: frozenset(
        {
            ReportWorkflowState.UNDER_REVIEW,
            ReportWorkflowState.REMOVED,
            ReportWorkflowState.NOT_REMOVED,
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.REMOVED: frozenset(
        {
            ReportWorkflowState.CLOSED,
        }
    ),
    ReportWorkflowState.CLOSED: frozenset(
        {
            ReportWorkflowState.INVESTIGATING,
        }
    ),
}

RESOLVED_WORKFLOW_STATES: frozenset[ReportWorkflowState] = frozenset(
    {
        ReportWorkflowState.REMOVED,
        ReportWorkflowState.NOT_REMOVED,
        ReportWorkflowState.CLOSED,
    }
)


def parse_workflow_state(raw: str) -> ReportWorkflowState:
    legacy_map = {
        "draft": ReportWorkflowState.DETECTED,
        "evidence_collecting": ReportWorkflowState.NEEDS_EVIDENCE,
        "awaiting_approval": ReportWorkflowState.READY_FOR_APPROVAL,
        "under_review": ReportWorkflowState.UNDER_REVIEW,
        "submitted": ReportWorkflowState.SUBMITTED_EXTERNALLY,
        "resolved": ReportWorkflowState.CLOSED,
        "dismissed": ReportWorkflowState.CLOSED,
    }
    if raw in ReportWorkflowState._value2member_map_:
        return ReportWorkflowState(raw)
    upper = raw.strip().upper()
    if upper in ReportWorkflowState._value2member_map_:
        return ReportWorkflowState(upper)
    lower = raw.strip().lower()
    if lower in legacy_map:
        return legacy_map[lower]
    raise ValueError(f"Unknown report workflow state '{raw}'.")


def validate_report_transition(
    from_state: ReportWorkflowState, to_state: ReportWorkflowState
) -> tuple[bool, str | None]:
    if from_state == to_state:
        return True, None
    allowed = ALLOWED_REPORT_TRANSITIONS.get(from_state, frozenset())
    if to_state not in allowed:
        allowed_labels = ", ".join(sorted(s.value for s in allowed)) or "none"
        return (
            False,
            (
                f"Transition from '{from_state.value}' to '{to_state.value}' is not permitted. "
                f"Allowed next states: {allowed_labels}."
            ),
        )
    return True, None


def build_google_reporting_guidance(
    *,
    policy_code: str | None = None,
    policy_name: str | None = None,
    google_location_id: str | None = None,
    google_review_id: str | None = None,
) -> GoogleReportingGuidance:
    """Return official Google Business Profile reporting URLs and human operator steps."""
    policy_label = (
        f"{policy_name} ({policy_code})"
        if policy_name and policy_code
        else (policy_name or "the closest matching Google Business Profile content policy")
    )
    loc_ref = f" (Location ID: {google_location_id})" if google_location_id else ""
    rev_ref = f" (Review ID: {google_review_id})" if google_review_id else ""

    steps = [
        "1. Verify that this report draft has been reviewed and APPROVED by an authorized business owner or manager.",
        f"2. Open Google's official Reviews Management Tool (https://support.google.com/business/workflow/9945796) while signed into the verified Google Business Profile account{loc_ref}.",
        f"3. Select the target review{rev_ref} and choose 'Report review' using the official policy category matching {policy_label}.",
        "4. Submit only truthful, factual observations supported by your verified evidence. Never fabricate or exaggerate claims.",
        "5. After completing the submission on Google's official portal, return to AI ReviewGuard and click 'Record External Submission' with the exact submission date and any Google case ID.",
    ]

    appeal_steps = [
        "1. If Google marks the review as NOT_REMOVED and you have additional verifiable documentation, open Google's Reviews Management Tool (https://support.google.com/business/workflow/9945796) and select 'Check the status of a review I've already reported and my appeal options'.",
        "2. Submit a single one-time appeal with factual supporting documents (e.g., redacted policy proof or official records) via Google's official appeal workflow.",
        "3. Record the appeal date, Google's email response, and upload outcome evidence in AI ReviewGuard.",
    ]

    return GoogleReportingGuidance(
        applicable_policy_code=policy_code,
        applicable_policy_name=policy_name,
        google_location_id=google_location_id,
        google_review_id=google_review_id,
        step_by_step_instructions=steps,
        appeal_instructions=appeal_steps,
    )
