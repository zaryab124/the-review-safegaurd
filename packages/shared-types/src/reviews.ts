export type ReviewPlatform =
  | "google_business_profile"
  | "yelp"
  | "trustpilot"
  | "facebook"
  | "tripadvisor"
  | "manual_import";

export type PolicyViolationCategory =
  | "spam_or_fake_content"
  | "conflict_of_interest"
  | "off_topic"
  | "harassment_or_hate_speech"
  | "impersonation"
  | "personal_information"
  | "none_detected";

export type RiskSeverity = "low" | "medium" | "high" | "critical";

export type ReviewReportStatus =
  | "draft"
  | "evidence_collecting"
  | "ready_for_submission"
  | "submitted"
  | "resolved";

export interface PlatformModuleCapability {
  id: string;
  name: string;
  service_path: string;
  adapter_mode: "production" | "dev_adapter";
  description: string;
  phase_status: "foundation_ready" | "active";
}
