export type ClassificationCategory =
  | "POTENTIAL_FAKE_ENGAGEMENT"
  | "POTENTIAL_SPAM"
  | "POTENTIAL_COMPETITOR_CONFLICT"
  | "POTENTIAL_CONFLICT_OF_INTEREST"
  | "HARASSMENT_OR_THREATS"
  | "HATE_OR_DISCRIMINATORY_CONTENT"
  | "UNSUPPORTED_FACTUAL_ALLEGATION"
  | "GENUINE_NEGATIVE_FEEDBACK"
  | "GENUINE_POSITIVE_FEEDBACK"
  | "UNCERTAIN";

export type RecommendedAction =
  | "HUMAN_REVIEW"
  | "REQUEST_MORE_EVIDENCE"
  | "PREPARE_REPORT"
  | "RESPOND_TO_REVIEW"
  | "NO_ACTION"
  | "ESCALATE_FOR_MANUAL_INVESTIGATION";

export type IntelligenceSentiment = "positive" | "neutral" | "negative" | "mixed";

export interface AuthorizedBusinessRecordInput {
  record_id: string;
  record_type:
    | "booking_check"
    | "crm_check"
    | "hr_employment_check"
    | "incident_log"
    | "other";
  summary: string;
  customer_matched?: boolean | null;
  verified?: boolean;
}

export interface AuthorizedEvidenceInputItem {
  evidence_id: string;
  evidence_type: string;
  title: string;
  summary: string;
  verified?: boolean;
}

export interface PeerReviewSnippetInput {
  review_id: string;
  rating: number;
  review_text: string;
  published_at?: string | null;
}

export interface Stage1LanguageOutput {
  detected_language: string;
  sentiment: IntelligenceSentiment;
  review_intent: string;
  offensive_or_threatening_detected: boolean;
  offensive_markers: string[];
  extracted_claims: string[];
}

export interface Stage2PatternOutput {
  repeated_phrases: string[];
  max_similarity_score: number;
  duplicate_detected: boolean;
  similar_review_ids: string[];
  suspicious_cluster_detected: boolean;
  cluster_summary: string | null;
  corpus_size_compared: number;
}

export interface Stage3ContextOutput {
  business_industry: string;
  authorized_inputs_used: string[];
  verified_evidence_count: number;
  customer_record_match: "matched" | "not_found_in_provided_records" | "not_provided";
  contextual_notes: string[];
  safeguard_checks_passed: string[];
}

export interface PolicyReferenceMatchItem {
  policy_version: string;
  policy_code: string;
  policy_name: string;
  policy_explanation: string;
  relevant_review_excerpt: string;
  supporting_evidence: string[];
  missing_evidence: string[];
  confidence: number;
  uncertainty_note: string;
}

export interface AssessmentScoresOutput {
  violation_likelihood: number;
  evidence_strength: number;
  model_confidence: number;
  disclaimer: string;
}

export interface EvidenceProvenanceRecord {
  source_type:
    | "review_text"
    | "review_metadata"
    | "business_record"
    | "owner_verified_evidence"
    | "pattern_comparison";
  reference_id: string | null;
  description: string;
  verified: boolean;
  lawfully_authorized: boolean;
}

export interface TokenUsageOutput {
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface ReviewIntelligenceAnalysisResult {
  review_id: string;
  tenant_id: string;
  primary_classification: ClassificationCategory;
  secondary_classifications: ClassificationCategory[];
  sentiment: IntelligenceSentiment;
  scores: AssessmentScoresOutput;
  policy_references: PolicyReferenceMatchItem[];
  supporting_evidence: string[];
  evidence_provenance: EvidenceProvenanceRecord[];
  missing_evidence: string[];
  explanation: string;
  recommended_action: RecommendedAction;
  stage1_language: Stage1LanguageOutput;
  stage2_patterns: Stage2PatternOutput;
  stage3_context: Stage3ContextOutput;
  prompt_version: string;
  policy_catalog_version: string;
  model_name: string;
  adapter_mode: "production" | "dev_adapter";
  token_usage: TokenUsageOutput;
  cache_hit: boolean;
  auto_report_gate_passed: boolean;
  input_fingerprint: string;
  analyzed_at: string;
}

export interface EvaluationThresholdsConfig {
  min_precision: number;
  min_recall: number;
  max_false_positive_rate: number;
  max_false_negative_rate: number;
  min_category_accuracy: number;
  max_expected_calibration_error: number;
  max_brier_score: number;
}

export interface CategoryEvaluationMetric {
  category: ClassificationCategory;
  support: number;
  true_positives: number;
  false_positives: number;
  false_negatives: number;
  precision: number;
  recall: number;
  accuracy: number;
}

export interface CalibrationBinMetric {
  bin_label: string;
  count: number;
  avg_predicted_probability: number;
  empirical_violation_rate: number;
}

export interface EvaluationReportData {
  dataset_version: string;
  prompt_version: string;
  model_name: string;
  adapter_mode: string;
  sample_count: number;
  industries_covered: string[];
  languages_covered: string[];
  precision: number;
  recall: number;
  f1_score: number;
  false_positive_rate: number;
  false_negative_rate: number;
  category_accuracy: number;
  expected_calibration_error: number;
  brier_score: number;
  calibration_bins: CalibrationBinMetric[];
  category_breakdown: CategoryEvaluationMetric[];
  thresholds: EvaluationThresholdsConfig;
  gate_passed: boolean;
  failed_gates: string[];
  evaluated_at: string;
}

export interface PromptVersionSummary {
  version: string;
  policy_catalog_version: string;
  description: string;
  is_default: boolean;
}

export interface PolicyCatalogSummary {
  policy_code: string;
  policy_version: string;
  policy_name: string;
  policy_explanation: string;
  categories: ClassificationCategory[];
  required_evidence_guidance: string[];
}

export interface IntelligenceSampleScenario {
  id: string;
  label: string;
  business_industry: string;
  rating: number;
  reviewer_display_name: string | null;
  review_text: string;
  business_records: AuthorizedBusinessRecordInput[];
  verified_evidence: AuthorizedEvidenceInputItem[];
  peer_reviews: PeerReviewSnippetInput[];
}

export interface IntelligencePreviewData {
  demo_data: boolean;
  adapter_mode: "production" | "dev_adapter";
  model_name: string;
  default_prompt_version: string;
  policy_catalog_version: string;
  classification_categories: ClassificationCategory[];
  recommended_actions: RecommendedAction[];
  prompts: PromptVersionSummary[];
  policies: PolicyCatalogSummary[];
  sample_scenarios: IntelligenceSampleScenario[];
  latest_evaluation: EvaluationReportData | null;
  auto_report_gate_passed: boolean;
  budget: {
    monthly_ai_cost_limit_usd: number;
    monthly_ai_token_limit: number;
    monthly_ai_analysis_limit: number;
    used_cost_usd: number;
    used_tokens: number;
    used_analyses: number;
    cache_entries: number;
  };
  recent_analyses: ReviewIntelligenceAnalysisResult[];
}

export interface IntelligenceAnalyzeRequestPayload {
  review_id: string;
  business_industry: string;
  rating: number;
  review_text: string;
  reviewer_display_name?: string | null;
  prompt_version: string;
  force_reanalysis: boolean;
  business_records: AuthorizedBusinessRecordInput[];
  verified_evidence: AuthorizedEvidenceInputItem[];
  peer_reviews: PeerReviewSnippetInput[];
}
