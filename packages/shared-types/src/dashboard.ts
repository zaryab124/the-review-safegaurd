import type {
  PolicyViolationCategory,
  ReviewPlatform,
  ReviewReportStatus,
  RiskSeverity
} from "./reviews";
import type { TeamRole, TenantStatus, TenantType } from "./tenancy";

export interface DataSourceMeta {
  is_demo_data: boolean;
  data_source: "demo_adapter" | "live_database";
  notice: string;
  generated_at: string;
}

export interface PaginatedMeta {
  page: number;
  page_size: number;
  total_items: number;
  total_pages: number;
}

export interface PaginatedResponse<T> {
  meta: DataSourceMeta;
  pagination: PaginatedMeta;
  items: T[];
}

export type SentimentLabel = "positive" | "neutral" | "negative";
export type EvidenceStatus = "none" | "collecting" | "verified" | "insufficient";
export type ReviewWorkflowStatus =
  | "new"
  | "monitoring"
  | "investigating"
  | "report_drafted"
  | "awaiting_approval"
  | "under_review"
  | "resolved"
  | "dismissed";

export interface KpiMetric {
  id: string;
  label: string;
  value: number;
  formatted_value: string;
  delta_label: string;
  trend: "up" | "down" | "flat";
  tone: "default" | "positive" | "warning" | "danger";
}

export interface SentimentSlice {
  sentiment: SentimentLabel;
  count: number;
  percentage: number;
}

export interface RatingTrendPoint {
  period: string;
  average_rating: number;
  review_count: number;
  flagged_count: number;
}

export interface LocationPerformanceItem {
  id: string;
  name: string;
  city: string;
  region: string;
  total_reviews: number;
  average_rating: number;
  flagged_reviews: number;
  open_reports: number;
  response_rate: number;
  sync_status: "synced" | "dev_adapter" | "attention";
}

export interface ActivityFeedItem {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  target: string;
  category: "ai_detection" | "report" | "response" | "team" | "system";
}

export interface BusinessOverviewData {
  meta: DataSourceMeta;
  workspace_name: string;
  tenant_id: string;
  summary: {
    total_reviews: number;
    total_reviews_delta: string;
    average_rating: number;
    average_rating_delta: string;
    potential_policy_violations: number;
    potential_policy_violations_delta: string;
    reviews_requiring_investigation: number;
    reports_awaiting_approval: number;
    reports_under_review: number;
  };
  sentiment_distribution: SentimentSlice[];
  rating_trends: RatingTrendPoint[];
  location_performance: LocationPerformanceItem[];
  recent_activity: ActivityFeedItem[];
}

export interface ReviewEvidenceRecord {
  id: string;
  title: string;
  evidence_type: string;
  status: "verified" | "pending" | "missing";
  summary: string;
  captured_at: string;
}

export interface PolicyReferenceItem {
  code: string;
  platform: ReviewPlatform;
  title: string;
  excerpt: string;
}

export interface ReviewAiFindings {
  suspicion_score: number;
  confidence: number;
  severity: RiskSeverity;
  primary_category: PolicyViolationCategory;
  secondary_categories: PolicyViolationCategory[];
  summary: string;
  signals: string[];
  model_name: string;
  adapter_mode: "production" | "dev_adapter";
}

export interface ReviewRecord {
  id: string;
  reviewer_name: string;
  reviewer_profile_note: string;
  rating: number;
  content: string;
  platform: ReviewPlatform;
  location_id: string;
  location_name: string;
  published_at: string;
  sentiment: SentimentLabel;
  ai_classification: PolicyViolationCategory;
  evidence_status: EvidenceStatus;
  review_status: ReviewWorkflowStatus;
  ai_findings: ReviewAiFindings;
  evidence_items: ReviewEvidenceRecord[];
  policy_references: PolicyReferenceItem[];
  recommended_next_steps: string[];
  suggested_response: string;
}

export interface ReviewFilterParams {
  q?: string;
  rating?: number | "";
  sentiment?: SentimentLabel | "";
  classification?: PolicyViolationCategory | "";
  evidence_status?: EvidenceStatus | "";
  review_status?: ReviewWorkflowStatus | "";
  location_id?: string;
  page?: number;
  page_size?: number;
}

export interface PolicyCategoryStat {
  category: PolicyViolationCategory;
  label: string;
  count: number;
  avg_confidence: number;
  high_severity_count: number;
}

