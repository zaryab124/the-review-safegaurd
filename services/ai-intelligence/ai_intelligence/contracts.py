"""Strict Pydantic v2 schemas for the Phase 4 AI Review Intelligence Engine."""
from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator


class ClassificationCategory(StrEnum):
    """Exact 10 structured review classification categories."""

    POTENTIAL_FAKE_ENGAGEMENT = "POTENTIAL_FAKE_ENGAGEMENT"
    POTENTIAL_SPAM = "POTENTIAL_SPAM"
    POTENTIAL_COMPETITOR_CONFLICT = "POTENTIAL_COMPETITOR_CONFLICT"
    POTENTIAL_CONFLICT_OF_INTEREST = "POTENTIAL_CONFLICT_OF_INTEREST"
    HARASSMENT_OR_THREATS = "HARASSMENT_OR_THREATS"
    HATE_OR_DISCRIMINATORY_CONTENT = "HATE_OR_DISCRIMINATORY_CONTENT"
    UNSUPPORTED_FACTUAL_ALLEGATION = "UNSUPPORTED_FACTUAL_ALLEGATION"
    GENUINE_NEGATIVE_FEEDBACK = "GENUINE_NEGATIVE_FEEDBACK"
    GENUINE_POSITIVE_FEEDBACK = "GENUINE_POSITIVE_FEEDBACK"
    UNCERTAIN = "UNCERTAIN"


VIOLATION_CATEGORIES: frozenset[ClassificationCategory] = frozenset(
    {
        ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT,
        ClassificationCategory.POTENTIAL_SPAM,
        ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT,
        ClassificationCategory.POTENTIAL_CONFLICT_OF_INTEREST,
        ClassificationCategory.HARASSMENT_OR_THREATS,
        ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT,
        ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION,
    }
)


class RecommendedAction(StrEnum):
    """Exact 6 structured workflow recommendations."""

    HUMAN_REVIEW = "HUMAN_REVIEW"
    REQUEST_MORE_EVIDENCE = "REQUEST_MORE_EVIDENCE"
    PREPARE_REPORT = "PREPARE_REPORT"
    RESPOND_TO_REVIEW = "RESPOND_TO_REVIEW"
    NO_ACTION = "NO_ACTION"
    ESCALATE_FOR_MANUAL_INVESTIGATION = "ESCALATE_FOR_MANUAL_INVESTIGATION"


# Backwards-compatible Phase 0 enums preserved for existing tests & adapters
class PolicyViolationCategory(StrEnum):
    SPAM_OR_FAKE_CONTENT = "spam_or_fake_content"
    CONFLICT_OF_INTEREST = "conflict_of_interest"
    OFF_TOPIC = "off_topic"
    HARASSMENT_OR_HATE_SPEECH = "harassment_or_hate_speech"
    IMPERSONATION = "impersonation"
    PERSONAL_INFORMATION = "personal_information"
    NONE_DETECTED = "none_detected"


