import type {
  AgencyClientDetailData,
  AgencyOverviewData,
  AnalyticsScheduleItem,
  ApiErrorEnvelope,
  BrandVoiceSettings,
  BusinessOverviewData,
  BusinessWorkspaceBundle,
  ContactInquiryReceipt,
  ContactInquiryRequest,
  EvaluationReportData,
  EvaluationThresholdsConfig,
  EvidenceRecordItem,
  EvidenceStatus,
  IntelligenceAnalyzeRequestPayload,
  IntelligencePreviewData,
  PaginatedResponse,
  Phase7AnalyticsReport,
  Phase8AgencyClient,
  Phase8AgencyLocation,
  Phase8AgencyTeamMember,
  Phase8AgencyWorkspacePreview,
  Phase8ClientAccessGrant,
  Phase8ClientInvitation,
  Phase8PublicBrandingResponse,
  Phase8WhiteLabelEnvelope,
  Phase8WhiteLabelSettingsPayload,
  Phase9BillingPreviewState,
  Phase9PlanCode,
  Phase10AdminPreviewState,
  PlatformAdminOverviewData,
  ReportDetailRecord,
  ReportingPreviewWorkspaceData,
  ReportWorkflowState,
  ResponseLength,
  ResponseStudioPreviewData,
  ResponseStudioRecord,
  ResponseTone,
  ReviewFilterParams,
  ReviewIntelligenceAnalysisResult,
  ReviewRecord,
  ReviewWorkflowStatus
} from "@reviewguard/shared-types";

