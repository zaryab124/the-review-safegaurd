import type { DataSourceMeta } from "./dashboard";

export interface Phase10AdminOverviewMetrics {
  total_registered_users: number;
  active_users: number;
  total_tenants: number;
  active_tenants: number;
  suspended_tenants: number;
  agency_tenants: number;
  active_subscriptions: number;
  trialing_subscriptions: number;
  past_due_subscriptions: number;
  connected_google_accounts: number;
  total_connected_locations: number;
  reviews_processed: number;
  ai_analyses_completed: number;
  reporting_cases: number;
  platform_revenue_mrr_usd: number;
  platform_revenue_collected_usd: number;
  api_consumption_24h: number;
  ai_tokens_30d: number;
  ai_costs_30d_usd: number;
  open_operational_alerts: number;
  open_support_tickets: number;
}

export interface Phase10AdminTenant {
  id: string;
  name: string;
  slug: string;
  tenant_type: string;
  status: "active" | "suspended" | "trial";
  plan_tier: string;
  white_label_enabled: boolean;
  users_count: number;
  locations_count: number;
  clients_count: number;
  monthly_mrr_usd: number;
  ai_tokens_30d: number;
  rls_verified: boolean;
  location_limit_override: number | null;
}

export interface Phase10AdminUser {
  id: string;
  full_name: string;
  email: string;
  tenant_name: string;
  role: string;
  is_active: boolean;
  email_verified: boolean;
  last_login_at: string;
}

export interface Phase10AdminIntegration {
  id: string;
  tenant_id: string;
  tenant_name: string;
  provider: string;
  oauth_purpose: string;
  status: "connected" | "reauth_required" | "error" | "revoked";
  external_account_id: string;
  last_synced_at: string | null;
  last_error: string | null;
  failed_sync_count: number;
  credentials_redacted: true;
}

export interface Phase10AiPromptVersion {
  id: string;
  prompt_key: "review_intelligence" | "response_studio" | "analytics_insights";
  version: string;
  model_name: string;
  system_prompt: string;
  change_notes: string;
  status: "draft" | "active" | "archived";
  is_default: boolean;
  activated_at: string | null;
}

export interface Phase10PolicyRuleVersion {
  id: string;
  catalog_version: string;
  platform: string;
  rule_code: string;
  category: string;
  title: string;
  description: string;
  policy_excerpt: string;
  official_url: string | null;
  status: "draft" | "published" | "deprecated";
  published_at: string | null;
}

export interface Phase10SupportTicket {
  id: string;
  ticket_number: string;
  tenant_id: string;
  tenant_name: string;
  subject: string;
  category: "billing" | "integration" | "ai_quality" | "security" | "agency" | "general";
  priority: "low" | "medium" | "high" | "critical";
  status: "open" | "in_progress" | "waiting_customer" | "resolved" | "closed";
  summary: string;
  internal_notes: string | null;
  resolution_summary: string | null;
  created_at: string;
}

export interface Phase10OperationalAlert {
  id: string;
  alert_code: string;
  category: string;
  severity: "info" | "warning" | "critical";
  status: "open" | "acknowledged" | "resolved";
  title: string;
  message: string;
  metric_value: number | null;
  threshold_value: number | null;
  created_at: string;
  acknowledged_at: string | null;
  resolved_at: string | null;
}

export interface Phase10AdminAuditEntry {
  id: string;
  timestamp: string;
  tenant_name: string;
  actor_email: string;
  action: string;
  resource_type: string;
  resource_id: string;
  request_id: string;
  ip_address: string;
  outcome: "success" | "denied" | "failure";
  details: Record<string, unknown>;
}

export interface Phase10AdminPreviewState {
  meta: DataSourceMeta;
  security_posture: {
    separate_admin_jwt_audience: string;
    oauth_tokens_exposed: boolean;
    customer_review_content_redacted: boolean;
    least_privilege_scopes_enforced: boolean;
  };
  overview: Phase10AdminOverviewMetrics;
  tenants: Phase10AdminTenant[];
  agencies: Phase10AdminTenant[];
  users: Phase10AdminUser[];
  integrations: Phase10AdminIntegration[];
  prompts: Phase10AiPromptVersion[];
  policy_versions: Phase10PolicyRuleVersion[];
  support_tickets: Phase10SupportTicket[];
  monitoring: {
    background_job_status: {
      status: string;
      running_jobs: number;
      succeeded_24h: number;
      failed_24h: number;
    };
    google_api_errors: {
      errors_24h: number;
      errored_integrations: number;
      rate_limit_429_24h: number;
    };
    gemini_api_errors: {
      errors_24h: number;
      model: string;
      fallback_rate_pct: number;
    };
    failed_synchronizations: {
      count_24h: number;
      recent: {
        sync_run_id: string;
        tenant_name: string;
        status: string;
        error_message: string;
        started_at: string;
      }[];
    };
    ai_processing_latency: {
      avg_ms: number;
      p95_ms: number;
      threshold_ms: number;
      breached: boolean;
    };
    queue_backlog: {
      pending_items: number;
      queued_notifications: number;
      running_syncs: number;
      threshold: number;
      breached: boolean;
    };
    cost_monitoring: {
      ai_cost_24h_usd: number;
      ai_cost_30d_usd: number;
      threshold_30d_usd: number;
      breached: boolean;
    };
  };
  alerts: Phase10OperationalAlert[];
  audit_logs: Phase10AdminAuditEntry[];
}
