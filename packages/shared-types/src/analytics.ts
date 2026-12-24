export interface RatingDistributionItem {
  stars: number;
  count: number;
  percentage: number;
}

export interface PolicyViolationBreakdownItem {
  category: string;
  count: number;
  percentage_of_reviews: number;
}

export interface UnresolvedComplaintSummary {
  review_id: string;
  location_name: string;
  client_name: string | null;
  rating: number;
  sentiment: string;
  published_at: string;
  excerpt: string;
}

export interface ComplaintThemeMetric {
  theme_key: string;
  label: string;
  dimension: "service" | "product";
  mention_count: number;
  share_of_negative_pct: number;
  affected_locations: string[];
  supporting_review_ids: string[];
}

export interface EmergingComplaintMetric {
  theme_key: string;
  label: string;
  recent_mentions: number;
  earlier_mentions: number;
  trend_delta_pct: number;
  affected_locations: string[];
  supporting_review_ids: string[];
}

export interface ProductServiceFeedbackMetric {
  theme_key: string;
  label: string;
  dimension: "service" | "product";
  positive_mentions: number;
  negative_mentions: number;
  total_mentions: number;
  net_satisfaction_pct: number;
}

export interface SatisfactionTrendPoint {
  period: string;
  review_count: number;
  average_rating: number;
  positive_pct: number;
  negative_pct: number;
  response_rate_pct: number;
  is_volume_anomaly: boolean;
}

export interface SimilarityClusterMetric {
  cluster_id: string;
  review_count: number;
  avg_similarity: number;
  affected_locations: string[];
  avg_rating: number;
  shared_phrases: string[];
  sample_excerpt: string;
  review_ids: string[];
}

export interface VolumeAnomalyMetric {
  date: string;
  review_count: number;
  baseline_daily_avg: number;
  multiplier: number;
  z_score: number;
  negative_share_pct: number;
  affected_locations: string[];
  severity: "high" | "medium";
  review_ids: string[];
}

export interface EntityComparisonMetric {
  id: string;
  name: string;
  client_name?: string;
  location_count?: number;
  review_count: number;
  average_rating: number;
  review_growth_pct?: number | null;
  positive_pct: number;
  negative_pct: number;
  policy_violation_count: number;
  policy_violation_rate_pct: number;
  response_rate_pct: number;
  average_response_time_hours: number | null;
  unresolved_complaints: number;
  top_complaint: string | null;
}

export interface GroundedAiInsight {
  insight_id: string;
  category:
    | "recurring_complaint"
    | "emerging_complaint"
    | "positive_strength"
    | "volume_anomaly"
    | "similarity_cluster";
  severity: "high" | "medium" | "positive";
  summary: string;
  recommended_action: string;
  supporting_review_count: number;
  supporting_review_ids: string[];
  affected_locations: string[];
}

export interface AnalyticsScheduleItem {
  id: string;
  client_id: string | null;
  location_id: string | null;
  name: string;
  cadence: "daily" | "weekly" | "monthly";
  export_format: "pdf" | "csv" | "both";
  recipients: string[];
  is_active: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  created_at: string;
}

export interface Phase7AnalyticsReport {
  demo_data?: boolean;
  scope_label: string;
  filters: {
    start_date: string | null;
    end_date: string | null;
    location_id: string | null;
    client_id: string | null;
  };
  dashboard: {
    total_review_count: number;
    average_rating: number;
    rating_distribution: RatingDistributionItem[];
    review_growth: {
      current_period_count: number;
      prior_period_count: number;
      delta: number;
      growth_pct: number;
    };
    sentiment_distribution: Array<{
      sentiment: "positive" | "neutral" | "negative";
      count: number;
      percentage: number;
    }>;
    potential_policy_violations_total: number;
    policy_violation_distribution: PolicyViolationBreakdownItem[];
    response_rate_pct: number;
    average_response_time_hours: number | null;
    median_response_time_hours: number | null;
    unresolved_customer_complaints_count: number;
    unresolved_customer_complaints: UnresolvedComplaintSummary[];
  };
  advanced: {
    frequently_mentioned_complaints: ComplaintThemeMetric[];
    product_and_service_feedback: ProductServiceFeedbackMetric[];
    customer_satisfaction_trends: SatisfactionTrendPoint[];
    emerging_complaints: EmergingComplaintMetric[];
    review_similarity_clusters: SimilarityClusterMetric[];
    volume_anomalies: VolumeAnomalyMetric[];
    location_comparison: EntityComparisonMetric[];
    business_performance: {
      active_locations: number;
      active_clients: number;
      total_reviews: number;
      average_rating: number;
      response_rate_pct: number;
      violation_rate_pct: number;
    };
  };
  agency: {
    client_comparison: EntityComparisonMetric[];
    location_comparison: EntityComparisonMetric[];
  };
  ai_insights: GroundedAiInsight[];
  available_locations: Array<{ id: string; name: string; client_id?: string | null }>;
  available_clients: Array<{ id: string; name: string; industry?: string | null }>;
  schedules?: AnalyticsScheduleItem[];
  generated_at: string;
}