export interface ReviewGuardApiAdapter {
  getBusinessOverview(): Promise<BusinessOverviewData>;
  listReviews(params: ReviewFilterParams): Promise<PaginatedResponse<ReviewRecord>>;
  updateReviewStatus(
    reviewId: string,
    payload: { review_status: ReviewWorkflowStatus; evidence_status?: EvidenceStatus }
  ): Promise<ReviewRecord>;
  getBusinessWorkspace(): Promise<BusinessWorkspaceBundle>;
  getAgencyOverview(): Promise<AgencyOverviewData>;
  getAgencyClientDetail(clientId: string): Promise<AgencyClientDetailData>;
  getAdminOverview(): Promise<PlatformAdminOverviewData>;
  submitContactInquiry(
    payload: ContactInquiryRequest
  ): Promise<ContactInquiryReceipt>;
  getIntelligencePreview(): Promise<IntelligencePreviewData>;
  runIntelligencePreviewAnalyze(
    payload: IntelligenceAnalyzeRequestPayload
  ): Promise<ReviewIntelligenceAnalysisResult>;
  runIntelligencePreviewEvaluate(payload: {
    prompt_version: string;
    thresholds: EvaluationThresholdsConfig;
  }): Promise<EvaluationReportData>;
  getReportingPreview(): Promise<ReportingPreviewWorkspaceData>;
  prepareReportingPreviewCase(payload: {
    business_name: string;
    google_location: string;
    reviewer_name?: string | null;
    star_rating: number;
    original_review_text: string;
    suspected_policy_category: string;
  }): Promise<ReportDetailRecord>;
  editReportingPreviewDraft(
    reportId: string,
    payload: {
      business_name?: string;
      google_location?: string;
      suspected_policy_category?: string;
      exact_content_supporting_concern?: string;
      violation_explanation?: string;
      missing_information?: string[];
      recommended_reporting_action?: string;
    }
  ): Promise<ReportDetailRecord>;
  transitionReportingPreview(
    reportId: string,
    payload: { target_status: ReportWorkflowState; note?: string }
  ): Promise<ReportDetailRecord>;
  approveReportingPreview(
    reportId: string,
    payload: { approval_note?: string }
  ): Promise<ReportDetailRecord>;
  rejectReportingPreview(
    reportId: string,
    payload: {
      rejection_reason: string;
      target_status: "NEEDS_EVIDENCE" | "INVESTIGATING" | "CLOSED";
    }
  ): Promise<ReportDetailRecord>;
  recordReportingPreviewSubmission(
    reportId: string,
    payload: {
      human_submission_confirmed: boolean;
      submitted_externally_at: string;
      platform_case_id?: string | null;
      submission_note?: string | null;
    }
  ): Promise<ReportDetailRecord>;
  recordReportingPreviewOutcome(
    reportId: string,
    payload: {
      outcome_status: "UNDER_REVIEW" | "REMOVED" | "NOT_REMOVED" | "APPEALED" | "CLOSED";
      google_response_summary: string;
      google_response_at?: string | null;
      appeal_notes?: string | null;
    }
  ): Promise<ReportDetailRecord>;
  addReportingPreviewEvidenceRecord(payload: {
    report_id: string;
    evidence_type:
      | "transaction_reference"
      | "appointment_reference"
      | "investigation_note"
      | "outcome_evidence";
    evidence_role: "supporting" | "outcome";
    title: string;
    summary: string;
    source_label: string;
    evidence_date?: string | null;
    reference_code?: string | null;
  }): Promise<EvidenceRecordItem>;
  uploadReportingPreviewEvidenceFile(
    formData: FormData
  ): Promise<EvidenceRecordItem>;
  getResponseStudioPreview(): Promise<ResponseStudioPreviewData>;
  updateResponsePreviewBrandVoice(
    payload: BrandVoiceSettings
  ): Promise<BrandVoiceSettings>;
  generateResponsePreview(payload: {
    review_id: string;
    tone?: ResponseTone;
    preferred_length?: ResponseLength;
    language_override?: string | null;
  }): Promise<ResponseStudioRecord>;
  editResponsePreview(
    responseId: string,
    payload: {
      draft_body?: string;
      selected_length?: ResponseLength;
      tone?: ResponseTone;
    }
  ): Promise<ResponseStudioRecord>;
  approveResponsePreview(
    responseId: string,
    payload: { human_reviewed_sensitive: boolean }
  ): Promise<ResponseStudioRecord>;
  publishResponsePreview(responseId: string): Promise<ResponseStudioRecord>;
  getAnalyticsPreview(params: {
    range_days?: number;
    location_id?: string;
    client_id?: string;
  }): Promise<Phase7AnalyticsReport>;
  getAnalyticsPreviewExportUrl(params: {
    format: "csv" | "pdf";
    range_days?: number;
    location_id?: string;
    client_id?: string;
  }): string;
  createAnalyticsPreviewSchedule(payload: {
    name: string;
    cadence: "daily" | "weekly" | "monthly";
    export_format: "pdf" | "csv" | "both";
    recipients: string[];
    client_id?: string | null;
    location_id?: string | null;
  }): Promise<AnalyticsScheduleItem>;
  toggleAnalyticsPreviewSchedule(
    scheduleId: string,
    is_active: boolean
  ): Promise<AnalyticsScheduleItem>;
  deleteAnalyticsPreviewSchedule(scheduleId: string): Promise<{ deleted: boolean }>;
  runAnalyticsPreviewScheduleNow(scheduleId: string): Promise<{
    schedule: AnalyticsScheduleItem;
    notifications_queued: number;
    summary_preview: string;
  }>;
  getAgencyPreviewWorkspace(): Promise<Phase8AgencyWorkspacePreview>;
  createAgencyPreviewClient(payload: {
    name: string;
    industry: string;
    website_url?: string | null;
    contact_email?: string | null;
    account_manager?: string;
  }): Promise<Phase8AgencyClient>;
  addAgencyPreviewLocation(
    clientId: string,
    payload: {
      name: string;
      city?: string | null;
      region?: string | null;
      country_code?: string;
      google_location_id?: string | null;
    }
  ): Promise<Phase8AgencyLocation>;
  inviteAgencyPreviewClient(
    clientId: string,
    payload: {
      invited_email: string;
      invited_role: "BUSINESS_OWNER" | "BUSINESS_MANAGER" | "ANALYST";
      requested_google_scopes: string[];
    }
  ): Promise<Phase8ClientInvitation>;
  updateAgencyPreviewOwnerConsent(
    clientId: string,
    payload: Partial<
      Pick<
        Phase8ClientAccessGrant,
        | "allow_read_reviews"
        | "allow_ai_analysis"
        | "allow_draft_responses"
        | "allow_publish_google_replies"
        | "allow_manage_google_integrations"
        | "allow_export_reports"
        | "is_revoked"
      >
    >
  ): Promise<Phase8ClientAccessGrant>;
  updateAgencyPreviewTeamMember(
    memberId: string,
    payload: {
      client_scope_ids?: string[];
      can_approve_reports?: boolean;
      can_manage_whitelabel?: boolean;
      can_invite_members?: boolean;
    }
  ): Promise<Phase8AgencyTeamMember>;
  updateAgencyPreviewWhiteLabel(
    payload: Phase8WhiteLabelSettingsPayload
  ): Promise<Phase8WhiteLabelEnvelope>;
  getAgencyPreviewPublicBranding(
    slug?: string | null
  ): Promise<Phase8PublicBrandingResponse>;
  getAgencyPreviewBrandedPdfUrl(): string;
  getBillingPreview(country?: string): Promise<Phase9BillingPreviewState>;
  selectBillingPreviewPlan(payload: {
    plan_code: Phase9PlanCode;
    billing_cycle: "monthly" | "annual";
    start_trial?: boolean;
    provider_name?: "test_gateway" | "stripe" | "regional_gateway";
  }): Promise<Phase9BillingPreviewState>;
  triggerBillingPreviewWebhook(payload: {
    event_type:
      | "invoice.paid"
      | "invoice.payment_failed"
      | "subscription.renewed"
      | "subscription.canceled";
  }): Promise<Phase9BillingPreviewState>;
  cancelBillingPreview(payload: {
    cancel_at_period_end: boolean;
  }): Promise<Phase9BillingPreviewState>;
  adminUpdateBillingPreviewPlan(
    planCode: Phase9PlanCode,
    payload: {
      monthly_price_cents?: number;
      annual_price_cents?: number;
      trial_days?: number;
      white_label_enabled?: boolean;
      business_limit?: number;
      location_limit?: number;
      client_limit?: number;
      seat_limit?: number;
      review_sync_limit?: number;
      ai_analysis_limit?: number;
      monthly_ai_token_limit?: number;
      evidence_storage_limit_mb?: number;
      report_generation_limit?: number;
    }
  ): Promise<Phase9BillingPreviewState>;
  getAdminPreview(): Promise<Phase10AdminPreviewState>;
  adminPreviewToggleTenantSuspension(
    tenantId: string,
    payload: { suspend: boolean; reason: string }
  ): Promise<Phase10AdminPreviewState>;
  adminPreviewToggleUserSuspension(
    userId: string,
    payload: { suspend: boolean; reason: string }
  ): Promise<Phase10AdminPreviewState>;
  adminPreviewDisconnectIntegration(
    integrationId: string,
    payload: { reason: string }
  ): Promise<Phase10AdminPreviewState>;
  adminPreviewCreatePrompt(payload: {
    prompt_key: "review_intelligence" | "response_studio" | "analytics_insights";
    version: string;
    model_name: string;
    system_prompt: string;
    change_notes: string;
  }): Promise<Phase10AdminPreviewState>;
  adminPreviewActivatePrompt(
    promptId: string,
    payload: { reason: string }
  ): Promise<Phase10AdminPreviewState>;
  adminPreviewCreatePolicyVersion(payload: {
    catalog_version: string;
    rule_code: string;
    category: string;
    title: string;
    description: string;
    policy_excerpt: string;
  }): Promise<Phase10AdminPreviewState>;
  adminPreviewPublishPolicyVersion(
    versionId: string,
    payload: { reason: string }
  ): Promise<Phase10AdminPreviewState>;
  adminPreviewCreateTicket(payload: {
    tenant_id: string;
    subject: string;
    category: "billing" | "integration" | "ai_quality" | "security" | "agency" | "general";
    priority: "low" | "medium" | "high" | "critical";
    summary: string;
  }): Promise<Phase10AdminPreviewState>;
  adminPreviewUpdateTicket(
    ticketId: string,
    payload: {
      status?: "open" | "in_progress" | "waiting_customer" | "resolved" | "closed";
      internal_notes?: string;
      resolution_summary?: string;
    }
  ): Promise<Phase10AdminPreviewState>;
  adminPreviewUpdateAlert(
    alertId: string,
    payload: { status: "acknowledged" | "resolved" }
  ): Promise<Phase10AdminPreviewState>;
}