export interface IntelligenceCluster {
  id: string;
  title: string;
  pattern_type: string;
  affected_locations: number;
  review_count: number;
  severity: RiskSeverity;
  detected_at: string;
  summary: string;
}

export interface ReportQueueItem {
  id: string;
  review_id: string;
  location_name: string;
  platform: ReviewPlatform;
  policy_category: PolicyViolationCategory;
  status: ReviewReportStatus;
  evidence_count: number;
  confidence: number;
  assigned_to: string;
  updated_at: string;
  executive_summary: string;
}

export interface ResponseStudioItem {
  id: string;
  review_id: string;
  reviewer_name: string;
  location_name: string;
  rating: number;
  sentiment: SentimentLabel;
  original_excerpt: string;
  draft_reply: string;
  tone: "empathetic" | "professional" | "concise";
  status: "draft" | "approved" | "published_demo";
  updated_at: string;
}

export interface TeamDirectoryMember {
  id: string;
  full_name: string;
  email: string;
  role: TeamRole;
  scope_label: string;
  status: "active" | "invited" | "suspended";
  last_active_at: string;
}

export interface IntegrationConnectorItem {
  id: string;
  name: string;
  category: "review_source" | "ai_engine" | "notifications" | "crm";
  status: "connected_demo" | "available" | "requires_credentials";
  adapter_mode: "dev_adapter" | "production";
  synced_locations: number;
  last_sync_at: string | null;
  description: string;
}

export interface BillingInvoiceItem {
  id: string;
  invoice_number: string;
  period: string;
  amount_usd: number;
  status: "paid" | "upcoming";
  issued_at: string;
}

export interface BillingOverviewData {
  plan_name: string;
  billing_cycle: "monthly" | "annual";
  monthly_price_usd: number;
  renewal_date: string;
  usage: {
    locations_used: number;
    locations_limit: number;
    ai_analyses_used: number;
    ai_analyses_limit: number;
    seats_used: number;
    seats_limit: number;
  };
  invoices: BillingInvoiceItem[];
}

export interface BusinessWorkspaceSettings {
  organization_name: string;
  workspace_slug: string;
  primary_timezone: string;
  auto_triage_threshold: number;
  require_human_approval_for_reports: boolean;
  email_alerts_enabled: boolean;
  weekly_digest_enabled: boolean;
  evidence_retention_days: number;
}

export interface BusinessWorkspaceBundle {
  meta: DataSourceMeta;
  intelligence: {
    adapter_mode: "dev_adapter" | "production";
    model_name: string;
    total_analyzed_30d: number;
    precision_benchmark_pct: number;
    avg_triage_latency_ms: number;
    categories: PolicyCategoryStat[];
    clusters: IntelligenceCluster[];
  };
  reports: ReportQueueItem[];
  responses: ResponseStudioItem[];
  analytics: {
    platform_breakdown: Array<{
      platform: ReviewPlatform;
      label: string;
      review_count: number;
      average_rating: number;
      violation_rate_pct: number;
    }>;
    resolution_sla_hours: number;
    response_coverage_pct: number;
    evidence_completion_pct: number;
    rating_trends: RatingTrendPoint[];
    sentiment_distribution: SentimentSlice[];
  };
  locations: LocationPerformanceItem[];
  team: TeamDirectoryMember[];
  integrations: IntegrationConnectorItem[];
  billing: BillingOverviewData;
  settings: BusinessWorkspaceSettings;
}

// --- Agency Dashboard Contracts ---

export interface AgencyClientSummary {
  id: string;
  name: string;
  industry: string;
  locations_count: number;
  total_reviews: number;
  average_rating: number;
  flagged_reviews: number;
  reports_awaiting_approval: number;
  reports_under_review: number;
  account_manager: string;
  status: "active" | "onboarding" | "attention";
  last_report_at: string;
}

export interface AgencyLocationItem {
  id: string;
  client_id: string;
  client_name: string;
  location_name: string;
  city: string;
  average_rating: number;
  total_reviews: number;
  flagged_reviews: number;
  sync_status: "synced" | "dev_adapter" | "attention";
}

export interface ConsolidatedAgencyReport {
  id: string;
  title: string;
  period: string;
  clients_covered: number;
  locations_covered: number;
  violations_flagged: number;
  reports_approved: number;
  status: "ready" | "scheduled" | "draft";
  generated_at: string;
}

export interface AgencyTeamPermissionItem {
  id: string;
  member_name: string;
  email: string;
  role: TeamRole;
  assigned_clients: string[];
  can_approve_reports: boolean;
  can_manage_whitelabel: boolean;
  can_invite_members: boolean;
}

