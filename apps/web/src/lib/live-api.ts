"use client";

/**
 * Authenticated live API client for AI ReviewGuard (/api/v1/*).
 * Zero mock data, zero dev-bypass headers — every protected call sends a real
 * Bearer JWT (and X-Admin-Authorization for privileged /admin/* operations).
 */

const TOKEN_STORAGE_KEY = "rg_auth_tokens_v1";
const ADMIN_TOKEN_STORAGE_KEY = "rg_admin_token_v1";

export interface StoredTokens {
  accessToken: string;
  refreshToken: string;
}

export interface StoredAdminToken {
  adminAccessToken: string;
  expiresAt: string;
  scopes: string[];
}

export function getStoredTokens(): StoredTokens | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(TOKEN_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredTokens>;
    if (!parsed.accessToken || !parsed.refreshToken) return null;
    return {
      accessToken: parsed.accessToken,
      refreshToken: parsed.refreshToken
    };
  } catch {
    return null;
  }
}

export function setStoredTokens(tokens: StoredTokens | null): void {
  if (typeof window === "undefined") return;
  if (!tokens) {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
    return;
  }
  window.localStorage.setItem(TOKEN_STORAGE_KEY, JSON.stringify(tokens));
}

export function getStoredAdminToken(): StoredAdminToken | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(ADMIN_TOKEN_STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredAdminToken>;
    if (!parsed.adminAccessToken || !parsed.expiresAt) return null;
    if (new Date(parsed.expiresAt).getTime() <= Date.now()) {
      window.sessionStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY);
      return null;
    }
    return {
      adminAccessToken: parsed.adminAccessToken,
      expiresAt: parsed.expiresAt,
      scopes: Array.isArray(parsed.scopes) ? parsed.scopes : []
    };
  } catch {
    return null;
  }
}

export function setStoredAdminToken(token: StoredAdminToken | null): void {
  if (typeof window === "undefined") return;
  if (!token) {
    window.sessionStorage.removeItem(ADMIN_TOKEN_STORAGE_KEY);
    return;
  }
  window.sessionStorage.setItem(ADMIN_TOKEN_STORAGE_KEY, JSON.stringify(token));
}

export class ApiClientError extends Error {
  status: number;
  code: string;
  details: unknown;

  constructor(status: number, code: string, message: string, details?: unknown) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

async function parseError(response: Response): Promise<ApiClientError> {
  try {
    const payload = (await response.json()) as {
      error?: { code?: string; message?: string; details?: unknown };
      detail?: string;
    };
    if (payload?.error?.message) {
      let msg = payload.error.message;
      if (Array.isArray(payload.error.details) && payload.error.details.length > 0) {
        const first = payload.error.details[0] as { field?: string; message?: string };
        if (first?.message) {
          msg = first.field ? `${first.field}: ${first.message}` : first.message;
        }
      }
      return new ApiClientError(
        response.status,
        payload.error.code || "API_ERROR",
        msg,
        payload.error.details
      );
    }
    if (typeof payload?.detail === "string") {
      return new ApiClientError(response.status, "API_ERROR", payload.detail);
    }
  } catch {
    // Non-JSON error body
  }
  return new ApiClientError(
    response.status,
    "HTTP_ERROR",
    `Request failed with status ${response.status}`
  );
}

let refreshInFlight: Promise<StoredTokens | null> | null = null;

async function attemptTokenRefresh(): Promise<StoredTokens | null> {
  const current = getStoredTokens();
  if (!current?.refreshToken) return null;
  if (refreshInFlight) return refreshInFlight;

  refreshInFlight = (async () => {
    try {
      const res = await fetch("/api/v1/auth/refresh", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ refresh_token: current.refreshToken }),
        cache: "no-store"
      });
      if (!res.ok) {
        setStoredTokens(null);
        return null;
      }
      const body = (await res.json()) as {
        access_token?: string;
        refresh_token?: string;
        session?: { access_token?: string; refresh_token?: string };
      };
      const accessToken = body.access_token || body.session?.access_token;
      const refreshToken = body.refresh_token || body.session?.refresh_token;
      if (!accessToken || !refreshToken) {
        setStoredTokens(null);
        return null;
      }
      const updated = { accessToken, refreshToken };
      setStoredTokens(updated);
      return updated;
    } catch {
      return null;
    } finally {
      refreshInFlight = null;
    }
  })();

  return refreshInFlight;
}

