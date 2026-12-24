import type {
  EvidenceStatus,
  PolicyViolationCategory,
  ReviewPlatform,
  ReviewReportStatus,
  ReviewWorkflowStatus,
  RiskSeverity,
  SentimentLabel
} from "@reviewguard/shared-types";

export function formatNumber(value: number): string {
  return new Intl.NumberFormat("en-US").format(value);
}

export function formatCurrency(amountUsd: number): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0
  }).format(amountUsd);
}

export function formatCompactNumber(value: number): string {
  return new Intl.NumberFormat("en-US", {
    notation: "compact",
    maximumFractionDigits: 1
  }).format(value);
}

export function formatDateShort(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    year: "numeric"
  });
}

export function formatDateTimeShort(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return date.toLocaleString("en-US", {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  });
}

export function formatPlatformLabel(platform: ReviewPlatform): string {
  const map: Record<ReviewPlatform, string> = {
    google_business_profile: "Google Business",
    yelp: "Yelp",
    trustpilot: "Trustpilot",
    facebook: "Facebook",
    tripadvisor: "Tripadvisor",
    manual_import: "Manual Import"
  };
  return map[platform] ?? platform;
}

export function formatClassificationLabel(
  category: PolicyViolationCategory
): string {
  const map: Record<PolicyViolationCategory, string> = {
    spam_or_fake_content: "Spam / Fake Content",
    conflict_of_interest: "Conflict of Interest",
    off_topic: "Off-Topic",
    harassment_or_hate_speech: "Harassment / Hate",
    impersonation: "Impersonation",
    personal_information: "Personal Info (PII)",
    none_detected: "No Violation"
  };
  return map[category] ?? category;
}

export function formatEvidenceLabel(status: EvidenceStatus): string {
  const map: Record<EvidenceStatus, string> = {
    none: "Not Required",
    collecting: "Collecting",
    verified: "Verified",
    insufficient: "Needs Evidence"
  };
  return map[status] ?? status;
}

export function formatWorkflowStatusLabel(status: ReviewWorkflowStatus): string {
  const map: Record<ReviewWorkflowStatus, string> = {
    new: "New",
    monitoring: "Monitoring",
    investigating: "Investigating",
    report_drafted: "Report Drafted",
    awaiting_approval: "Awaiting Approval",
    under_review: "Under Review",
    resolved: "Resolved",
    dismissed: "Dismissed"
  };
  return map[status] ?? status;
}

export function formatReportStatusLabel(status: ReviewReportStatus): string {
  const map: Record<ReviewReportStatus, string> = {
    draft: "Draft",
    evidence_collecting: "Evidence Collecting",
    ready_for_submission: "Awaiting Approval",
    submitted: "Under Review",
    resolved: "Resolved"
  };
  return map[status] ?? status;
}

export function sentimentVariant(
  sentiment: SentimentLabel
): "success" | "secondary" | "destructive" {
  if (sentiment === "positive") return "success";
  if (sentiment === "negative") return "destructive";
  return "secondary";
}

export function severityVariant(
  severity: RiskSeverity
): "destructive" | "warning" | "secondary" {
  if (severity === "critical" || severity === "high") return "destructive";
  if (severity === "medium") return "warning";
  return "secondary";
}

export function workflowStatusVariant(
  status: ReviewWorkflowStatus
): "success" | "warning" | "destructive" | "secondary" | "outline" {
  if (status === "resolved") return "success";
  if (status === "awaiting_approval" || status === "investigating") return "warning";
  if (status === "under_review" || status === "report_drafted") return "outline";
  return "secondary";
}