export interface WhiteLabelConfig {
  agency_brand_name: string;
  custom_domain: string;
  support_email: string;
  primary_accent_hex: string;
  hide_powered_by_badge: boolean;
  custom_report_footer: string;
}

export interface AgencyOverviewData {
  meta: DataSourceMeta;
  agency_name: string;
  summary: {
    active_clients: number;
    managed_locations: number;
    total_reviews: number;
    portfolio_average_rating: number;
    potential_policy_violations: number;
    reviews_requiring_investigation: number;
    reports_awaiting_approval: number;
    reports_under_review: number;
  };
  sentiment_distribution: SentimentSlice[];
  rating_trends: RatingTrendPoint[];
  clients: AgencyClientSummary[];
  locations: AgencyLocationItem[];
  consolidated_reports: ConsolidatedAgencyReport[];
  team_permissions: AgencyTeamPermissionItem[];
  white_label: WhiteLabelConfig;
  recent_activity: ActivityFeedItem[];
}

export interface AgencyClientDetailData {
  meta: DataSourceMeta;
  client: AgencyClientSummary;
  sentiment_distribution: SentimentSlice[];
  rating_trends: RatingTrendPoint[];
  locations: LocationPerformanceItem[];
  recent_flagged_reviews: ReviewRecord[];
  recent_activity: ActivityFeedItem[];
}

// --- Platform Admin Dashboard Contracts ---

export interface AdminTenantRecord {
  id: string;
  name: string;
  slug: string;
  tenant_type: TenantType;
  plan_tier: string;
  status: TenantStatus;
  users_count: number;
  locations_count: number;
  monthly_mrr_usd: number;
  ai_tokens_30d: number;
  rls_verified: boolean;
  created_at: string;
}

export interface AdminUserRecord {
  id: string;
  full_name: string;
  email: string;
  tenant_name: string;
  role: TeamRole;
  status: "active" | "invited" | "suspended";
  last_login_at: string;
}

export interface AdminAuditLogRecord {
  id: string;
  timestamp: string;
  tenant_name: string;
  actor_email: string;
  action: string;
  resource_type: string;
  resource_id: string;
  ip_address: string;
  request_id: string;
  outcome: "success" | "denied";
}

export interface PlatformAdminOverviewData {
  meta: DataSourceMeta;
  kpis: {
    total_users: number;
    total_users_delta: string;
    total_tenants: number;
    total_tenants_delta: string;
    connected_integrations: number;
    monthly_recurring_revenue_usd: number;
    mrr_delta: string;
    api_requests_24h: number;
    ai_analyses_24h: number;
    ai_tokens_30d: number;
    avg_api_latency_ms: number;
  };
  subscription_analytics: {
    tiers: Array<{
      tier: string;
      tenants: number;
      mrr_usd: number;
      share_pct: number;
    }>;
    monthly_mrr_trend: Array<{
      month: string;
      mrr_usd: number;
      net_new_tenants: number;
    }>;
    trial_conversion_pct: number;
    monthly_churn_pct: number;
  };
  api_consumption: Array<{
    endpoint_group: string;
    requests_24h: number;
    p95_latency_ms: number;
    error_rate_pct: number;
  }>;
  ai_consumption: Array<{
    tenant_name: string;
    model_name: string;
    analyses_30d: number;
    tokens_30d: number;
    estimated_cost_usd: number;
  }>;
  connected_integrations_breakdown: Array<{
    provider: string;
    connected_tenants: number;
    healthy_pct: number;
    adapter_mode: "dev_adapter" | "production";
  }>;
  system_monitoring: {
    api_uptime_30d_pct: number;
    worker_queue_depth: number;
    rls_policy_coverage_pct: number;
    services: Array<{
      name: string;
      status: "operational" | "degraded" | "dev_adapter";
      latency_ms: number;
      detail: string;
    }>;
  };
  tenants: AdminTenantRecord[];
  users: AdminUserRecord[];
  audit_logs: AdminAuditLogRecord[];
}

export interface ContactInquiryRequest {
  full_name: string;
  work_email: string;
  company_name: string;
  account_type: "business" | "agency" | "enterprise";
  locations_band: string;
  message: string;
}

export interface ContactInquiryReceipt {
  inquiry_id: string;
  received_at: string;
  adapter_mode: "dev_adapter" | "production";
  message: string;
}
