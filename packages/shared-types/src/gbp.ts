export type GbpDataOrigin =
  | "google_gbp"
  | "mock_provider"
  | "csv_import"
  | "manual";

export interface GbpAccountInfo {
  account_name: string;
  account_id: string;
  display_name: string;
  account_type: string;
  verification_state: string;
  data_origin: GbpDataOrigin;
}

export interface GbpLocationVerificationInfo {
  is_verified: boolean;
  has_voice_of_merchant: boolean;
  has_business_authority: boolean;
  verification_status: string;
  next_action: string | null;
}

export interface GbpDiscoveredLocation {
  google_location_id: string;
  resource_name: string;
  account_name: string;
  title: string;
  store_code: string | null;
  address_line1: string | null;
  city: string | null;
  region: string | null;
  postal_code: string | null;
  country_code: string | null;
  website_uri: string | null;
  verification: GbpLocationVerificationInfo;
  data_origin: GbpDataOrigin;
  connected?: boolean;
}

export interface GbpOwnerReplyInfo {
  comment: string;
  updated_at: string | null;
  moderation_status: string | null;
}

export interface GbpSyncedReviewItem {
  google_review_id: string;
  google_location_id: string;
  location_name: string;
  reviewer_display_name: string | null;
  star_rating: number;
  comment: string;
  created_at: string;
  updated_at: string;
  owner_reply: GbpOwnerReplyInfo | null;
  data_origin: GbpDataOrigin;
  last_synced_at: string;
}

export interface GbpSyncRunItem {
  id: string;
  location_name: string;
  sync_mode: "initial" | "scheduled" | "incremental" | "manual" | "csv_import";
  data_origin: GbpDataOrigin;
  status:
    | "running"
    | "succeeded"
    | "partial_failure"
    | "failed"
    | "rate_limited"
    | "reauth_required";
  pages_fetched: number;
  reviews_created: number;
  reviews_updated: number;
  replies_synced: number;
  retry_count: number;
  rate_limit_hits: number;
  error_message: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface GbpWorkspacePreviewData {
  oauth: {
    connected: boolean;
    status: "connected" | "dev_adapter" | "revoked" | "reauth_required";
    adapter_mode: "production" | "dev_adapter";
    scope: string;
    token_storage: string;
    last_refreshed_at: string | null;
    separate_from_signin: boolean;
  };
  accounts: GbpAccountInfo[];
  discovered_locations: GbpDiscoveredLocation[];
  connected_location_ids: string[];
  reviews: GbpSyncedReviewItem[];
  sync_runs: GbpSyncRunItem[];
  compliance_notice: string;
}