class HttpReviewGuardApiAdapter implements ReviewGuardApiAdapter {
  private readonly basePath = "/api/v1";

  private async requestJson<T>(
    path: string,
    init?: RequestInit
  ): Promise<T> {
    const response = await fetch(`${this.basePath}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...(init?.headers || {})
      },
      cache: "no-store"
    });

    const contentType = response.headers.get("content-type") || "";
    const parsed = contentType.includes("application/json")
      ? await response.json()
      : null;

    if (!response.ok) {
      const errEnvelope = parsed as ApiErrorEnvelope | null;
      const msg =
        errEnvelope?.error?.message ||
        `API request failed with HTTP ${response.status}`;
      throw new Error(msg);
    }

    return parsed as T;
  }

  getBusinessOverview(): Promise<BusinessOverviewData> {
    return this.requestJson<BusinessOverviewData>("/dashboard/business/overview");
  }

  listReviews(
    params: ReviewFilterParams
  ): Promise<PaginatedResponse<ReviewRecord>> {
    const search = new URLSearchParams();
    if (params.q) search.set("q", params.q);
    if (params.rating) search.set("rating", String(params.rating));
    if (params.sentiment) search.set("sentiment", params.sentiment);
    if (params.classification) search.set("classification", params.classification);
    if (params.evidence_status) search.set("evidence_status", params.evidence_status);
    if (params.review_status) search.set("review_status", params.review_status);
    if (params.location_id) search.set("location_id", params.location_id);
    if (params.page) search.set("page", String(params.page));
    if (params.page_size) search.set("page_size", String(params.page_size));
    const qs = search.toString();
    return this.requestJson<PaginatedResponse<ReviewRecord>>(
      `/dashboard/business/reviews${qs ? `?${qs}` : ""}`
    );
  }

  updateReviewStatus(
    reviewId: string,
    payload: { review_status: ReviewWorkflowStatus; evidence_status?: EvidenceStatus }
  ): Promise<ReviewRecord> {
    return this.requestJson<ReviewRecord>(
      `/dashboard/business/reviews/${encodeURIComponent(reviewId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload)
      }
    );
  }

