export type ReportWorkflowState =
  | "DETECTED"
  | "INVESTIGATING"
  | "NEEDS_EVIDENCE"
  | "READY_FOR_APPROVAL"
  | "APPROVED"
  | "SUBMITTED_EXTERNALLY"
  | "UNDER_REVIEW"
  | "REMOVED"
  | "NOT_REMOVED"
  | "APPEALED"
  | "CLOSED";

export type EvidenceKind =
  | "screenshot"
  | "business_document"
  | "transaction_reference"
  | "appointment_reference"
  | "investigation_note"
  | "outcome_evidence";

export type EvidenceRole = "supporting" | "outcome";

export interface EvidenceHistoryEvent {
  id: string;
  event_type: string;
  actor_user_id?: string | null;
  note: string | null;
  metadata?: Record<string, unknown>;
  created_at: string;
}

export interface EvidenceRecordItem {
  id: string;
  review_id: string;
  report_id: string | null;
  evidence_type: EvidenceKind | string;
  evidence_role: EvidenceRole;
  title: string;
  summary: string;
  source_label: string;
  evidence_date: string | null;
  reference_code: string | null;
  original_filename: string | null;
  content_type: string | null;
  file_size_bytes: number | null;
  has_file: boolean;
  checksum_sha256: string | null;
  malware_scan_status: "clean" | "pending" | "quarantined" | "rejected" | "not_applicable";
  malware_scan_details: string | null;
  verification_status: "pending" | "verified" | "rejected";
  created_at: string;
  history: EvidenceHistoryEvent[];
}

export interface ReportAuditEventItem {
  id: string;
  event_type: string;
  from_status: string | null;
  to_status: string | null;
  actor_user_id?: string | null;
  note: string | null;
  metadata?: Record<string, unknown>;
  created_at: string;
}

export interface GoogleReportingGuidanceInfo {
  official_review_management_tool_url: string;
  official_flag_review_help_url: string;
  official_policy_reference_url: string;
  applicable_policy_code: string | null;
  applicable_policy_name: string | null;
  google_location_id: string | null;
  google_review_id: string | null;
  step_by_step_instructions: string[];
  appeal_instructions: string[];
  automated_submission_supported: false;
  compliance_notice: string;
}

export interface RelevantGooglePolicyInfo {
  policy_code: string;
  policy_version: string;
  policy_name: string;
  policy_explanation: string;
  official_policy_url?: string;
}

export interface ReportDetailRecord {
  id: string;
  review_id: string;
  status: ReportWorkflowState;
  draft_version: number;
  business_name: string;
  google_location: string;
  review_reference: {
    review_id: string;
    google_review_id: string | null;
    platform: string;
    reviewer_display_name: string | null;
    star_rating: number;
    published_at: string | null;
  };
  original_review_text: string;
  suspected_policy_category: string;
  relevant_google_policy: RelevantGooglePolicyInfo | null;
  exact_content_supporting_concern: string;
  supporting_evidence: EvidenceRecordItem[];
  outcome_evidence: EvidenceRecordItem[];
  violation_explanation: string;
  missing_information: string[];
  recommended_reporting_action: string;
  executive_summary: string;
  ai_classification: {
    analysis_id?: string;
    primary_classification: string;
    secondary_classifications: string[];
    violation_likelihood: number;
    evidence_strength: number;
    model_confidence: number;
    prompt_version: string;
    model_name: string;
    adapter_mode: string;
  } | null;
  google_reporting_guidance: GoogleReportingGuidanceInfo;
  non_guarantee_disclaimer: string;
  approved_at: string | null;
  rejected_at: string | null;
  rejection_reason: string | null;
  submitted_externally_at: string | null;
  human_submission_confirmed: boolean;
  platform_case_id: string | null;
  google_response_summary: string | null;
  google_response_at: string | null;
  appealed_at: string | null;
  appeal_notes: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  created_at: string;
  updated_at: string;
  audit_history: ReportAuditEventItem[];
}

export interface ReportingAnalyticsData {
  cases_detected: number;
  cases_approved: number;
  reports_prepared: number;
  reports_submitted_externally: number;
  cases_under_review: number;
  cases_resolved: number;
  cases_removed: number;
  cases_not_removed: number;
  appeals: number;
  avg_time_to_resolution_hours: number | null;
  median_time_to_resolution_hours: number | null;
  status_breakdown: Record<string, number>;
  disclaimer: string;
}

export interface ReportingPreviewWorkspaceData {
  demo_data: boolean;
  workflow_states: ReportWorkflowState[];
  analytics: ReportingAnalyticsData;
  reports: ReportDetailRecord[];
}
