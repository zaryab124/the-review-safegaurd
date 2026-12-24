export type ResponseCategory =
  | "POSITIVE_REVIEW"
  | "NEUTRAL_REVIEW"
  | "NEGATIVE_REVIEW"
  | "CUSTOMER_COMPLAINT"
  | "SERVICE_COMPLAINT"
  | "PRODUCT_COMPLAINT"
  | "DELIVERY_COMPLAINT"
  | "PRICING_COMPLAINT"
  | "UNRESOLVED_ISSUE";

export type ResponseTone = "formal" | "friendly" | "empathetic" | "professional";

export type ResponseLength = "short" | "medium" | "detailed";

export interface BrandVoiceSettings {
  id?: string | null;
  tenant_id?: string;
  location_id?: string | null;
  brand_personality: string;
  preferred_language: string;
  communication_style: string;
  default_tone: ResponseTone;
  words_to_avoid: string[];
  customer_service_guidelines: string;
  support_contact_instruction: string;
  updated_at?: string | null;
}

export interface PrivacyRiskItem {
  risk_type: string;
  severity: "high" | "medium";
  matched_excerpt: string;
  recommendation: string;
}

export interface ResponseHistoryEventItem {
  id: string;
  event_type: string;
  draft_version: number;
  actor_user_id?: string | null;
  note: string | null;
  created_at: string;
}

export interface ResponseStudioRecord {
  id: string;
  review_id: string;
  location_name: string | null;
  google_review_id: string | null;
  google_location_id: string | null;
  reviewer_display_name: string | null;
  star_rating: number | null;
  review_sentiment: string | null;
  original_review_text: string;
  response_category: ResponseCategory;
  tone: ResponseTone;
  selected_length: ResponseLength;
  language_code: string;
  variants: {
    short: string;
    medium: string;
    detailed: string;
  };
  draft_body: string;
  draft_version: number;
  published_body: string | null;
  status: "draft" | "approved" | "published" | "archived";
  requires_human_intervention: boolean;
  sensitivity_flags: string[];
  intervention_reasons: string[];
  human_reviewed_sensitive: boolean;
  privacy_risk_detected: boolean;
  privacy_findings: PrivacyRiskItem[];
  avoided_words_found: string[];
  uniqueness_score: number;
  google_reply_synced: boolean;
  google_moderation_status: string | null;
  model_name: string | null;
  adapter_mode: "production" | "dev_adapter";
  approved_at: string | null;
  published_at: string | null;
  created_at: string;
  updated_at: string;
  history: ResponseHistoryEventItem[];
}

export interface ResponsePerformancePoint {
  period: string;
  reviews_received: number;
  responses_published: number;
  response_rate_pct: number;
  avg_response_time_hours: number | null;
}

export interface ResponseAnalyticsData {
  total_reviews: number;
  answered_reviews: number;
  unanswered_reviews: number;
  response_rate_pct: number;
  avg_response_time_hours: number | null;
  median_response_time_hours: number | null;
  response_sentiment: Record<string, number>;
  tone_breakdown: Record<string, number>;
  category_breakdown: Record<string, number>;
  sensitive_held_for_human_approval: number;
  privacy_risks_flagged: number;
  performance_over_time: ResponsePerformancePoint[];
  oldest_unanswered_reviews: Array<{
    review_id: string;
    reviewer_display_name: string | null;
    star_rating: number;
    sentiment: string;
    published_at: string;
    excerpt: string;
  }>;
}

export interface ResponsePreviewReviewItem {
  review_id: string;
  google_review_id: string | null;
  google_location_id: string | null;
  business_name: string;
  location_name: string;
  reviewer_display_name: string | null;
  star_rating: number;
  sentiment: string;
  review_text: string;
  published_at: string;
  owner_reply_text: string | null;
  owner_reply_updated_at: string | null;
}

export interface ResponseStudioPreviewData {
  demo_data: boolean;
  adapter_mode: "production" | "dev_adapter";
  model_name: string;
  response_categories: ResponseCategory[];
  tones: ResponseTone[];
  brand_voice: BrandVoiceSettings;
  analytics: ResponseAnalyticsData;
  reviews: ResponsePreviewReviewItem[];
  responses: ResponseStudioRecord[];
}