class RiskSeverity(StrEnum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class ReviewRiskAnalysisRequest(BaseModel):
    tenant_id: UUID
    review_id: str
    platform: str
    rating: int = Field(ge=1, le=5)
    review_text: str = Field(min_length=1, max_length=10000)
    author_name: str | None = None


class ReviewRiskAnalysisResult(BaseModel):
    tenant_id: UUID
    review_id: str
    suspicion_score: float = Field(ge=0.0, le=1.0)
    severity: RiskSeverity
    detected_categories: list[PolicyViolationCategory]
    rationale: str
    recommended_evidence: list[str]
    model_name: str
    adapter_mode: str
    disclaimer: str


# ---------------------------------------------------------------------------
# Phase 4 Multi-Stage Input & Output Contracts
# ---------------------------------------------------------------------------


class AuthorizedBusinessRecord(BaseModel):
    """Lawfully authorized business-provided record (e.g., POS/booking/HR check)."""

    record_id: str
    record_type: Literal["booking_check", "crm_check", "hr_employment_check", "incident_log", "other"]
    summary: str = Field(min_length=3, max_length=1000)
    customer_matched: bool | None = None
    verified: bool = True


class AuthorizedEvidenceInput(BaseModel):
    """Verified evidence explicitly supplied by an authorized business operator."""

    evidence_id: str
    evidence_type: str
    title: str
    summary: str = Field(min_length=3, max_length=1000)
    verified: bool = True


class PeerReviewSnippet(BaseModel):
    """Same-location/tenant review used strictly for Stage 2 text pattern comparison."""

    review_id: str
    rating: int = Field(ge=1, le=5)
    review_text: str
    published_at: datetime | None = None


class ReviewAnalysisInput(BaseModel):
    tenant_id: UUID
    review_id: str
    platform: str = "google_business_profile"
    business_industry: str = "general"
    rating: int = Field(ge=1, le=5)
    review_text: str = Field(min_length=1, max_length=10000)
    reviewer_display_name: str | None = None
    review_date: datetime | None = None
    business_records: list[AuthorizedBusinessRecord] = Field(default_factory=list)
    verified_evidence: list[AuthorizedEvidenceInput] = Field(default_factory=list)
    peer_reviews: list[PeerReviewSnippet] = Field(default_factory=list)
    prompt_version: str = "rg-intel-v1.1.0"
    auto_report_gate_passed: bool = False


class Stage1LanguageAnalysis(BaseModel):
    detected_language: str
    sentiment: Literal["positive", "neutral", "negative", "mixed"]
    review_intent: str
    offensive_or_threatening_detected: bool
    offensive_markers: list[str] = Field(default_factory=list)
    extracted_claims: list[str] = Field(default_factory=list)


class Stage2PatternAnalysis(BaseModel):
    repeated_phrases: list[str] = Field(default_factory=list)
    max_similarity_score: float = Field(ge=0.0, le=1.0, default=0.0)
    duplicate_detected: bool = False
    similar_review_ids: list[str] = Field(default_factory=list)
    suspicious_cluster_detected: bool = False
    cluster_summary: str | None = None
    corpus_size_compared: int = Field(ge=0, default=0)


class Stage3ContextualAnalysis(BaseModel):
    business_industry: str
    authorized_inputs_used: list[str] = Field(default_factory=list)
    verified_evidence_count: int = Field(ge=0, default=0)
    customer_record_match: Literal[
        "matched", "not_found_in_provided_records", "not_provided"
    ] = "not_provided"
    contextual_notes: list[str] = Field(default_factory=list)
    safeguard_checks_passed: list[str] = Field(default_factory=list)


class PolicyReferenceMatch(BaseModel):
    policy_version: str
    policy_code: str
    policy_name: str
    policy_explanation: str
    relevant_review_excerpt: str
    supporting_evidence: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    confidence: int = Field(ge=0, le=100)
    uncertainty_note: str


class AssessmentScores(BaseModel):
    """Three independent internal 0-100 assessment scores (NOT Google's removal probability)."""

    violation_likelihood: int = Field(ge=0, le=100)
    evidence_strength: int = Field(ge=0, le=100)
    model_confidence: int = Field(ge=0, le=100)
    disclaimer: str = (
        "Internal AI ReviewGuard assessment scores only; these do not represent "
        "Google's probability of review removal."
    )


class EvidenceProvenanceItem(BaseModel):
    source_type: Literal[
        "review_text",
        "review_metadata",
        "business_record",
        "owner_verified_evidence",
        "pattern_comparison",
    ]
    reference_id: str | None = None
    description: str
    verified: bool
    lawfully_authorized: bool = True


class TokenUsageMetrics(BaseModel):
    prompt_tokens: int = Field(ge=0, default=0)
    completion_tokens: int = Field(ge=0, default=0)
    total_tokens: int = Field(ge=0, default=0)
    estimated_cost_usd: float = Field(ge=0.0, default=0.0)


class GeminiStructuredDecision(BaseModel):
    """Strict JSON schema enforced when decoding Gemini API responses."""

    primary_classification: ClassificationCategory
    secondary_classifications: list[ClassificationCategory] = Field(default_factory=list)
    sentiment: Literal["positive", "neutral", "negative", "mixed"]
    violation_likelihood: int = Field(ge=0, le=100)
    evidence_strength: int = Field(ge=0, le=100)
    model_confidence: int = Field(ge=0, le=100)
    policy_codes: list[str] = Field(default_factory=list)
    relevant_excerpt: str = ""
    supporting_evidence: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    uncertainty_note: str = ""
    explanation: str = Field(min_length=10, max_length=3000)
    recommended_action: RecommendedAction


class ReviewIntelligenceResult(BaseModel):
    """Complete structured output from the 6-stage AI Review Intelligence Engine."""

    review_id: str
    tenant_id: UUID
    primary_classification: ClassificationCategory
    secondary_classifications: list[ClassificationCategory] = Field(default_factory=list)
    sentiment: Literal["positive", "neutral", "negative", "mixed"]
    scores: AssessmentScores
    policy_references: list[PolicyReferenceMatch] = Field(default_factory=list)
    supporting_evidence: list[str] = Field(default_factory=list)
    evidence_provenance: list[EvidenceProvenanceItem] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)
    explanation: str
    recommended_action: RecommendedAction
    stage1_language: Stage1LanguageAnalysis
    stage2_patterns: Stage2PatternAnalysis
    stage3_context: Stage3ContextualAnalysis
    prompt_version: str
    policy_catalog_version: str
    model_name: str
    adapter_mode: Literal["production", "dev_adapter"]
    token_usage: TokenUsageMetrics = Field(default_factory=TokenUsageMetrics)
    cache_hit: bool = False
    auto_report_gate_passed: bool = False
    input_fingerprint: str = ""
    analyzed_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @field_validator("secondary_classifications")
    @classmethod
    def deduplicate_secondary(
        cls, value: list[ClassificationCategory], info
    ) -> list[ClassificationCategory]:
        primary = info.data.get("primary_classification")
        seen: list[ClassificationCategory] = []
        for cat in value:
            if cat != primary and cat not in seen:
                seen.append(cat)
        return seen