  getBusinessWorkspace(): Promise<BusinessWorkspaceBundle> {
    return this.requestJson<BusinessWorkspaceBundle>(
      "/dashboard/business/workspace"
    );
  }

  getAgencyOverview(): Promise<AgencyOverviewData> {
    return this.requestJson<AgencyOverviewData>("/dashboard/agency/overview");
  }

  getAgencyClientDetail(clientId: string): Promise<AgencyClientDetailData> {
    return this.requestJson<AgencyClientDetailData>(
      `/dashboard/agency/clients/${encodeURIComponent(clientId)}`
    );
  }

  getAdminOverview(): Promise<PlatformAdminOverviewData> {
    return this.requestJson<PlatformAdminOverviewData>("/dashboard/admin/overview");
  }

  submitContactInquiry(
    payload: ContactInquiryRequest
  ): Promise<ContactInquiryReceipt> {
    return this.requestJson<ContactInquiryReceipt>("/public/contact", {
      method: "POST",
      body: JSON.stringify(payload)
    });
  }

  getIntelligencePreview(): Promise<IntelligencePreviewData> {
    return this.requestJson<IntelligencePreviewData>(
      "/dashboard/business/intelligence-preview"
    );
  }

  runIntelligencePreviewAnalyze(
    payload: IntelligenceAnalyzeRequestPayload
  ): Promise<ReviewIntelligenceAnalysisResult> {
    return this.requestJson<ReviewIntelligenceAnalysisResult>(
      "/dashboard/business/intelligence-preview/analyze",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  runIntelligencePreviewEvaluate(payload: {
    prompt_version: string;
    thresholds: EvaluationThresholdsConfig;
  }): Promise<EvaluationReportData> {
    return this.requestJson<EvaluationReportData>(
      "/dashboard/business/intelligence-preview/evaluate",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  getReportingPreview(): Promise<ReportingPreviewWorkspaceData> {
    return this.requestJson<ReportingPreviewWorkspaceData>(
      "/dashboard/business/reporting-preview"
    );
  }

  prepareReportingPreviewCase(payload: {
    business_name: string;
    google_location: string;
    reviewer_name?: string | null;
    star_rating: number;
    original_review_text: string;
    suspected_policy_category: string;
  }): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      "/dashboard/business/reporting-preview/prepare",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  editReportingPreviewDraft(
    reportId: string,
    payload: {
      business_name?: string;
      google_location?: string;
      suspected_policy_category?: string;
      exact_content_supporting_concern?: string;
      violation_explanation?: string;
      missing_information?: string[];
      recommended_reporting_action?: string;
    }
  ): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      `/dashboard/business/reporting-preview/reports/${encodeURIComponent(reportId)}/draft`,
      {
        method: "PATCH",
        body: JSON.stringify(payload)
      }
    );
  }

  transitionReportingPreview(
    reportId: string,
    payload: { target_status: ReportWorkflowState; note?: string }
  ): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      `/dashboard/business/reporting-preview/reports/${encodeURIComponent(reportId)}/transition`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  approveReportingPreview(
    reportId: string,
    payload: { approval_note?: string }
  ): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      `/dashboard/business/reporting-preview/reports/${encodeURIComponent(reportId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  rejectReportingPreview(
    reportId: string,
    payload: {
      rejection_reason: string;
      target_status: "NEEDS_EVIDENCE" | "INVESTIGATING" | "CLOSED";
    }
  ): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      `/dashboard/business/reporting-preview/reports/${encodeURIComponent(reportId)}/reject`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  recordReportingPreviewSubmission(
    reportId: string,
    payload: {
      human_submission_confirmed: boolean;
      submitted_externally_at: string;
      platform_case_id?: string | null;
      submission_note?: string | null;
    }
  ): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      `/dashboard/business/reporting-preview/reports/${encodeURIComponent(reportId)}/record-submission`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  recordReportingPreviewOutcome(
    reportId: string,
    payload: {
      outcome_status: "UNDER_REVIEW" | "REMOVED" | "NOT_REMOVED" | "APPEALED" | "CLOSED";
      google_response_summary: string;
      google_response_at?: string | null;
      appeal_notes?: string | null;
    }
  ): Promise<ReportDetailRecord> {
    return this.requestJson<ReportDetailRecord>(
      `/dashboard/business/reporting-preview/reports/${encodeURIComponent(reportId)}/record-outcome`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  addReportingPreviewEvidenceRecord(payload: {
    report_id: string;
    evidence_type:
      | "transaction_reference"
      | "appointment_reference"
      | "investigation_note"
      | "outcome_evidence";
    evidence_role: "supporting" | "outcome";
    title: string;
    summary: string;
    source_label: string;
    evidence_date?: string | null;
    reference_code?: string | null;
  }): Promise<EvidenceRecordItem> {
    return this.requestJson<EvidenceRecordItem>(
      "/dashboard/business/reporting-preview/evidence/records",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  async uploadReportingPreviewEvidenceFile(
    formData: FormData
  ): Promise<EvidenceRecordItem> {
    const response = await fetch(
      `${this.basePath}/dashboard/business/reporting-preview/evidence/upload`,
      {
        method: "POST",
        body: formData,
        cache: "no-store"
      }
    );
    const parsed = await response.json();
    if (!response.ok) {
      const errEnvelope = parsed as ApiErrorEnvelope | null;
      throw new Error(
        errEnvelope?.error?.message ||
          `Evidence upload failed with HTTP ${response.status}`
      );
    }
    return parsed as EvidenceRecordItem;
  }

  getResponseStudioPreview(): Promise<ResponseStudioPreviewData> {
    return this.requestJson<ResponseStudioPreviewData>(
      "/dashboard/business/response-studio-preview"
    );
  }

  updateResponsePreviewBrandVoice(
    payload: BrandVoiceSettings
  ): Promise<BrandVoiceSettings> {
    return this.requestJson<BrandVoiceSettings>(
      "/dashboard/business/response-studio-preview/brand-voice",
      {
        method: "PUT",
        body: JSON.stringify(payload)
      }
    );
  }

  generateResponsePreview(payload: {
    review_id: string;
    tone?: ResponseTone;
    preferred_length?: ResponseLength;
    language_override?: string | null;
  }): Promise<ResponseStudioRecord> {
    return this.requestJson<ResponseStudioRecord>(
      "/dashboard/business/response-studio-preview/generate",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  editResponsePreview(
    responseId: string,
    payload: {
      draft_body?: string;
      selected_length?: ResponseLength;
      tone?: ResponseTone;
    }
  ): Promise<ResponseStudioRecord> {
    return this.requestJson<ResponseStudioRecord>(
      `/dashboard/business/response-studio-preview/responses/${encodeURIComponent(responseId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload)
      }
    );
  }

