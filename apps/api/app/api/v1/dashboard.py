from datetime import datetime
from typing import Annotated, Any, Literal

from ai_intelligence import (
    DEFAULT_PROMPT_VERSION,
    AuthorizedBusinessRecord,
    AuthorizedEvidenceInput,
    BrandVoiceConfig,
    EvaluationThresholds,
    PeerReviewSnippet,
    ResponseLength,
    ResponseTone,
)
from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.core.errors import ResourceNotFoundError
from app.services.admin_preview_adapter import (
    AdminInteractivePreviewStore,
    get_admin_preview_store,
)
from app.services.agency_preview_adapter import (
    AgencyInteractivePreviewStore,
    get_agency_preview_store,
)
from app.services.agency_service import WhiteLabelConfigPayload
from app.services.analytics_preview_adapter import (
    AnalyticsInteractivePreviewStore,
    get_analytics_preview_store,
)
from app.services.billing_preview_adapter import (
    BillingInteractivePreviewStore,
    get_billing_preview_store,
)
from app.services.demo_dashboard_adapter import (
    DemoDashboardRepository,
    get_demo_dashboard_repo,
)
from app.services.gbp_preview_adapter import (
    GbpInteractivePreviewStore,
    get_gbp_preview_store,
)
from app.services.intelligence_preview_adapter import (
    IntelligenceInteractivePreviewStore,
    get_intelligence_preview_store,
)
from app.services.reporting_preview_adapter import (
    ReportingInteractivePreviewStore,
    get_reporting_preview_store,
)
from app.services.response_studio_preview_adapter import (
    ResponseStudioInteractivePreviewStore,
    get_response_studio_preview_store,
)

router = APIRouter(tags=["Dashboard (Demo Adapter)"])


class ReviewStatusUpdateRequest(BaseModel):
    review_status: Literal[
        "new",
        "monitoring",
        "investigating",
        "report_drafted",
        "awaiting_approval",
        "under_review",
        "resolved",
        "dismissed",
    ]
    evidence_status: Literal["none", "collecting", "verified", "insufficient"] | None = None


