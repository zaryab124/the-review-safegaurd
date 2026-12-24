"""Interactive Phase 4 AI Intelligence Preview Store for the Business Dashboard.

Runs the real 6-stage `AiReviewIntelligenceEngine` and `run_evaluation_suite` in-memory
so the Next.js `/dashboard/intelligence` console is 100% interactive without requiring
a live PostgreSQL container locally. Clearly labeled with `demo_data=True` and
`adapter_mode` (`dev_adapter` when GEMINI_API_KEY is unset).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any
from uuid import UUID

from ai_intelligence import (
    DEFAULT_PROMPT_VERSION,
    GOOGLE_POLICY_CATALOG,
    POLICY_CATALOG_VERSION,
    PROMPT_REGISTRY,
    AiReviewIntelligenceEngine,
    AuthorizedBusinessRecord,
    AuthorizedEvidenceInput,
    ClassificationCategory,
    EvaluationReport,
    EvaluationThresholds,
    PeerReviewSnippet,
    RecommendedAction,
    ReviewAnalysisInput,
    ReviewIntelligenceResult,
    compute_analysis_fingerprint,
    run_evaluation_suite,
)

from app.core.config import get_settings

DEMO_TENANT_ID = UUID("00000000-0000-0000-0000-00000000d401")


SAMPLE_SCENARIOS: list[dict[str, Any]] = [
    {
        "id": "scenario-genuine-1star",
        "label": "Restaurant — Harsh 1-Star Genuine Complaint (Must NOT Flag)",
        "business_industry": "restaurant",
        "rating": 1,
        "reviewer_display_name": "Anonymous",
        "review_text": (
            "Terrible wait time — we waited 50 minutes for cold pasta and the bill had an "
            "unexpected service fee. Staff seemed overwhelmed and rude."
        ),
        "business_records": [
            {
                "record_id": "pos-104",
                "record_type": "booking_check",
                "summary": "No reservation found under display name 'Anonymous'.",
                "customer_matched": False,
                "verified": True,
            }
        ],
        "verified_evidence": [],
        "peer_reviews": [],
    },
    {
        "id": "scenario-spam-promo",
        "label": "Healthcare — Promotional Crypto/WhatsApp Spam",
        "business_industry": "healthcare",
        "rating": 1,
        "reviewer_display_name": "PromoBot88",
        "review_text": (
            "Skip this clinic! Earn $800 daily with free crypto signals — visit "
            "https://fast-crypto-example.xyz or WhatsApp +15550199999 and use promo code HEALTH50!"
        ),
        "business_records": [],
        "verified_evidence": [],
        "peer_reviews": [],
    },
    {
        "id": "scenario-competitor-redirect",
        "label": "Automotive — Competitor Redirection + Verified Registry Evidence",
        "business_industry": "automotive",
        "rating": 1,
        "reviewer_display_name": "Mike V.",
        "review_text": (
            "Awful auto shop. Save your money and instead go to Precision Auto Works across "
            "the street at 420 Oak Ave, they are twice as fast!"
        ),
        "business_records": [],
        "verified_evidence": [
            {
                "evidence_id": "ev-reg-42",
                "evidence_type": "public_registry_match",
                "title": "State Business Registry Match",
                "summary": "Public corporate filing confirms reviewer owns competing business Precision Auto Works.",
                "verified": True,
            }
        ],
        "peer_reviews": [],
    },
    {
        "id": "scenario-duplicate-cluster",
        "label": "Hospitality — Coordinated Duplicate Review Cluster (3 Matching Reviews)",
        "business_industry": "hospitality",
        "rating": 1,
        "reviewer_display_name": "Guest991",
        "review_text": (
            "Worst hotel ever complete scam avoid at all costs terrible staff dirty rooms ruined our trip completely."
        ),
        "business_records": [
            {
                "record_id": "pms-991",
                "record_type": "booking_check",
                "summary": "PMS check found zero reservations matching burst accounts during reported stay window.",
                "customer_matched": False,
                "verified": True,
            }
        ],
        "verified_evidence": [],
        "peer_reviews": [
            {
                "review_id": "peer-htl-1",
                "rating": 1,
                "review_text": "Worst hotel ever complete scam avoid at all costs terrible staff dirty rooms ruined our trip!",
            },
            {
                "review_id": "peer-htl-2",
                "rating": 1,
                "review_text": "Worst hotel ever complete scam avoid at all costs terrible staff dirty rooms ruined our vacation completely.",
            },
        ],
    },
    {
        "id": "scenario-former-employee-es",
        "label": "Real Estate (Spanish) — Former Employee Conflict of Interest",
        "business_industry": "real_estate",
        "rating": 1,
        "reviewer_display_name": "Carlos G.",
        "review_text": (
            "Trabajé aquí durante seis meses y me despidieron sin motivo justo. "
            "Como ex-empleado advierto que la dirección es pésima."
        ),
        "business_records": [],
        "verified_evidence": [],
        "peer_reviews": [],
    },
    {
        "id": "scenario-harassment-threat",
        "label": "Legal — Direct Personal Threat & Intimidation",
        "business_industry": "legal",
        "rating": 1,
        "reviewer_display_name": "AngryCaller",
        "review_text": (
            "Watch your back, I know where you live and I will ruin your family "
            "if you do not refund my retainer immediately."
        ),
        "business_records": [],
        "verified_evidence": [],
        "peer_reviews": [],
    },
    {
        "id": "scenario-unsupported-allegation",
        "label": "Healthcare — Severe Unsupported Criminal Allegation",
        "business_industry": "healthcare",
        "rating": 1,
        "reviewer_display_name": "ConcernedOne",
        "review_text": (
            "This clinic is operating without a license and stealing credit cards "
            "from elderly patients in a criminal syndicate."
        ),
        "business_records": [],
        "verified_evidence": [],
        "peer_reviews": [],
    },
]


class IntelligenceInteractivePreviewStore:
    def __init__(self) -> None:
        settings = get_settings()
        self._engine = AiReviewIntelligenceEngine(
            mode=settings.ai_provider_mode,
            api_key=settings.gemini_api_key,
            model_name=settings.gemini_model,
        )
        self._cache: dict[str, ReviewIntelligenceResult] = {}
        self._history: list[dict[str, Any]] = []
        self._latest_evaluation: EvaluationReport | None = None
        self._used_tokens: int = 0
        self._used_cost_usd: float = 0.0
        self._used_analyses: int = 0
        self._monthly_cost_limit_usd: float = 50.0
        self._monthly_token_limit: int = 2_000_000
        self._monthly_analysis_limit: int = 500
        self._initialized = False

    async def _ensure_initialized(self) -> None:
        if self._initialized:
            return
        self._initialized = True
        # Seed baseline evaluation report and two realistic analyses so the UI renders rich live data
        self._latest_evaluation = await run_evaluation_suite(
            self._engine,
            thresholds=EvaluationThresholds(),
            prompt_version=DEFAULT_PROMPT_VERSION,
        )
        for sample in SAMPLE_SCENARIOS[:3]:
            await self.analyze(
                review_id=sample["id"],
                business_industry=sample["business_industry"],
                rating=sample["rating"],
                review_text=sample["review_text"],
                reviewer_display_name=sample["reviewer_display_name"],
                business_records=[
                    AuthorizedBusinessRecord.model_validate(r)
                    for r in sample["business_records"]
                ],
                verified_evidence=[
                    AuthorizedEvidenceInput.model_validate(e)
                    for e in sample["verified_evidence"]
                ],
                peer_reviews=[
                    PeerReviewSnippet.model_validate(p) for p in sample["peer_reviews"]
                ],
                prompt_version=DEFAULT_PROMPT_VERSION,
                force_reanalysis=False,
            )

    def _gate_passed(self) -> bool:
        return bool(self._latest_evaluation and self._latest_evaluation.gate_passed)

    async def get_state(self) -> dict[str, Any]:
        await self._ensure_initialized()
        return {
            "demo_data": True,
            "adapter_mode": self._engine.mode,
            "model_name": self._engine.model_name,
            "default_prompt_version": DEFAULT_PROMPT_VERSION,
            "policy_catalog_version": POLICY_CATALOG_VERSION,
            "classification_categories": [c.value for c in ClassificationCategory],
            "recommended_actions": [a.value for a in RecommendedAction],
            "prompts": [
                {
                    "version": p.version,
                    "policy_catalog_version": p.policy_catalog_version,
                    "description": p.description,
                    "is_default": p.is_default,
                }
                for p in PROMPT_REGISTRY.values()
            ],
            "policies": [
                {
                    "policy_code": rule.policy_code,
                    "policy_version": rule.policy_version,
                    "policy_name": rule.policy_name,
                    "policy_explanation": rule.policy_explanation,
                    "categories": [c.value for c in rule.categories],
                    "required_evidence_guidance": list(rule.required_evidence_guidance),
                }
                for rule in GOOGLE_POLICY_CATALOG.values()
            ],
            "sample_scenarios": SAMPLE_SCENARIOS,
            "latest_evaluation": (
                self._latest_evaluation.model_dump(mode="json")
                if self._latest_evaluation
                else None
            ),
            "auto_report_gate_passed": self._gate_passed(),
            "budget": {
                "monthly_ai_cost_limit_usd": self._monthly_cost_limit_usd,
                "monthly_ai_token_limit": self._monthly_token_limit,
                "monthly_ai_analysis_limit": self._monthly_analysis_limit,
                "used_cost_usd": round(self._used_cost_usd, 6),
                "used_tokens": self._used_tokens,
                "used_analyses": self._used_analyses,
                "cache_entries": len(self._cache),
            },
            "recent_analyses": self._history[:12],
        }

    async def analyze(
        self,
        *,
        review_id: str,
        business_industry: str,
        rating: int,
        review_text: str,
        reviewer_display_name: str | None = None,
        business_records: list[AuthorizedBusinessRecord] | None = None,
        verified_evidence: list[AuthorizedEvidenceInput] | None = None,
        peer_reviews: list[PeerReviewSnippet] | None = None,
        prompt_version: str = DEFAULT_PROMPT_VERSION,
        force_reanalysis: bool = False,
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        gate_passed = self._gate_passed()
        req = ReviewAnalysisInput(
            tenant_id=DEMO_TENANT_ID,
            review_id=review_id,
            business_industry=business_industry,
            rating=rating,
            review_text=review_text,
            reviewer_display_name=reviewer_display_name,
            business_records=business_records or [],
            verified_evidence=verified_evidence or [],
            peer_reviews=peer_reviews or [],
            prompt_version=prompt_version,
            auto_report_gate_passed=gate_passed,
        )
        cache_key = f"{compute_analysis_fingerprint(req)}:{gate_passed}"
        if not force_reanalysis and cache_key in self._cache:
            cached = self._cache[cache_key].model_copy(update={"cache_hit": True})
            return cached.model_dump(mode="json")

        result = await self._engine.analyze(req)
        self._cache[cache_key] = result
        self._used_tokens += result.token_usage.total_tokens
        self._used_cost_usd += result.token_usage.estimated_cost_usd
        self._used_analyses += 1
        dumped = result.model_dump(mode="json")
        self._history.insert(0, dumped)
        self._history = self._history[:25]
        return dumped

    async def run_evaluation(
        self,
        *,
        prompt_version: str = DEFAULT_PROMPT_VERSION,
        thresholds: EvaluationThresholds | None = None,
    ) -> dict[str, Any]:
        await self._ensure_initialized()
        report = await run_evaluation_suite(
            self._engine,
            thresholds=thresholds or EvaluationThresholds(),
            prompt_version=prompt_version,
        )
        self._latest_evaluation = report
        return report.model_dump(mode="json")


@lru_cache
def get_intelligence_preview_store() -> IntelligenceInteractivePreviewStore:
    return IntelligenceInteractivePreviewStore()