  approveResponsePreview(
    responseId: string,
    payload: { human_reviewed_sensitive: boolean }
  ): Promise<ResponseStudioRecord> {
    return this.requestJson<ResponseStudioRecord>(
      `/dashboard/business/response-studio-preview/responses/${encodeURIComponent(responseId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  publishResponsePreview(responseId: string): Promise<ResponseStudioRecord> {
    return this.requestJson<ResponseStudioRecord>(
      `/dashboard/business/response-studio-preview/responses/${encodeURIComponent(responseId)}/publish`,
      {
        method: "POST"
      }
    );
  }

  getAnalyticsPreview(params: {
    range_days?: number;
    location_id?: string;
    client_id?: string;
  }): Promise<Phase7AnalyticsReport> {
    const search = new URLSearchParams();
    if (params.range_days !== undefined) search.set("range_days", String(params.range_days));
    if (params.location_id) search.set("location_id", params.location_id);
    if (params.client_id) search.set("client_id", params.client_id);
    const qs = search.toString();
    return this.requestJson<Phase7AnalyticsReport>(
      `/dashboard/analytics-preview${qs ? `?${qs}` : ""}`
    );
  }

  getAnalyticsPreviewExportUrl(params: {
    format: "csv" | "pdf";
    range_days?: number;
    location_id?: string;
    client_id?: string;
  }): string {
    const search = new URLSearchParams({ format: params.format });
    if (params.range_days !== undefined) search.set("range_days", String(params.range_days));
    if (params.location_id) search.set("location_id", params.location_id);
    if (params.client_id) search.set("client_id", params.client_id);
    return `${this.basePath}/dashboard/analytics-preview/export?${search.toString()}`;
  }

  createAnalyticsPreviewSchedule(payload: {
    name: string;
    cadence: "daily" | "weekly" | "monthly";
    export_format: "pdf" | "csv" | "both";
    recipients: string[];
    client_id?: string | null;
    location_id?: string | null;
  }): Promise<AnalyticsScheduleItem> {
    return this.requestJson<AnalyticsScheduleItem>(
      "/dashboard/analytics-preview/schedules",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  toggleAnalyticsPreviewSchedule(
    scheduleId: string,
    is_active: boolean
  ): Promise<AnalyticsScheduleItem> {
    return this.requestJson<AnalyticsScheduleItem>(
      `/dashboard/analytics-preview/schedules/${encodeURIComponent(scheduleId)}`,
      {
        method: "PATCH",
        body: JSON.stringify({ is_active })
      }
    );
  }

  deleteAnalyticsPreviewSchedule(
    scheduleId: string
  ): Promise<{ deleted: boolean }> {
    return this.requestJson<{ deleted: boolean }>(
      `/dashboard/analytics-preview/schedules/${encodeURIComponent(scheduleId)}`,
      { method: "DELETE" }
    );
  }

  runAnalyticsPreviewScheduleNow(scheduleId: string): Promise<{
    schedule: AnalyticsScheduleItem;
    notifications_queued: number;
    summary_preview: string;
  }> {
    return this.requestJson(
      `/dashboard/analytics-preview/schedules/${encodeURIComponent(scheduleId)}/run-now`,
      { method: "POST" }
    );
  }

  getAgencyPreviewWorkspace(): Promise<Phase8AgencyWorkspacePreview> {
    return this.requestJson<Phase8AgencyWorkspacePreview>(
      "/dashboard/agency-preview"
    );
  }

  createAgencyPreviewClient(payload: {
    name: string;
    industry: string;
    website_url?: string | null;
    contact_email?: string | null;
    account_manager?: string;
  }): Promise<Phase8AgencyClient> {
    return this.requestJson<Phase8AgencyClient>(
      "/dashboard/agency-preview/clients",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  addAgencyPreviewLocation(
    clientId: string,
    payload: {
      name: string;
      city?: string | null;
      region?: string | null;
      country_code?: string;
      google_location_id?: string | null;
    }
  ): Promise<Phase8AgencyLocation> {
    return this.requestJson<Phase8AgencyLocation>(
      `/dashboard/agency-preview/clients/${encodeURIComponent(clientId)}/locations`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  inviteAgencyPreviewClient(
    clientId: string,
    payload: {
      invited_email: string;
      invited_role: "BUSINESS_OWNER" | "BUSINESS_MANAGER" | "ANALYST";
      requested_google_scopes: string[];
    }
  ): Promise<Phase8ClientInvitation> {
    return this.requestJson<Phase8ClientInvitation>(
      `/dashboard/agency-preview/clients/${encodeURIComponent(clientId)}/invitations`,
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  updateAgencyPreviewOwnerConsent(
    clientId: string,
    payload: Partial<
      Pick<
        Phase8ClientAccessGrant,
        | "allow_read_reviews"
        | "allow_ai_analysis"
        | "allow_draft_responses"
        | "allow_publish_google_replies"
        | "allow_manage_google_integrations"
        | "allow_export_reports"
        | "is_revoked"
      >
    >
  ): Promise<Phase8ClientAccessGrant> {
    return this.requestJson<Phase8ClientAccessGrant>(
      `/dashboard/agency-preview/clients/${encodeURIComponent(clientId)}/owner-consent`,
      {
        method: "PUT",
        body: JSON.stringify(payload)
      }
    );
  }

  updateAgencyPreviewTeamMember(
    memberId: string,
    payload: {
      client_scope_ids?: string[];
      can_approve_reports?: boolean;
      can_manage_whitelabel?: boolean;
      can_invite_members?: boolean;
    }
  ): Promise<Phase8AgencyTeamMember> {
    return this.requestJson<Phase8AgencyTeamMember>(
      `/dashboard/agency-preview/team/${encodeURIComponent(memberId)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload)
      }
    );
  }

  updateAgencyPreviewWhiteLabel(
    payload: Phase8WhiteLabelSettingsPayload
  ): Promise<Phase8WhiteLabelEnvelope> {
    return this.requestJson<Phase8WhiteLabelEnvelope>(
      "/dashboard/agency-preview/white-label",
      {
        method: "PUT",
        body: JSON.stringify(payload)
      }
    );
  }

  getAgencyPreviewPublicBranding(
    slug?: string | null
  ): Promise<Phase8PublicBrandingResponse> {
    const qs = slug ? `?slug=${encodeURIComponent(slug)}` : "";
    return this.requestJson<Phase8PublicBrandingResponse>(
      `/dashboard/agency-preview/public-branding${qs}`
    );
  }

  getAgencyPreviewBrandedPdfUrl(): string {
    return `${this.basePath}/dashboard/agency-preview/white-label/sample-pdf`;
  }

  getBillingPreview(country?: string): Promise<Phase9BillingPreviewState> {
    const qs = country ? `?country=${encodeURIComponent(country)}` : "";
    return this.requestJson<Phase9BillingPreviewState>(
      `/dashboard/billing-preview${qs}`
    );
  }

  selectBillingPreviewPlan(payload: {
    plan_code: Phase9PlanCode;
    billing_cycle: "monthly" | "annual";
    start_trial?: boolean;
    provider_name?: "test_gateway" | "stripe" | "regional_gateway";
  }): Promise<Phase9BillingPreviewState> {
    return this.requestJson<Phase9BillingPreviewState>(
      "/dashboard/billing-preview/select-plan",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  triggerBillingPreviewWebhook(payload: {
    event_type:
      | "invoice.paid"
      | "invoice.payment_failed"
      | "subscription.renewed"
      | "subscription.canceled";
  }): Promise<Phase9BillingPreviewState> {
    return this.requestJson<Phase9BillingPreviewState>(
      "/dashboard/billing-preview/webhook",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  cancelBillingPreview(payload: {
    cancel_at_period_end: boolean;
  }): Promise<Phase9BillingPreviewState> {
    return this.requestJson<Phase9BillingPreviewState>(
      "/dashboard/billing-preview/cancel",
      {
        method: "POST",
        body: JSON.stringify(payload)
      }
    );
  }

  adminUpdateBillingPreviewPlan(
    planCode: Phase9PlanCode,
    payload: {
      monthly_price_cents?: number;
      annual_price_cents?: number;
      trial_days?: number;
      white_label_enabled?: boolean;
      business_limit?: number;
      location_limit?: number;
      client_limit?: number;
      seat_limit?: number;
      review_sync_limit?: number;
      ai_analysis_limit?: number;
      monthly_ai_token_limit?: number;
      evidence_storage_limit_mb?: number;
      report_generation_limit?: number;
    }
  ): Promise<Phase9BillingPreviewState> {
    return this.requestJson<Phase9BillingPreviewState>(
      `/dashboard/billing-preview/admin/plans/${encodeURIComponent(planCode)}`,
      {
        method: "PATCH",
        body: JSON.stringify(payload)
      }
    );
  }

  getAdminPreview(): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>("/dashboard/admin-preview");
  }

  adminPreviewToggleTenantSuspension(
    tenantId: string,
    payload: { suspend: boolean; reason: string }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/tenants/${encodeURIComponent(tenantId)}/suspension`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewToggleUserSuspension(
    userId: string,
    payload: { suspend: boolean; reason: string }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/users/${encodeURIComponent(userId)}/suspension`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewDisconnectIntegration(
    integrationId: string,
    payload: { reason: string }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/integrations/${encodeURIComponent(integrationId)}/disconnect`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewCreatePrompt(payload: {
    prompt_key: "review_intelligence" | "response_studio" | "analytics_insights";
    version: string;
    model_name: string;
    system_prompt: string;
    change_notes: string;
  }): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      "/dashboard/admin-preview/prompts",
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewActivatePrompt(
    promptId: string,
    payload: { reason: string }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/prompts/${encodeURIComponent(promptId)}/activate`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewCreatePolicyVersion(payload: {
    catalog_version: string;
    rule_code: string;
    category: string;
    title: string;
    description: string;
    policy_excerpt: string;
  }): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      "/dashboard/admin-preview/policy-versions",
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewPublishPolicyVersion(
    versionId: string,
    payload: { reason: string }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/policy-versions/${encodeURIComponent(versionId)}/publish`,
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewCreateTicket(payload: {
    tenant_id: string;
    subject: string;
    category: "billing" | "integration" | "ai_quality" | "security" | "agency" | "general";
    priority: "low" | "medium" | "high" | "critical";
    summary: string;
  }): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      "/dashboard/admin-preview/support/tickets",
      { method: "POST", body: JSON.stringify(payload) }
    );
  }

  adminPreviewUpdateTicket(
    ticketId: string,
    payload: {
      status?: "open" | "in_progress" | "waiting_customer" | "resolved" | "closed";
      internal_notes?: string;
      resolution_summary?: string;
    }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/support/tickets/${encodeURIComponent(ticketId)}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    );
  }

  adminPreviewUpdateAlert(
    alertId: string,
    payload: { status: "acknowledged" | "resolved" }
  ): Promise<Phase10AdminPreviewState> {
    return this.requestJson<Phase10AdminPreviewState>(
      `/dashboard/admin-preview/alerts/${encodeURIComponent(alertId)}`,
      { method: "PATCH", body: JSON.stringify(payload) }
    );
  }
}

export const dashboardApi: ReviewGuardApiAdapter =
  new HttpReviewGuardApiAdapter();
