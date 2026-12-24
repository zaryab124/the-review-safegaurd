import type { DataSourceMeta } from "./dashboard";

export interface Phase8AgencyLocation {
  id: string;
  name: string;
  city?: string | null;
  region?: string | null;
  country_code?: string | null;
  google_location_id?: string | null;
  is_verified: boolean;
}

export interface Phase8ClientAccessGrant {
  id: string;
  client_tenant_id: string;
  granted_by_email?: string | null;
  allow_read_reviews: boolean;
  allow_ai_analysis: boolean;
  allow_draft_responses: boolean;
  allow_publish_google_replies: boolean;
  allow_manage_google_integrations: boolean;
  allow_export_reports: boolean;
  is_revoked: boolean;
  updated_at: string;
}

export interface Phase8ClientInvitation {
  id: string;
  invited_email: string;
  invited_role: "BUSINESS_OWNER" | "BUSINESS_MANAGER" | "ANALYST";
  requested_google_scopes: string[];
  status: "pending" | "accepted" | "expired" | "revoked";
  created_at: string;
}

export interface Phase8AgencyClient {
  id: string;
  name: string;
  slug: string;
  industry: string;
  website_url?: string | null;
  contact_email?: string | null;
  status: "active" | "onboarding" | "inactive" | "archived";
  account_manager: string;
  reviews_count: number;
  average_rating: number;
  reports_prepared: number;
  locations: Phase8AgencyLocation[];
  access_grant: Phase8ClientAccessGrant | null;
  invitations: Phase8ClientInvitation[];
  created_at: string;
}

export interface Phase8AgencyTeamMember {
  id: string;
  full_name: string;
  email: string;
  role: "AGENCY_OWNER" | "AGENCY_MANAGER" | "ANALYST" | "SUPPORT_AGENT";
  status: "active" | "invited" | "suspended";
  all_clients_access: boolean;
  client_scope_ids: string[];
  can_approve_reports: boolean;
  can_manage_whitelabel: boolean;
  can_invite_members: boolean;
}

export interface Phase8WhiteLabelLoginBranding {
  headline: string;
  subheadline: string;
  background_accent_hex: string;
  hide_powered_by: boolean;
}

export interface Phase8WhiteLabelReportBranding {
  header_title: string;
  footer_text: string;
  show_agency_logo: boolean;
  hide_reviewguard_attribution: boolean;
}

export interface Phase8WhiteLabelEmailBranding {
  sender_name: string;
  reply_to_email: string;
  header_bg_hex: string;
  footer_signature: string;
}

export interface Phase8WhiteLabelCustomDomain {
  hostname: string | null;
  verification_status: "unconfigured" | "pending_dns" | "verified";
  dns_txt_record: string | null;
  ssl_status: "unconfigured" | "pending_tls" | "active";
  deployment_note: string;
}

export interface Phase8WhiteLabelSettingsPayload {
  brand_name: string;
  logo_url: string | null;
  primary_color_hex: string;
  secondary_color_hex: string;
  login_branding: Phase8WhiteLabelLoginBranding;
  report_branding: Phase8WhiteLabelReportBranding;
  email_branding: Phase8WhiteLabelEmailBranding;
  custom_domain: Phase8WhiteLabelCustomDomain;
}

export interface Phase8WhiteLabelEnvelope {
  agency_slug: string;
  plan_tier: string;
  white_label_eligible: boolean;
  settings: Phase8WhiteLabelSettingsPayload;
}

export interface Phase8PerClientUsage {
  client_id: string;
  client_name: string;
  locations_used: number;
  reviews_stored: number;
  reports_prepared: number;
  google_access_status: "client_consented" | "awaiting_client_invite" | "revoked";
}

export interface Phase8AgencyUsageMonitoring {
  plan_tier: string;
  white_label_enabled: boolean;
  clients_used: number;
  client_limit: number;
  locations_used: number;
  location_limit: number;
  seats_used: number;
  seat_limit: number;
  connected_integrations: number;
  ai_cost_used_usd: number;
  ai_cost_limit_usd: number;
  ai_tokens_used: number;
  ai_token_limit: number;
  per_client_usage: Phase8PerClientUsage[];
}

export interface Phase8AgencyWorkspacePreview {
  meta: DataSourceMeta;
  agency: {
    id: string;
    name: string;
    slug: string;
    tenant_type: string;
    plan_tier: string;
    white_label_enabled: boolean;
  };
  usage: Phase8AgencyUsageMonitoring;
  clients: Phase8AgencyClient[];
  team: Phase8AgencyTeamMember[];
  white_label: Phase8WhiteLabelEnvelope;
}

export interface Phase8PublicBrandingResponse {
  white_labeled: boolean;
  agency_slug: string | null;
  brand_name: string;
  logo_url: string | null;
  primary_color_hex: string;
  secondary_color_hex: string;
  login_branding: Phase8WhiteLabelLoginBranding;
}