export interface LiveFetchOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  formData?: FormData;
  auth?: boolean;
  adminAuth?: boolean;
  idempotencyKey?: string;
  retryOn401?: boolean;
}

export async function liveRequest<T>(
  path: string,
  options: LiveFetchOptions = {}
): Promise<T> {
  const {
    method = "GET",
    body,
    formData,
    auth = true,
    adminAuth = false,
    idempotencyKey,
    retryOn401 = true
  } = options;

  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined && !formData) {
    headers["Content-Type"] = "application/json";
  }
  if (idempotencyKey) {
    headers["Idempotency-Key"] = idempotencyKey;
  }
  if (auth) {
    const tokens = getStoredTokens();
    if (tokens?.accessToken) {
      headers["Authorization"] = `Bearer ${tokens.accessToken}`;
    }
  }
  if (adminAuth) {
    const adminTok = getStoredAdminToken();
    if (adminTok?.adminAccessToken) {
      headers["X-Admin-Authorization"] = `Bearer ${adminTok.adminAccessToken}`;
    }
  }

  const normalized = path.startsWith("/") ? path : `/${path}`;
  const response = await fetch(`/api/v1${normalized}`, {
    method,
    headers,
    body: formData ? formData : body !== undefined ? JSON.stringify(body) : undefined,
    cache: "no-store"
  });

  if (response.status === 401 && auth && retryOn401 && !adminAuth) {
    const refreshed = await attemptTokenRefresh();
    if (refreshed) {
      return liveRequest<T>(path, { ...options, retryOn401: false });
    }
  }

  if (!response.ok) {
    throw await parseError(response);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function liveDownloadBlob(
  path: string,
  filenameFallback: string
): Promise<void> {
  const tokens = getStoredTokens();
  const headers: Record<string, string> = {};
  if (tokens?.accessToken) {
    headers["Authorization"] = `Bearer ${tokens.accessToken}`;
  }
  const normalized = path.startsWith("/") ? path : `/${path}`;
  const response = await fetch(`/api/v1${normalized}`, {
    method: "GET",
    headers,
    cache: "no-store"
  });
  if (!response.ok) {
    throw await parseError(response);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || filenameFallback;
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

export async function liveDownloadPostBlob(
  path: string,
  body: unknown,
  filenameFallback: string
): Promise<void> {
  const tokens = getStoredTokens();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (tokens?.accessToken) {
    headers["Authorization"] = `Bearer ${tokens.accessToken}`;
  }
  const normalized = path.startsWith("/") ? path : `/${path}`;
  const response = await fetch(`/api/v1${normalized}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
    cache: "no-store"
  });
  if (!response.ok) {
    throw await parseError(response);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  const match = disposition.match(/filename="?([^"]+)"?/i);
  const filename = match?.[1] || filenameFallback;
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.URL.revokeObjectURL(url);
}

export function buildIdempotencyKey(prefix: string): string {
  const rand =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
  return `${prefix}-${rand}`;
}

// ---------------------------------------------------------------------------
// High-Level Domain Helpers (All 100% Real Authenticated Endpoints)
// ---------------------------------------------------------------------------

export interface AccountMembership {
  tenant_id: string;
  tenant_name: string;
  tenant_type: string;
  role: string;
  status: string;
}

export interface AccountProfile {
  id: string;
  email: string;
  full_name: string;
  email_verified: boolean;
  is_super_admin: boolean;
  auth_provider: string;
  google_signin_linked: boolean;
  timezone: string;
  avatar_url: string | null;
  active_tenant_id: string | null;
  active_role: string;
  effective_permissions: string[];
  memberships: AccountMembership[];
}

export interface AuthSessionResponse {
  user: { id: string; email: string; full_name: string; is_super_admin?: boolean };
  tenant: { id: string; name: string; slug: string; tenant_type: string; plan_tier?: string };
  session: {
    access_token: string;
    refresh_token: string;
    token_type: string;
    expires_in: number;
  };
}

export const liveApi = {
  // Auth & Account
  register: (payload: {
    email: string;
    password: string;
    full_name: string;
    organization_name: string;
    tenant_type?: "individual_business" | "multi_location_business";
  }) =>
    liveRequest<AuthSessionResponse>("/auth/register", {
      method: "POST",
      body: payload,
      auth: false
    }),

  registerAgency: (payload: {
    email: string;
    password: string;
    full_name: string;
    agency_name: string;
    plan_tier?: "starter" | "agency" | "agency_pro" | "enterprise";
  }) =>
    liveRequest<AuthSessionResponse>("/agency/register", {
      method: "POST",
      body: payload,
      auth: false
    }),

  login: (payload: { email: string; password: string }) =>
    liveRequest<AuthSessionResponse>("/auth/login", {
      method: "POST",
      body: payload,
      auth: false
    }),

  logout: () => liveRequest<{ status: string }>("/auth/logout", { method: "POST" }),

  requestPasswordReset: (email: string) =>
    liveRequest<Record<string, unknown>>("/auth/password-reset/request", {
      method: "POST",
      body: { email },
      auth: false
    }),

  confirmPasswordReset: (token: string, new_password: string) =>
    liveRequest<Record<string, unknown>>("/auth/password-reset/confirm", {
      method: "POST",
      body: { token, new_password },
      auth: false
    }),

  switchTenant: (tenant_id: string) =>
    liveRequest<{
      access_token?: string;
      refresh_token?: string;
      session?: { access_token: string; refresh_token: string };
    }>("/auth/switch-tenant", {
      method: "POST",
      body: { tenant_id }
    }),

  getAccount: () => liveRequest<AccountProfile>("/account"),

  updateAccount: (payload: { full_name?: string; timezone?: string }) =>
    liveRequest<AccountProfile>("/account", { method: "PATCH", body: payload }),

  changePassword: (current_password: string, new_password: string) =>
    liveRequest<{ status: string }>("/account/change-password", {
      method: "POST",
      body: { current_password, new_password }
    }),

  deleteAccount: (confirm_phrase: string) =>
    liveRequest<{ status: string }>("/account", {
      method: "DELETE",
      body: { confirm_phrase }
    }),

  // Tenants
  getCurrentTenant: () => liveRequest<Record<string, unknown>>("/tenants/current"),
  updateCurrentTenant: (payload: { name?: string }) =>
    liveRequest<Record<string, unknown>>("/tenants/current", {
      method: "PATCH",
      body: payload
    }),

  // Simple 1-Click Review Checker & Appeal Builder
  runQuickCheck: (payload: {
    google_review_url?: string;
    business_name?: string;
    reviewer_name?: string;
    rating: number;
    review_text: string;
    was_real_customer?: "unknown" | "yes" | "no";
  }) =>
    liveRequest<{
      review_id: string;
      report_id: string;
      response_id: string;
      business_name: string;
      google_review_url: string | null;
      official_google_appeal_url: string;
      rating: number;
      reviewer_name: string;
      review_text: string;
      verdict_level:
        | "strong_removal_case"
        | "needs_proof"
        | "reply_recommended"
        | "positive_review";
      verdict_headline: string;
      verdict_subtext: string;
      plain_category: string;
      plain_explanation: string;
      detailed_ai_explanation: string;
      policy_name: string;
      violation_likelihood: number;
      missing_proof_tips: string[];
      appeal_letter: string;
      customer_reply: string;
      report_status: string;
      created_at: string;
    }>("/quick-check", { method: "POST", body: payload }),

  listQuickCases: () =>
    liveRequest<{
      items: Array<{
        review_id: string;
        report_id: string | null;
        response_id: string | null;
        business_name: string;
        reviewer_name: string;
        rating: number;
        review_text: string;
        google_review_url: string | null;
        official_google_appeal_url: string;
        plain_category: string;
        violation_likelihood: number;
        report_status: string;
        appeal_letter: string;
        customer_reply: string | null;
        created_at: string;
      }>;
    }>("/quick-check/cases"),

  updateQuickCaseStatus: (
    reportId: string,
    simple_status: "submitted" | "removed" | "not_removed" | "appealed",
    note?: string
  ) =>
    liveRequest<Record<string, any>>(`/quick-check/cases/${reportId}/status`, {
      method: "POST",
      body: { simple_status, note }
    }),

  // Locations
  listLocations: () => liveRequest<{ items: Array<Record<string, any>> }>("/locations"),
  createLocation: (payload: {
    name: string;
    address_line1?: string;
    city?: string;
    region?: string;
    postal_code?: string;
    country_code?: string;
    timezone?: string;
    client_id?: string;
  }) => liveRequest<Record<string, any>>("/locations", { method: "POST", body: payload }),
  deleteLocation: (locationId: string) =>
    liveRequest<void>(`/locations/${locationId}`, { method: "DELETE" }),
  reverseGeocodeLocation: (lat: number, lon: number) =>
    liveRequest<{
      display_name: string;
      name_suggestion: string;
      address_line1: string;
      city: string;
      region: string;
      postal_code: string;
      country_code: string;
      country_name: string;
      lat: number | null;
      lon: number | null;
    }>(`/locations/lookup/reverse?lat=${encodeURIComponent(lat)}&lon=${encodeURIComponent(lon)}`),
  searchGlobalPlaces: (query: string) =>
    liveRequest<{
      items: Array<{
        display_name: string;
        name_suggestion: string;
        address_line1: string;
        city: string;
        region: string;
        postal_code: string;
        country_code: string;
        country_name: string;
        lat: number | null;
        lon: number | null;
      }>;
    }>(`/locations/lookup/search?q=${encodeURIComponent(query)}`),

  // Reviews & Google Business Profile
  listReviews: (params?: {
    location_id?: string;
    data_origin?: string;
    rating?: number;
    page?: number;
    page_size?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.location_id) qs.set("location_id", params.location_id);
    if (params?.data_origin) qs.set("data_origin", params.data_origin);
    if (params?.rating) qs.set("rating", String(params.rating));
    if (params?.page) qs.set("page", String(params.page));
    if (params?.page_size) qs.set("page_size", String(params.page_size));
    const q = qs.toString();
    return liveRequest<{
      items: Array<Record<string, any>>;
      total: number;
      page: number;
      page_size: number;
      total_pages: number;
    }>(`/gbp/reviews${q ? `?${q}` : ""}`);
  },

  addManualReview: (
    locationId: string,
    payload: {
      reviewer_display_name: string;
      rating: number;
      body: string;
      platform?: string;
    }
  ) =>
    liveRequest<Record<string, any>>(`/gbp/locations/${locationId}/reviews`, {
      method: "POST",
      body: payload
    }),

  importCsvReviews: (locationId: string, csv_content: string) =>
    liveRequest<Record<string, any>>(`/gbp/locations/${locationId}/import-csv`, {
      method: "POST",
      body: { csv_content }
    }),

  listGbpIntegrations: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/gbp/integrations"),
  startGbpOAuth: () => liveRequest<Record<string, any>>("/gbp/oauth/start"),
  completeGbpOAuth: (payload: { state: string; code?: string }) =>
    liveRequest<Record<string, any>>("/gbp/oauth/callback", {
      method: "POST",
      body: payload
    }),
  disconnectGbpIntegration: (id: string) =>
    liveRequest<Record<string, any>>(`/gbp/integrations/${id}/disconnect`, {
      method: "POST"
    }),
  listGbpAccounts: (id: string) =>
    liveRequest<{ items: Array<Record<string, any>> }>(`/gbp/integrations/${id}/accounts`),
  listGbpRemoteLocations: (id: string, accountName: string) =>
    liveRequest<{ items: Array<Record<string, any>> }>(
      `/gbp/integrations/${id}/locations?account_name=${encodeURIComponent(accountName)}`
    ),
  connectGbpLocations: (id: string, locations: Array<Record<string, any>>) =>
    liveRequest<{ items: Array<Record<string, any>> }>(
      `/gbp/integrations/${id}/locations/connect`,
      { method: "POST", body: { locations } }
    ),
  syncGbpLocation: (locationId: string, sync_mode: "initial" | "incremental" | "manual" = "manual") =>
    liveRequest<Record<string, any>>(`/gbp/locations/${locationId}/sync`, {
      method: "POST",
      body: { sync_mode }
    }),
  listSyncRuns: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/gbp/sync-runs"),

  // AI Intelligence
  analyzeAdHocReview: (payload: {
    review_text: string;
    rating: number;
    business_industry: string;
    reviewer_display_name?: string;
  }) =>
    liveRequest<Record<string, any>>("/intelligence/analyze", {
      method: "POST",
      body: payload
    }),
  analyzeStoredReview: (
    reviewId: string,
    payload: { business_industry?: string; force_reanalysis?: boolean } = {}
  ) =>
    liveRequest<Record<string, any>>(`/intelligence/reviews/${reviewId}/analyze`, {
      method: "POST",
      body: payload
    }),
  getReviewAnalysisHistory: (reviewId: string) =>
    liveRequest<{ items: Array<Record<string, any>> }>(
      `/intelligence/reviews/${reviewId}/history`
    ),
  getAiBudget: () => liveRequest<Record<string, any>>("/intelligence/budget"),

  // Evidence & Reports
  listReports: (statusFilter?: string) =>
    liveRequest<{ items: Array<Record<string, any>> }>(
      `/reports${statusFilter ? `?status=${encodeURIComponent(statusFilter)}` : ""}`
    ),
  getReportsAnalytics: () => liveRequest<Record<string, any>>("/reports/analytics"),
  prepareReport: (payload: { review_id: string; initial_status?: string }) =>
    liveRequest<Record<string, any>>("/reports/prepare", {
      method: "POST",
      body: payload
    }),
  approveReport: (reportId: string, approval_note?: string) =>
    liveRequest<Record<string, any>>(`/reports/${reportId}/approve`, {
      method: "POST",
      body: { approval_note }
    }),
  rejectReport: (reportId: string, rejection_reason: string, target_status = "NEEDS_EVIDENCE") =>
    liveRequest<Record<string, any>>(`/reports/${reportId}/reject`, {
      method: "POST",
      body: { rejection_reason, target_status }
    }),
  recordReportSubmission: (
    reportId: string,
    payload: {
      human_submission_confirmed: boolean;
      submitted_externally_at: string;
      platform_case_id?: string;
      submission_note?: string;
    }
  ) =>
    liveRequest<Record<string, any>>(`/reports/${reportId}/record-submission`, {
      method: "POST",
      body: payload
    }),
  recordReportOutcome: (
    reportId: string,
    payload: { outcome_status: string; google_response_summary: string }
  ) =>
    liveRequest<Record<string, any>>(`/reports/${reportId}/record-outcome`, {
      method: "POST",
      body: payload
    }),
  listReviewEvidence: (reviewId: string) =>
    liveRequest<{ items: Array<Record<string, any>> }>(`/evidence/reviews/${reviewId}`),
  uploadEvidenceFile: (formData: FormData) =>
    liveRequest<Record<string, any>>("/evidence/upload", {
      method: "POST",
      formData
    }),
  createEvidenceRecord: (payload: {
    review_id: string;
    report_id?: string;
    evidence_type: string;
    title: string;
    summary: string;
    source_label?: string;
    reference_code?: string;
  }) =>
    liveRequest<Record<string, any>>("/evidence/records", {
      method: "POST",
      body: payload
    }),
  downloadEvidence: (evidenceId: string, filename: string) =>
    liveDownloadBlob(`/evidence/${evidenceId}/download`, filename),

  // AI Response Studio
  getBrandVoice: () => liveRequest<Record<string, any>>("/responses/brand-voice"),
  updateBrandVoice: (payload: Record<string, any>) =>
    liveRequest<Record<string, any>>("/responses/brand-voice", {
      method: "PUT",
      body: payload
    }),
  listResponses: () => liveRequest<{ items: Array<Record<string, any>> }>("/responses"),
  getResponseAnalytics: () => liveRequest<Record<string, any>>("/responses/analytics"),
  generateResponse: (
    reviewId: string,
    payload: { tone?: string; preferred_length?: string; language_override?: string }
  ) =>
    liveRequest<Record<string, any>>(`/responses/reviews/${reviewId}/generate`, {
      method: "POST",
      body: payload
    }),
  updateResponseDraft: (
    responseId: string,
    payload: { draft_body?: string; selected_length?: string; tone?: string }
  ) =>
    liveRequest<Record<string, any>>(`/responses/${responseId}`, {
      method: "PATCH",
      body: payload
    }),
  approveResponse: (
    responseId: string,
    payload: { human_reviewed_sensitive?: boolean; approval_note?: string }
  ) =>
    liveRequest<Record<string, any>>(`/responses/${responseId}/approve`, {
      method: "POST",
      body: payload
    }),
  publishResponse: (responseId: string, publish_to_google = true) =>
    liveRequest<Record<string, any>>(`/responses/${responseId}/publish`, {
      method: "POST",
      body: { publish_to_google }
    }),

  // Analytics & Exports
  getAnalyticsDashboard: (params?: { location_id?: string; client_id?: string }) => {
    const qs = new URLSearchParams();
    if (params?.location_id) qs.set("location_id", params.location_id);
    if (params?.client_id) qs.set("client_id", params.client_id);
    const q = qs.toString();
    return liveRequest<Record<string, any>>(`/analytics/dashboard${q ? `?${q}` : ""}`);
  },
  exportAnalytics: (format: "csv" | "pdf", location_id?: string) => {
    const qs = new URLSearchParams({ format });
    if (location_id) qs.set("location_id", location_id);
    return liveDownloadBlob(`/analytics/export?${qs.toString()}`, `reviewguard-analytics.${format}`);
  },

  // Team Members
  listMembers: () => liveRequest<{ items: Array<Record<string, any>> }>("/members"),
  inviteMember: (payload: { email: string; full_name?: string; role: string }) =>
    liveRequest<Record<string, any>>("/members", { method: "POST", body: payload }),
  updateMember: (memberId: string, payload: { role?: string; status?: string }) =>
    liveRequest<Record<string, any>>(`/members/${memberId}`, {
      method: "PATCH",
      body: payload
    }),
  removeMember: (memberId: string) =>
    liveRequest<void>(`/members/${memberId}`, { method: "DELETE" }),

  // Billing & Subscriptions
  listBillingPlans: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/billing/plans", { auth: false }),
  getSubscription: () => liveRequest<Record<string, any>>("/billing/subscription"),
  selectSubscription: (plan_code: string, billing_cycle: "monthly" | "annual" = "monthly") =>
    liveRequest<Record<string, any>>("/billing/subscription", {
      method: "POST",
      body: { plan_code, billing_cycle },
      idempotencyKey: buildIdempotencyKey("sub-select")
    }),
  changePlan: (target_plan_code: string, billing_cycle: "monthly" | "annual" = "monthly") =>
    liveRequest<Record<string, any>>("/billing/subscription/change-plan", {
      method: "POST",
      body: { target_plan_code, billing_cycle },
      idempotencyKey: buildIdempotencyKey("sub-change")
    }),
  cancelSubscription: (reason?: string) =>
    liveRequest<Record<string, any>>("/billing/subscription/cancel", {
      method: "POST",
      body: { cancel_at_period_end: true, reason },
      idempotencyKey: buildIdempotencyKey("sub-cancel")
    }),
  getBillingUsage: () => liveRequest<Record<string, any>>("/billing/usage"),
  listInvoices: () => liveRequest<{ items: Array<Record<string, any>> }>("/billing/invoices"),

  // Agency & White-Label
  getPublicAgencyBranding: (slug: string) =>
    liveRequest<Record<string, any>>(
      `/agency/branding/public?slug=${encodeURIComponent(slug)}`,
      { auth: false }
    ),
  getAgencyWorkspace: () => liveRequest<Record<string, any>>("/agency/workspace"),
  getAgencyUsage: () => liveRequest<Record<string, any>>("/agency/usage"),
  listAgencyClients: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/agency/clients"),
  createAgencyClient: (payload: {
    name: string;
    industry?: string;
    contact_email?: string;
    website_url?: string;
  }) =>
    liveRequest<Record<string, any>>("/agency/clients", {
      method: "POST",
      body: payload
    }),
  getAgencyClient: (clientId: string) =>
    liveRequest<Record<string, any>>(`/agency/clients/${clientId}`),
  createAgencyClientLocation: (
    clientId: string,
    payload: { name: string; city?: string; region?: string; country_code?: string }
  ) =>
    liveRequest<Record<string, any>>(`/agency/clients/${clientId}/locations`, {
      method: "POST",
      body: payload
    }),
  inviteAgencyClientOwner: (
    clientId: string,
    payload: { invited_email: string; invited_role?: string }
  ) =>
    liveRequest<Record<string, any>>(`/agency/clients/${clientId}/invitations`, {
      method: "POST",
      body: payload
    }),
  getWhiteLabel: () => liveRequest<Record<string, any>>("/agency/white-label"),
  updateWhiteLabel: (payload: Record<string, any>) =>
    liveRequest<Record<string, any>>("/agency/white-label", {
      method: "PUT",
      body: payload
    }),
  getAgencyAnalytics: () => liveRequest<Record<string, any>>("/analytics/agency"),

  // Platform Admin (Privileged Step-Up Auth)
  elevateAdmin: (reason: string, scopes?: string[]) =>
    liveRequest<{
      admin_access_token: string;
      expires_at: string;
      granted_scopes: string[];
    }>("/admin/auth/elevate", {
      method: "POST",
      body: { reason, requested_scopes: scopes }
    }),
  getAdminOverview: () =>
    liveRequest<Record<string, any>>("/admin/overview", { adminAuth: true }),
  getAdminTenants: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/tenants", {
      adminAuth: true
    }),
  getAdminUsers: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/users", {
      adminAuth: true
    }),
  getAdminIntegrations: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/integrations", {
      adminAuth: true
    }),
  getAdminSubscriptions: () =>
    liveRequest<Record<string, any>>("/admin/subscriptions", { adminAuth: true }),
  getAdminPrompts: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/prompts", {
      adminAuth: true
    }),
  getAdminPolicies: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/policy-versions", {
      adminAuth: true
    }),
  getAdminTickets: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/support/tickets", {
      adminAuth: true
    }),
  getAdminMonitoring: () =>
    liveRequest<Record<string, any>>("/admin/monitoring", { adminAuth: true }),
  getAdminAuditLogs: () =>
    liveRequest<{ items: Array<Record<string, any>> }>("/admin/audit-logs", {
      adminAuth: true
    }),

  // Bulk Location Auto-Classifier & 1-Click Batch Appeal Engine
  getBulkWorkspace: (locationId?: string) =>
    liveRequest<BulkWorkspaceResponse>(
      locationId
        ? `/bulk-automation/workspace?location_id=${encodeURIComponent(locationId)}`
        : "/bulk-automation/workspace"
    ),
  loadBulkLocation: (payload: {
    business_input?: string;
    existing_location_id?: string;
    csv_or_json_content?: string;
    plain_text_reviews?: string;
    default_rating?: number;
    auto_analyze?: boolean;
  }) =>
    liveRequest<BulkLocationLoadResponse>("/bulk-automation/load-location", {
      method: "POST",
      body: payload
    }),
  prepareBulkAppealPack: (payload: {
    location_id: string;
    star_ratings: number[];
    review_ids?: string[];
    only_policy_violations?: boolean;
    not_real_customers_note?: string;
  }) =>
    liveRequest<BulkAppealPackResponse>("/bulk-automation/bulk-appeal", {
      method: "POST",
      body: payload
    }),
  exportBulkAppealPack: (payload: {
    location_id: string;
    star_ratings: number[];
    review_ids?: string[];
    only_policy_violations?: boolean;
    not_real_customers_note?: string;
    format: "pdf" | "csv" | "txt";
  }) =>
    liveDownloadPostBlob(
      "/bulk-automation/bulk-appeal/export",
      payload,
      `bulk-google-appeal.${payload.format}`
    ),
  bulkUpdateAppealStatus: (
    report_ids: string[],
    simple_status: "submitted" | "removed" | "not_removed" | "appealed",
    note?: string
  ) =>
    liveRequest<{ updated_count: number; simple_status: string }>(
      "/bulk-automation/bulk-status",
      {
        method: "POST",
        body: { report_ids, simple_status, note }
      }
    ),
  downloadBulkCsvTemplate: () =>
    liveDownloadBlob(
      "/bulk-automation/sample-template",
      "reviewguard-bulk-upload-template.csv"
    ),
  syncBulkGbp: () =>
    liveRequest<{
      locations_synced: number;
      reviews_created: number;
      reviews_updated: number;
      classified_count: number;
      active: BulkActiveLocationData | null;
    }>("/bulk-automation/sync-gbp", {
      method: "POST"
    })
};

export interface BulkStarBucketStats {
  total: number;
  appealable: number;
  genuine: number;
  submitted: number;
  removed: number;
}

export interface BulkClassifiedReview {
  review_id: string;
  report_id: string | null;
  response_id: string | null;
  reviewer_name: string;
  rating: number;
  review_text: string;
  published_at: string;
  google_review_url: string | null;
  verdict_level: "strong_removal_case" | "needs_proof" | "reply_recommended" | "positive_review";
  verdict_headline: string;
  plain_category: string;
  policy_name: string;
  explanation: string;
  violation_likelihood: number;
  appeal_eligible: boolean;
  report_status: string;
  appeal_letter: string;
  customer_reply: string | null;
}

export interface BulkActiveLocationData {
  location: {
    id: string;
    name: string;
    address: string | null;
    city: string | null;
    country_code: string | null;
    website_url: string | null;
    google_maps_url: string | null;
    google_place_id: string | null;
    gbp_connected: boolean;
    gbp_oauth_configured?: boolean;
    places_api_configured: boolean;
  };
  summary: {
    total_reviews: number;
    average_rating: number;
    total_appealable: number;
    by_star: Record<string, BulkStarBucketStats>;
  };
  buckets: Record<string, BulkClassifiedReview[]>;
  official_google_removal_tool_url: string;
  official_google_bulk_support_url: string;
}

export interface BulkWorkspaceResponse {
  locations: Array<{
    id: string;
    name: string;
    address: string | null;
    review_total_count: number;
    review_average_rating: number | null;
  }>;
  active: BulkActiveLocationData | null;
  gbp_connected: boolean;
  gbp_oauth_configured?: boolean;
  gbp_redirect_uri?: string;
  places_api_configured: boolean;
  official_google_removal_tool_url: string;
  official_google_bulk_support_url: string;
}

export interface BulkLocationLoadResponse {
  imported_count: number;
  duplicate_count: number;
  classified_count: number;
  honest_sync_notice: string;
  active: BulkActiveLocationData;
}

export interface BulkAppealPackResponse {
  location_id: string;
  business_name: string;
  case_count: number;
  star_breakdown: Record<string, number>;
  report_ids: string[];
  master_appeal_text: string;
  compliance_note: string;
  official_google_removal_tool_url: string;
  official_google_bulk_support_url: string;
  cases: BulkClassifiedReview[];
}