class ContactInquiryPayload(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    work_email: str = Field(min_length=5, max_length=180)
    company_name: str = Field(min_length=2, max_length=140)
    account_type: Literal["business", "agency", "enterprise"] = "business"
    locations_band: str = Field(min_length=1, max_length=40)
    message: str = Field(min_length=10, max_length=2500)


@router.get("/dashboard/business/overview", summary="Business dashboard overview (demo adapter)")
async def business_overview(
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    return repo.get_business_overview()


@router.get("/dashboard/business/reviews", summary="Searchable, paginated reviews table (demo adapter)")
async def business_reviews(
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
    q: str | None = Query(default=None),
    rating: int | None = Query(default=None, ge=1, le=5),
    sentiment: str | None = Query(default=None),
    classification: str | None = Query(default=None),
    evidence_status: str | None = Query(default=None),
    review_status: str | None = Query(default=None),
    location_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=6, ge=1, le=50),
) -> dict[str, Any]:
    return repo.list_reviews(
        q=q,
        rating=rating,
        sentiment=sentiment,
        classification=classification,
        evidence_status=evidence_status,
        review_status=review_status,
        location_id=location_id,
        page=page,
        page_size=page_size,
    )


@router.patch(
    "/dashboard/business/reviews/{review_id}",
    summary="Update workflow status for a demo review",
)
async def update_business_review(
    review_id: str,
    payload: ReviewStatusUpdateRequest,
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    updated = repo.update_review_status(
        review_id=review_id,
        review_status=payload.review_status,
        evidence_status=payload.evidence_status,
    )
    if updated is None:
        raise ResourceNotFoundError("Review", review_id)
    return updated


@router.get(
    "/dashboard/business/workspace",
    summary="Business intelligence, reports, responses, analytics, locations, team, billing, settings",
)
async def business_workspace(
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    return repo.get_business_workspace_bundle()


@router.get("/dashboard/agency/overview", summary="Agency portal overview & portfolio data")
async def agency_overview(
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    return repo.get_agency_overview()


@router.get(
    "/dashboard/agency/clients/{client_id}",
    summary="Client-specific agency dashboard payload",
)
async def agency_client_detail(
    client_id: str,
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    detail = repo.get_agency_client_detail(client_id)
    if detail is None:
        raise ResourceNotFoundError("Agency client", client_id)
    return detail


@router.get("/dashboard/admin/overview", summary="Platform admin telemetry & SaaS analytics")
async def admin_overview(
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    return repo.get_platform_admin_overview()


@router.post("/public/contact", summary="Capture public contact inquiry (dev adapter)")
async def submit_public_contact(
    payload: ContactInquiryPayload,
    repo: Annotated[DemoDashboardRepository, Depends(get_demo_dashboard_repo)],
) -> dict[str, Any]:
    return repo.record_contact_inquiry(payload.model_dump())


class GbpPreviewOAuthAction(BaseModel):
    action: Literal["connect", "refresh", "disconnect"]


class GbpPreviewLocationsBody(BaseModel):
    location_ids: list[str]


class GbpPreviewSyncBody(BaseModel):
    sync_mode: Literal["initial", "incremental", "scheduled"] = "incremental"


class GbpPreviewReplyBody(BaseModel):
    google_location_id: str
    google_review_id: str
    comment: str = Field(min_length=2, max_length=4096)


class GbpPreviewCsvBody(BaseModel):
    google_location_id: str
    location_name: str
    csv_content: str = Field(min_length=10, max_length=500_000)


@router.get("/dashboard/business/gbp-preview", summary="Phase 3 interactive GBP preview state")
async def get_gbp_preview(
    store: Annotated[GbpInteractivePreviewStore, Depends(get_gbp_preview_store)],
) -> dict[str, Any]:
    return await store.get_state()


@router.post("/dashboard/business/gbp-preview/oauth", summary="Connect/refresh/revoke GBP preview")
async def gbp_preview_oauth_action(
    payload: GbpPreviewOAuthAction,
    store: Annotated[GbpInteractivePreviewStore, Depends(get_gbp_preview_store)],
) -> dict[str, Any]:
    return await store.toggle_connection(action=payload.action)


@router.post("/dashboard/business/gbp-preview/locations", summary="Save selected GBP locations")
async def gbp_preview_locations(
    payload: GbpPreviewLocationsBody,
    store: Annotated[GbpInteractivePreviewStore, Depends(get_gbp_preview_store)],
) -> dict[str, Any]:
    return await store.set_connected_locations(payload.location_ids)


@router.post("/dashboard/business/gbp-preview/sync", summary="Run GBP sync in preview workspace")
async def gbp_preview_sync(
    payload: GbpPreviewSyncBody,
    store: Annotated[GbpInteractivePreviewStore, Depends(get_gbp_preview_store)],
) -> dict[str, Any]:
    return await store.sync_locations(sync_mode=payload.sync_mode)


@router.post("/dashboard/business/gbp-preview/reply", summary="Publish approved owner reply")
async def gbp_preview_reply(
    payload: GbpPreviewReplyBody,
    store: Annotated[GbpInteractivePreviewStore, Depends(get_gbp_preview_store)],
) -> dict[str, Any]:
    return await store.publish_reply(
        google_location_id=payload.google_location_id,
        google_review_id=payload.google_review_id,
        comment=payload.comment,
    )


@router.post("/dashboard/business/gbp-preview/import-csv", summary="Import reviews from CSV")
async def gbp_preview_import_csv(
    payload: GbpPreviewCsvBody,
    store: Annotated[GbpInteractivePreviewStore, Depends(get_gbp_preview_store)],
) -> dict[str, Any]:
    return await store.import_csv(
        google_location_id=payload.google_location_id,
        location_name=payload.location_name,
        csv_content=payload.csv_content,
    )


class IntelligencePreviewAnalyzeBody(BaseModel):
    review_id: str = Field(default="sandbox-review", min_length=1, max_length=120)
    business_industry: str = Field(default="general", min_length=2, max_length=80)
    rating: int = Field(ge=1, le=5)
    review_text: str = Field(min_length=1, max_length=10000)
    reviewer_display_name: str | None = None
    prompt_version: str = DEFAULT_PROMPT_VERSION
    force_reanalysis: bool = False
    business_records: list[AuthorizedBusinessRecord] = Field(default_factory=list)
    verified_evidence: list[AuthorizedEvidenceInput] = Field(default_factory=list)
    peer_reviews: list[PeerReviewSnippet] = Field(default_factory=list)


class IntelligencePreviewEvaluateBody(BaseModel):
    prompt_version: str = DEFAULT_PROMPT_VERSION
    thresholds: EvaluationThresholds = Field(default_factory=EvaluationThresholds)


@router.get(
    "/dashboard/business/intelligence-preview",
    summary="Phase 4 interactive AI Review Intelligence preview workspace",
)
async def get_intelligence_preview(
    store: Annotated[
        IntelligenceInteractivePreviewStore, Depends(get_intelligence_preview_store)
    ],
) -> dict[str, Any]:
    return await store.get_state()


@router.post(
    "/dashboard/business/intelligence-preview/analyze",
    summary="Run live 6-stage AI review analysis in preview workspace",
)
async def intelligence_preview_analyze(
    payload: IntelligencePreviewAnalyzeBody,
    store: Annotated[
        IntelligenceInteractivePreviewStore, Depends(get_intelligence_preview_store)
    ],
) -> dict[str, Any]:
    return await store.analyze(
        review_id=payload.review_id,
        business_industry=payload.business_industry,
        rating=payload.rating,
        review_text=payload.review_text,
        reviewer_display_name=payload.reviewer_display_name,
        business_records=payload.business_records,
        verified_evidence=payload.verified_evidence,
        peer_reviews=payload.peer_reviews,
        prompt_version=payload.prompt_version,
        force_reanalysis=payload.force_reanalysis,
    )


@router.post(
    "/dashboard/business/intelligence-preview/evaluate",
    summary="Run multi-industry/multi-language evaluation suite in preview workspace",
)
async def intelligence_preview_evaluate(
    payload: IntelligencePreviewEvaluateBody,
    store: Annotated[
        IntelligenceInteractivePreviewStore, Depends(get_intelligence_preview_store)
    ],
) -> dict[str, Any]:
    return await store.run_evaluation(
        prompt_version=payload.prompt_version,
        thresholds=payload.thresholds,
    )


# ---------------------------------------------------------------------------
# Phase 5 Interactive Evidence & Reporting Center Preview Endpoints
# ---------------------------------------------------------------------------


class ReportingPreviewPrepareBody(BaseModel):
    business_name: str = Field(min_length=2, max_length=180)
    google_location: str = Field(min_length=2, max_length=240)
    reviewer_name: str | None = None
    star_rating: int = Field(default=1, ge=1, le=5)
    original_review_text: str = Field(min_length=5, max_length=6000)
    suspected_policy_category: str = Field(default="POTENTIAL_SPAM", min_length=2, max_length=80)


class ReportingPreviewDraftBody(BaseModel):
    business_name: str | None = None
    google_location: str | None = None
    suspected_policy_category: str | None = None
    exact_content_supporting_concern: str | None = None
    violation_explanation: str | None = None
    missing_information: list[str] | None = None
    recommended_reporting_action: str | None = None


class ReportingPreviewTransitionBody(BaseModel):
    target_status: str
    note: str | None = None


class ReportingPreviewApproveBody(BaseModel):
    approval_note: str | None = None


class ReportingPreviewRejectBody(BaseModel):
    rejection_reason: str = Field(min_length=5, max_length=1000)
    target_status: Literal["NEEDS_EVIDENCE", "INVESTIGATING", "CLOSED"] = "NEEDS_EVIDENCE"


class ReportingPreviewSubmitBody(BaseModel):
    human_submission_confirmed: bool
    submitted_externally_at: datetime
    platform_case_id: str | None = None
    submission_note: str | None = None


class ReportingPreviewOutcomeBody(BaseModel):
    outcome_status: Literal["UNDER_REVIEW", "REMOVED", "NOT_REMOVED", "APPEALED", "CLOSED"]
    google_response_summary: str = Field(min_length=3, max_length=3000)
    google_response_at: datetime | None = None
    appeal_notes: str | None = None


class ReportingPreviewEvidenceRecordBody(BaseModel):
    report_id: str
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
    reference_code: str | None = None


@router.get(
    "/dashboard/business/reporting-preview",
    summary="Phase 5 interactive AI Evidence & Reporting Center preview workspace",
)
async def get_reporting_preview(
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.get_state()


@router.post(
    "/dashboard/business/reporting-preview/prepare",
    summary="Prepare a new 11-field AI report draft in preview workspace",
)
async def reporting_preview_prepare(
    payload: ReportingPreviewPrepareBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.prepare_new_case(**payload.model_dump())


@router.patch(
    "/dashboard/business/reporting-preview/reports/{report_id}/draft",
    summary="Edit structured report draft in preview workspace",
)
async def reporting_preview_edit_draft(
    report_id: str,
    payload: ReportingPreviewDraftBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.edit_draft(report_id, payload.model_dump(exclude_none=True))


@router.post(
    "/dashboard/business/reporting-preview/reports/{report_id}/transition",
    summary="Transition report workflow state in preview workspace",
)
async def reporting_preview_transition(
    report_id: str,
    payload: ReportingPreviewTransitionBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.transition(report_id, payload.target_status, payload.note)


@router.post(
    "/dashboard/business/reporting-preview/reports/{report_id}/approve",
    summary="Approve report draft in preview workspace",
)
async def reporting_preview_approve(
    report_id: str,
    payload: ReportingPreviewApproveBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.approve(report_id, payload.approval_note)


@router.post(
    "/dashboard/business/reporting-preview/reports/{report_id}/reject",
    summary="Reject report recommendation in preview workspace",
)
async def reporting_preview_reject(
    report_id: str,
    payload: ReportingPreviewRejectBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.reject(report_id, payload.rejection_reason, payload.target_status)


@router.post(
    "/dashboard/business/reporting-preview/reports/{report_id}/record-submission",
    summary="Record human-confirmed external Google submission in preview workspace",
)
async def reporting_preview_record_submission(
    report_id: str,
    payload: ReportingPreviewSubmitBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.record_submission(
        report_id,
        human_submission_confirmed=payload.human_submission_confirmed,
        submitted_externally_at=payload.submitted_externally_at,
        platform_case_id=payload.platform_case_id,
        submission_note=payload.submission_note,
    )


@router.post(
    "/dashboard/business/reporting-preview/reports/{report_id}/record-outcome",
    summary="Record Google moderation outcome or appeal in preview workspace",
)
async def reporting_preview_record_outcome(
    report_id: str,
    payload: ReportingPreviewOutcomeBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.record_outcome(
        report_id,
        outcome_status=payload.outcome_status,
        google_response_summary=payload.google_response_summary,
        google_response_at=payload.google_response_at,
        appeal_notes=payload.appeal_notes,
    )


@router.post(
    "/dashboard/business/reporting-preview/evidence/records",
    summary="Add transaction/appointment ref or investigation note in preview workspace",
)
async def reporting_preview_add_evidence_record(
    payload: ReportingPreviewEvidenceRecordBody,
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
) -> dict[str, Any]:
    return store.add_evidence_record(**payload.model_dump())


@router.post(
    "/dashboard/business/reporting-preview/evidence/upload",
    summary="Upload and malware-scan screenshot/document/outcome file in preview workspace",
)
async def reporting_preview_upload_evidence(
    store: Annotated[ReportingInteractivePreviewStore, Depends(get_reporting_preview_store)],
    file: Annotated[UploadFile, File(...)],
    report_id: Annotated[str, Form(...)],
    evidence_type: Annotated[
        Literal["screenshot", "business_document", "outcome_evidence"], Form(...)
    ] = "screenshot",
    evidence_role: Annotated[Literal["supporting", "outcome"], Form(...)] = "supporting",
    title: Annotated[str, Form(min_length=2, max_length=180)] = "Uploaded Evidence",
    summary: Annotated[str, Form(min_length=3, max_length=3000)] = "Uploaded supporting file.",
    source_label: Annotated[str, Form(min_length=2, max_length=120)] = "business_owner",
    evidence_date: Annotated[datetime | None, Form()] = None,
    reference_code: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    raw_bytes = await file.read()
    return store.upload_evidence_file(
        report_id=report_id,
        filename=file.filename or "upload.bin",
        content_type=file.content_type or "application/octet-stream",
        data=raw_bytes,
        evidence_type=evidence_type,
        evidence_role=evidence_role,
        title=title,
        summary=summary,
        source_label=source_label,
        evidence_date=evidence_date,
        reference_code=reference_code,
    )


# ---------------------------------------------------------------------------
# Phase 6 Interactive AI Response Studio Preview Endpoints
# ---------------------------------------------------------------------------


class ResponsePreviewGenerateBody(BaseModel):
    review_id: str
    tone: ResponseTone | None = None
    preferred_length: ResponseLength = ResponseLength.MEDIUM
    language_override: str | None = None


class ResponsePreviewEditBody(BaseModel):
    draft_body: str | None = Field(default=None, min_length=5, max_length=4096)
    selected_length: ResponseLength | None = None
    tone: ResponseTone | None = None


class ResponsePreviewApproveBody(BaseModel):
    human_reviewed_sensitive: bool = False


@router.get(
    "/dashboard/business/response-studio-preview",
    summary="Phase 6 interactive AI Response Studio preview state",
)
async def get_response_studio_preview(
    store: Annotated[
        ResponseStudioInteractivePreviewStore,
        Depends(get_response_studio_preview_store),
    ],
) -> dict[str, Any]:
    return await store.get_state()


@router.put(
    "/dashboard/business/response-studio-preview/brand-voice",
    summary="Update Brand Voice configuration in Response Studio preview",
)
async def update_response_preview_brand_voice(
    payload: BrandVoiceConfig,
    store: Annotated[
        ResponseStudioInteractivePreviewStore,
        Depends(get_response_studio_preview_store),
    ],
) -> dict[str, Any]:
    return await store.update_brand_voice(payload)


@router.post(
    "/dashboard/business/response-studio-preview/generate",
    summary="Generate short/medium/detailed multilingual AI replies in preview",
)
async def generate_response_preview(
    payload: ResponsePreviewGenerateBody,
    store: Annotated[
        ResponseStudioInteractivePreviewStore,
        Depends(get_response_studio_preview_store),
    ],
) -> dict[str, Any]:
    return await store.generate_for_review(
        review_id=payload.review_id,
        tone=payload.tone,
        preferred_length=payload.preferred_length,
        language_override=payload.language_override,
    )


@router.patch(
    "/dashboard/business/response-studio-preview/responses/{response_id}",
    summary="Edit response draft & re-scan privacy/repetition in preview",
)
async def edit_response_preview(
    response_id: str,
    payload: ResponsePreviewEditBody,
    store: Annotated[
        ResponseStudioInteractivePreviewStore,
        Depends(get_response_studio_preview_store),
    ],
) -> dict[str, Any]:
    return await store.edit_draft(
        response_id,
        draft_body=payload.draft_body,
        selected_length=payload.selected_length,
        tone=payload.tone,
    )


@router.post(
    "/dashboard/business/response-studio-preview/responses/{response_id}/approve",
    summary="Approve response draft in preview",
)
async def approve_response_preview(
    response_id: str,
    payload: ResponsePreviewApproveBody,
    store: Annotated[
        ResponseStudioInteractivePreviewStore,
        Depends(get_response_studio_preview_store),
    ],
) -> dict[str, Any]:
    return await store.approve(
        response_id, human_reviewed_sensitive=payload.human_reviewed_sensitive
    )


@router.post(
    "/dashboard/business/response-studio-preview/responses/{response_id}/publish",
    summary="Publish approved response through GBP adapter in preview",
)
async def publish_response_preview(
    response_id: str,
    store: Annotated[
        ResponseStudioInteractivePreviewStore,
        Depends(get_response_studio_preview_store),
    ],
) -> dict[str, Any]:
    return await store.publish_to_google(response_id)


# ---------------------------------------------------------------------------
# Phase 7 Interactive Analytics, Agency BI, Exports & Schedules Preview
# ---------------------------------------------------------------------------


class AnalyticsPreviewScheduleCreateBody(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    cadence: Literal["daily", "weekly", "monthly"] = "weekly"
    export_format: Literal["pdf", "csv", "both"] = "pdf"
    recipients: list[str] = Field(min_length=1, max_length=25)
    client_id: str | None = None
    location_id: str | None = None


class AnalyticsPreviewScheduleToggleBody(BaseModel):
    is_active: bool


@router.get(
    "/dashboard/analytics-preview",
    summary="Phase 7 interactive Business & Agency Analytics preview",
)
async def get_analytics_preview(
    store: Annotated[
        AnalyticsInteractivePreviewStore, Depends(get_analytics_preview_store)
    ],
    range_days: Annotated[int | None, Query(ge=0, le=365)] = 30,
    location_id: Annotated[str | None, Query()] = None,
    client_id: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    return store.get_analytics(
        range_days=range_days if range_days and range_days > 0 else None,
        location_id=location_id,
        client_id=client_id,
    )


@router.get(
    "/dashboard/analytics-preview/export",
    summary="Download real CSV or PDF report from Phase 7 analytics preview",
)
async def export_analytics_preview(
    store: Annotated[
        AnalyticsInteractivePreviewStore, Depends(get_analytics_preview_store)
    ],
    export_format: Annotated[Literal["csv", "pdf"], Query(alias="format")] = "csv",
    range_days: Annotated[int | None, Query(ge=0, le=365)] = 30,
    location_id: Annotated[str | None, Query()] = None,
    client_id: Annotated[str | None, Query()] = None,
) -> Response:
    raw, media_type, filename = store.export_report(
        export_format=export_format,
        range_days=range_days if range_days and range_days > 0 else None,
        location_id=location_id,
        client_id=client_id,
    )
    return Response(
        content=raw,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post(
    "/dashboard/analytics-preview/schedules",
    summary="Create scheduled analytics summary in preview",
)
async def create_analytics_preview_schedule(
    payload: AnalyticsPreviewScheduleCreateBody,
    store: Annotated[
        AnalyticsInteractivePreviewStore, Depends(get_analytics_preview_store)
    ],
) -> dict[str, Any]:
    return store.create_schedule(**payload.model_dump())


@router.patch(
    "/dashboard/analytics-preview/schedules/{schedule_id}",
    summary="Pause or resume scheduled analytics summary in preview",
)
async def toggle_analytics_preview_schedule(
    schedule_id: str,
    payload: AnalyticsPreviewScheduleToggleBody,
    store: Annotated[
        AnalyticsInteractivePreviewStore, Depends(get_analytics_preview_store)
    ],
) -> dict[str, Any]:
    return store.toggle_schedule(schedule_id, payload.is_active)


@router.delete(
    "/dashboard/analytics-preview/schedules/{schedule_id}",
    summary="Delete scheduled analytics summary in preview",
)
async def delete_analytics_preview_schedule(
    schedule_id: str,
    store: Annotated[
        AnalyticsInteractivePreviewStore, Depends(get_analytics_preview_store)
    ],
) -> dict[str, Any]:
    store.delete_schedule(schedule_id)
    return {"deleted": True, "id": schedule_id}


@router.post(
    "/dashboard/analytics-preview/schedules/{schedule_id}/run-now",
    summary="Trigger scheduled analytics summary dispatch now in preview",
)
async def run_analytics_preview_schedule_now(
    schedule_id: str,
    store: Annotated[
        AnalyticsInteractivePreviewStore, Depends(get_analytics_preview_store)
    ],
) -> dict[str, Any]:
    return store.run_schedule_now(schedule_id)


# ---------------------------------------------------------------------------
# Phase 8 Interactive Agency Management, Client Consent & White-Label Preview
# ---------------------------------------------------------------------------


class AgencyPreviewCreateClientBody(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    industry: str = Field(min_length=2, max_length=100)
    website_url: str | None = None
    contact_email: str | None = None
    account_manager: str = "Natalie Ross"


class AgencyPreviewAddLocationBody(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    city: str | None = None
    region: str | None = None
    country_code: str = Field(default="US", min_length=2, max_length=2)
    google_location_id: str | None = None


class AgencyPreviewInviteClientBody(BaseModel):
    invited_email: str = Field(min_length=5, max_length=180)
    invited_role: Literal["BUSINESS_OWNER", "BUSINESS_MANAGER", "ANALYST"] = "BUSINESS_OWNER"
    requested_google_scopes: list[str] = Field(
        default_factory=lambda: ["read_reviews", "ai_analysis", "draft_responses"]
    )


class AgencyPreviewGrantUpdateBody(BaseModel):
    allow_read_reviews: bool | None = None
    allow_ai_analysis: bool | None = None
    allow_draft_responses: bool | None = None
    allow_publish_google_replies: bool | None = None
    allow_manage_google_integrations: bool | None = None
    allow_export_reports: bool | None = None
    is_revoked: bool | None = None


class AgencyPreviewMemberUpdateBody(BaseModel):
    client_scope_ids: list[str] | None = None
    can_approve_reports: bool | None = None
    can_manage_whitelabel: bool | None = None
    can_invite_members: bool | None = None


@router.get(
    "/dashboard/agency-preview",
    summary="Phase 8 interactive Agency Management, Usage & White-Label preview workspace",
)
async def get_agency_preview(
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.get_workspace()


@router.post(
    "/dashboard/agency-preview/clients",
    summary="Create a new managed client in Phase 8 agency preview",
)
async def agency_preview_create_client(
    payload: AgencyPreviewCreateClientBody,
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.create_client(**payload.model_dump())


@router.post(
    "/dashboard/agency-preview/clients/{client_id}/locations",
    summary="Add a location to a managed client in Phase 8 agency preview",
)
async def agency_preview_add_location(
    client_id: str,
    payload: AgencyPreviewAddLocationBody,
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.add_client_location(client_id=client_id, **payload.model_dump())


@router.post(
    "/dashboard/agency-preview/clients/{client_id}/invitations",
    summary="Send a client owner/manager invitation in Phase 8 agency preview",
)
async def agency_preview_invite_client(
    client_id: str,
    payload: AgencyPreviewInviteClientBody,
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.invite_client(client_id=client_id, **payload.model_dump())


@router.put(
    "/dashboard/agency-preview/clients/{client_id}/owner-consent",
    summary="Simulate sovereign Client Owner updating or revoking agency Google access",
)
async def agency_preview_owner_consent(
    client_id: str,
    payload: AgencyPreviewGrantUpdateBody,
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.simulate_client_owner_grant_update(
        client_id=client_id, updates=payload.model_dump(exclude_none=True)
    )


@router.patch(
    "/dashboard/agency-preview/team/{member_id}",
    summary="Update team member assigned client scopes & granular permissions in preview",
)
async def agency_preview_update_member(
    member_id: str,
    payload: AgencyPreviewMemberUpdateBody,
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.update_member_permissions(member_id=member_id, **payload.model_dump())


@router.put(
    "/dashboard/agency-preview/white-label",
    summary="Update full Phase 8 White-Label settings in agency preview",
)
async def agency_preview_update_white_label(
    payload: WhiteLabelConfigPayload,
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> dict[str, Any]:
    return store.update_white_label(payload)


@router.get(
    "/dashboard/agency-preview/public-branding",
    summary="Resolve white-label login branding for ?agency=<slug> preview",
)
async def agency_preview_public_branding(
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
    slug: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    return store.get_public_branding(slug)


@router.get(
    "/dashboard/agency-preview/white-label/sample-pdf",
    summary="Download real PDF stamped with the agency's live White-Label report branding",
)
async def agency_preview_white_label_pdf(
    store: Annotated[AgencyInteractivePreviewStore, Depends(get_agency_preview_store)],
) -> Response:
    raw, media_type, filename = store.export_branded_sample_pdf()
    return Response(
        content=raw,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


# ---------------------------------------------------------------------------
# Phase 9 Interactive SaaS Billing, Metering & Admin Plan Config Preview
# ---------------------------------------------------------------------------


class BillingPreviewChangePlanBody(BaseModel):
    plan_code: Literal["starter", "growth", "professional", "agency", "enterprise"]
    billing_cycle: Literal["monthly", "annual"] = "monthly"
    start_trial: bool = False
    provider_name: Literal["test_gateway", "stripe", "regional_gateway"] | None = None


class BillingPreviewWebhookBody(BaseModel):
    event_type: Literal[
        "invoice.paid",
        "invoice.payment_failed",
        "subscription.renewed",
        "subscription.canceled",
    ]


class BillingPreviewCancelBody(BaseModel):
    cancel_at_period_end: bool = True


class BillingPreviewAdminPlanUpdateBody(BaseModel):
    monthly_price_cents: int | None = Field(default=None, ge=0)
    annual_price_cents: int | None = Field(default=None, ge=0)
    trial_days: int | None = Field(default=None, ge=0, le=90)
    white_label_enabled: bool | None = None
    business_limit: int | None = Field(default=None, ge=1)
    location_limit: int | None = Field(default=None, ge=1)
    client_limit: int | None = Field(default=None, ge=1)
    seat_limit: int | None = Field(default=None, ge=1)
    review_sync_limit: int | None = Field(default=None, ge=100)
    ai_analysis_limit: int | None = Field(default=None, ge=10)
    monthly_ai_token_limit: int | None = Field(default=None, ge=10_000)
    evidence_storage_limit_mb: int | None = Field(default=None, ge=50)
    report_generation_limit: int | None = Field(default=None, ge=1)


@router.get(
    "/dashboard/billing-preview",
    summary="Phase 9 interactive SaaS Billing, 7-metric Usage & Plan Config preview",
)
async def get_billing_preview(
    store: Annotated[BillingInteractivePreviewStore, Depends(get_billing_preview_store)],
    country: Annotated[str | None, Query(min_length=2, max_length=2)] = None,
) -> dict[str, Any]:
    return store.get_state(country_code=country)


@router.post(
    "/dashboard/billing-preview/select-plan",
    summary="Select, upgrade, downgrade or start trial in Phase 9 billing preview",
)
async def billing_preview_select_plan(
    payload: BillingPreviewChangePlanBody,
    store: Annotated[BillingInteractivePreviewStore, Depends(get_billing_preview_store)],
) -> dict[str, Any]:
    return store.change_plan(**payload.model_dump())


@router.post(
    "/dashboard/billing-preview/webhook",
    summary="Execute real HMAC-signed test-mode payment webhook event in preview",
)
async def billing_preview_webhook(
    payload: BillingPreviewWebhookBody,
    store: Annotated[BillingInteractivePreviewStore, Depends(get_billing_preview_store)],
) -> dict[str, Any]:
    return store.simulate_signed_webhook(event_type=payload.event_type)


@router.post(
    "/dashboard/billing-preview/cancel",
    summary="Cancel subscription in Phase 9 billing preview",
)
async def billing_preview_cancel(
    payload: BillingPreviewCancelBody,
    store: Annotated[BillingInteractivePreviewStore, Depends(get_billing_preview_store)],
) -> dict[str, Any]:
    return store.cancel_subscription(cancel_at_period_end=payload.cancel_at_period_end)


@router.patch(
    "/dashboard/billing-preview/admin/plans/{plan_code}",
    summary="Platform Admin: edit subscription tier limits & pricing in Phase 9 preview",
)
async def billing_preview_admin_update_plan(
    plan_code: str,
    payload: BillingPreviewAdminPlanUpdateBody,
    store: Annotated[BillingInteractivePreviewStore, Depends(get_billing_preview_store)],
) -> dict[str, Any]:
    return store.admin_update_plan(
        plan_code=plan_code, updates=payload.model_dump(exclude_none=True)
    )


# ---------------------------------------------------------------------------
# Phase 10 Interactive Super-Admin, Governance, Support & Monitoring Preview
# ---------------------------------------------------------------------------


class AdminPreviewSuspendBody(BaseModel):
    suspend: bool
    reason: str = Field(min_length=5, max_length=400)


class AdminPreviewDisconnectBody(BaseModel):
    reason: str = Field(min_length=5, max_length=400)


class AdminPreviewCreatePromptBody(BaseModel):
    prompt_key: Literal["review_intelligence", "response_studio", "analytics_insights"]
    version: str = Field(min_length=3, max_length=60)
    model_name: str = "gemini-2.5-flash"
    system_prompt: str = Field(min_length=10, max_length=8000)
    change_notes: str = Field(min_length=3, max_length=500)


class AdminPreviewCreatePolicyBody(BaseModel):
    catalog_version: str = Field(min_length=4, max_length=60)
    rule_code: str = Field(min_length=3, max_length=80)
    category: str = Field(min_length=3, max_length=80)
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=1000)
    policy_excerpt: str = Field(min_length=5, max_length=1000)


class AdminPreviewCreateTicketBody(BaseModel):
    tenant_id: str
    subject: str = Field(min_length=3, max_length=200)
    category: Literal["billing", "integration", "ai_quality", "security", "agency", "general"] = "general"
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    summary: str = Field(min_length=5, max_length=2000)


class AdminPreviewUpdateTicketBody(BaseModel):
    status: Literal["open", "in_progress", "waiting_customer", "resolved", "closed"] | None = None
    internal_notes: str | None = None
    resolution_summary: str | None = None


class AdminPreviewAlertActionBody(BaseModel):
    status: Literal["acknowledged", "resolved"]


@router.get(
    "/dashboard/admin-preview",
    summary="Phase 10 interactive Super-Admin Overview, Governance, Support & Monitoring preview",
)
async def get_admin_preview(
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.get_state()


@router.post("/dashboard/admin-preview/tenants/{tenant_id}/suspension")
async def admin_preview_tenant_suspension(
    tenant_id: str,
    payload: AdminPreviewSuspendBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.toggle_tenant_suspension(
        tenant_id=tenant_id, suspend=payload.suspend, reason=payload.reason
    )


@router.post("/dashboard/admin-preview/users/{user_id}/suspension")
async def admin_preview_user_suspension(
    user_id: str,
    payload: AdminPreviewSuspendBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.toggle_user_suspension(
        user_id=user_id, suspend=payload.suspend, reason=payload.reason
    )


@router.post("/dashboard/admin-preview/integrations/{integration_id}/disconnect")
async def admin_preview_disconnect_integration(
    integration_id: str,
    payload: AdminPreviewDisconnectBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.disconnect_integration(
        integration_id=integration_id, reason=payload.reason
    )


@router.post("/dashboard/admin-preview/prompts")
async def admin_preview_create_prompt(
    payload: AdminPreviewCreatePromptBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.create_prompt(**payload.model_dump())


@router.post("/dashboard/admin-preview/prompts/{prompt_id}/activate")
async def admin_preview_activate_prompt(
    prompt_id: str,
    payload: AdminPreviewDisconnectBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.activate_prompt(prompt_id=prompt_id, reason=payload.reason)


@router.post("/dashboard/admin-preview/policy-versions")
async def admin_preview_create_policy(
    payload: AdminPreviewCreatePolicyBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.create_policy_version(**payload.model_dump())


@router.post("/dashboard/admin-preview/policy-versions/{version_id}/publish")
async def admin_preview_publish_policy(
    version_id: str,
    payload: AdminPreviewDisconnectBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.publish_policy_version(version_id=version_id, reason=payload.reason)


@router.post("/dashboard/admin-preview/support/tickets")
async def admin_preview_create_ticket(
    payload: AdminPreviewCreateTicketBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.create_ticket(**payload.model_dump())


@router.patch("/dashboard/admin-preview/support/tickets/{ticket_id}")
async def admin_preview_update_ticket(
    ticket_id: str,
    payload: AdminPreviewUpdateTicketBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.update_ticket(
        ticket_id=ticket_id,
        status_val=payload.status,
        internal_notes=payload.internal_notes,
        resolution_summary=payload.resolution_summary,
    )


@router.patch("/dashboard/admin-preview/alerts/{alert_id}")
async def admin_preview_update_alert(
    alert_id: str,
    payload: AdminPreviewAlertActionBody,
    store: Annotated[AdminInteractivePreviewStore, Depends(get_admin_preview_store)],
) -> dict[str, Any]:
    return store.update_alert(alert_id=alert_id, target_status=payload.status)
