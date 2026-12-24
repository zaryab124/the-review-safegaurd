export type TenantType =
  | "individual_business"
  | "multi_location_business"
  | "marketing_agency"
  | "agency_client"
  | "platform_admin"
  | "business"
  | "agency"
  | "enterprise";

export type TenantStatus = "active" | "trial" | "suspended" | "archived";

export type Phase2Role =
  | "SUPER_ADMIN"
  | "AGENCY_OWNER"
  | "AGENCY_MANAGER"
  | "BUSINESS_OWNER"
  | "BUSINESS_MANAGER"
  | "ANALYST"
  | "SUPPORT_AGENT";

export type TeamRole =
  | Phase2Role
  | "owner"
  | "admin"
  | "agency_manager"
  | "analyst"
  | "reviewer"
  | "viewer";

export type MembershipStatus = "invited" | "active" | "suspended";

export interface TenantSummary {
  id: string;
  slug: string;
  name: string;
  tenant_type: TenantType;
  status: TenantStatus;
  plan_tier: string;
  created_at: string;
  updated_at: string;
}

export interface AgencySummary {
  id: string;
  tenant_id: string;
  name: string;
  slug: string;
  contact_email: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface BusinessSummary {
  id: string;
  tenant_id: string;
  agency_id: string | null;
  name: string;
  slug: string;
  industry: string | null;
  website_url: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface LocationSummary {
  id: string;
  tenant_id: string;
  business_id: string;
  name: string;
  external_place_id: string | null;
  city: string | null;
  region: string | null;
  country_code: string | null;
  timezone: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TeamMemberSummary {
  id: string;
  tenant_id: string;
  user_id: string;
  agency_id: string | null;
  business_id: string | null;
  role: TeamRole;
  status: MembershipStatus;
  joined_at: string | null;
  created_at: string;
}

export interface TenantContextInfo {
  tenant_id: string;
  actor_user_id: string | null;
  actor_email: string | null;
  role: TeamRole;
  auth_mode: "jwt" | "dev_adapter";
  rls_enforced: boolean;
}
