import type { DataSourceMeta } from "./dashboard";

export type Phase9PlanCode =
  | "starter"
  | "growth"
  | "professional"
  | "agency"
  | "enterprise";

export interface Phase9PlanLimits {
  business_limit: number;
  location_limit: number;
  client_limit: number;
  seat_limit: number;
  review_sync_limit: number;
  ai_analysis_limit: number;
  monthly_ai_token_limit: number;
  monthly_ai_cost_limit_usd: number;
  evidence_storage_limit_mb: number;
  report_generation_limit: number;
}

export interface Phase9BillingPlan {
  code: Phase9PlanCode;
  display_name: string;
  description: string;
  sort_order: number;
  monthly_price_cents: number;
  monthly_price_usd: number;
  annual_price_cents: number;
  annual_price_usd: number;
  currency: string;
  is_custom_pricing: boolean;
  trial_days: number;
  white_label_enabled: boolean;
  limits: Phase9PlanLimits;
}

export interface Phase9UsageMeter {
  metric:
    | "reviews_synchronized"
    | "ai_analyses"
    | "ai_tokens"
    | "evidence_storage_mb"
    | "connected_locations"
    | "active_clients"
    | "report_generations";
  label: string;
  used: number;
  limit: number;
  unit: string;
  utilization_pct: number;
  over_limit: boolean;
}

export interface Phase9InvoiceRecord {
  id: string;
  invoice_number: string;
  provider_name: string;
  external_invoice_id: string | null;
  status: "draft" | "open" | "paid" | "payment_failed" | "void" | "refunded";
  billing_reason: string;
  currency: string;
  amount_due_usd: number;
  amount_paid_usd: number;
  issued_at: string;
  paid_at: string | null;
  failure_reason: string | null;
}

export interface Phase9ProviderInfo {
  provider_name: "test_gateway" | "stripe" | "regional_gateway";
  display_name: string;
  adapter_mode: "test_mode" | "live";
  supports_country: boolean;
  notes: string;
}

export interface Phase9ProviderRouting {
  country_code: string;
  active_runtime_provider: string;
  recommended_production_provider: string;
  recommended_provider: string;
  stripe_merchant_onboarding_supported: boolean;
  providers: Phase9ProviderInfo[];
}

export interface Phase9WebhookAuditEntry {
  id: string;
  provider_name: string;
  external_event_id: string;
  event_type: string;
  signature_verified: boolean;
  processing_status: string;
  created_at: string;
}

export interface Phase9BillingPreviewState {
  meta: DataSourceMeta;
  subscription: {
    id: string;
    plan_tier: Phase9PlanCode;
    billing_cycle: "monthly" | "annual";
    status: "trialing" | "active" | "past_due" | "canceled" | "incomplete";
    payment_status:
      | "trialing"
      | "paid"
      | "pending"
      | "past_due"
      | "failed"
      | "canceled"
      | "refunded";
    provider_name: string;
    country_code: string;
    currency: string;
    monthly_price_cents: number;
    monthly_price_usd: number;
    annual_price_cents: number;
    annual_price_usd: number;
    trial_ends_at: string | null;
    trial_days_remaining: number;
    current_period_start: string;
    current_period_end: string;
    cancel_at_period_end: boolean;
    canceled_at: string | null;
    grace_period_ends_at: string | null;
    failed_payment_count: number;
    last_payment_error: string | null;
    white_label_enabled: boolean;
    limits: Phase9PlanLimits;
  };
  plans: Phase9BillingPlan[];
  usage_meters: Phase9UsageMeter[];
  invoices: Phase9InvoiceRecord[];
  provider_routing: Phase9ProviderRouting;
  webhook_audit: Phase9WebhookAuditEntry[];
}
