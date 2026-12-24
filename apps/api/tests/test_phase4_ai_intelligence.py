"""Phase 4 automated tests for the AI Review Intelligence Engine.

Verifies:
1. All 10 exact classification categories + multi-label secondary classifications
   across multiple industries and languages.
2. Ethical evidence guardrails:
   - Harsh 1-star genuine negative review -> GENUINE_NEGATIVE_FEEDBACK (never PREPARE_REPORT)
   - Unknown/anonymous 1-star reviewer with unmatched CRM/POS record -> NEVER inferred as
     competitor conflict or fake reviewer
   - Guardrail post-processor overrides overeager/hallucinated LLM decisions
3. Stage 2 pattern analysis: repeated phrases, duplication, and suspicious cluster detection.
4. Production Gemini async engine: exponential retries on transient errors, strict JSON
   Pydantic validation, token/cost tracking, and API key guard.
5. Evaluation suite: Precision, Recall, FPR, FNR, Category Accuracy, Calibration (ECE & Brier),
   configurable thresholds, and quality gate enforcement.
6. DB-backed `/api/v1/intelligence/*` REST endpoints:
   - Auto-report gate blocks PREPARE_REPORT until evaluation passes
   - Deterministic SHA-256 caching (`cache_hit=True`) & zero extra tokens on cache hit
   - `force_reanalysis=True` and prompt version switching preserve full history (`is_latest`)
   - Tenant monthly cost/token budget enforcement (HTTP 429 `AI_BUDGET_EXCEEDED`)
   - Cross-tenant isolation (HTTP 404) and granular RBAC (`reviews:analyze` -> HTTP 403)
7. Interactive Phase 4 preview API (`/api/v1/dashboard/business/intelligence-preview/*`)
   and ARQ background worker job (`analyze_review_risk_job`).
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from uuid import UUID, uuid4

import httpx
import pytest
import pytest_asyncio
from ai_intelligence import (
    AiReviewIntelligenceEngine,
    AuthorizedBusinessRecord,
    ClassificationCategory,
    EvaluationThresholds,
    GeminiStructuredDecision,
    PeerReviewSnippet,
    RecommendedAction,
    ReviewAnalysisInput,
    run_evaluation_suite,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.models import Location, Review
from app.db.session import DatabaseManager, get_db_manager, get_db_session
from app.main import create_app
from app.queue.redis_client import get_redis_manager
from app.queue.worker import analyze_review_risk_job
from tests.conftest import StubHealthTarget


@pytest_asyncio.fixture
async def intel_env() -> AsyncIterator[tuple[httpx.AsyncClient, DatabaseManager]]:
    settings = Settings(
        app_env="test",
        log_format="json",
        database_url="sqlite+aiosqlite:///:memory:",
        auth_mode="jwt",
        auth_jwt_secret="phase4-intel-test-jwt-secret-minimum-32-chars",
        credentials_encryption_key="phase4-intel-test-encryption-key-32-chars",
        ai_provider_mode="dev_adapter",
    )
    db_manager = DatabaseManager(settings)
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    app = create_app(settings=settings)

    async def _override_db_session() -> AsyncIterator[AsyncSession]:
        async with db_manager.session_factory() as session:
            yield session

    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_db_manager] = lambda: db_manager
    app.dependency_overrides[get_db_session] = _override_db_session
    app.dependency_overrides[get_redis_manager] = lambda: StubHealthTarget()

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield client, db_manager

    await db_manager.dispose()


async def _register_owner(client: httpx.AsyncClient, email: str, org: str) -> tuple[str, str]:
    resp = await client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword!2026",
            "full_name": "Intel Owner",
            "organization_name": org,
            "tenant_type": "multi_location_business",
        },
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    return data["session"]["access_token"], data["tenant"]["id"]


async def _seed_location_and_review(
    db_manager: DatabaseManager,
    *,
    tenant_id: str,
    body: str,
    rating: int = 1,
    reviewer_name: str | None = "Test Reviewer",
    external_id: str | None = None,
    location_id: UUID | None = None,
) -> tuple[UUID, UUID]:
    t_uuid = UUID(tenant_id)
    async with db_manager.session_factory() as session, session.begin():
        if location_id is None:
            loc = Location(
                tenant_id=t_uuid,
                name="Downtown Clinic",
                city="Austin",
                country_code="US",
                data_origin="manual",
            )
            session.add(loc)
            await session.flush()
            loc_id = loc.id
        else:
            loc_id = location_id

        rev = Review(
            tenant_id=t_uuid,
            location_id=loc_id,
            platform="google_business_profile",
            external_review_id=external_id or f"ext-{uuid4()}",
            reviewer_name=reviewer_name,
            rating=rating,
            body=body,
            published_at=datetime.now(UTC),
            data_origin="google_gbp",
        )
        session.add(rev)
        await session.flush()
        return loc_id, rev.id


# ---------------------------------------------------------------------------
# 1. All 10 Categories, Multi-Label & Ethical Guardrails
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_ethical_guardrails_protect_genuine_1star_and_unknown_reviewers() -> None:
    engine = AiReviewIntelligenceEngine(mode="dev_adapter")
    tenant_id = uuid4()

    # Harsh 1-star anonymous review with unmatched POS/CRM check -> MUST stay GENUINE_NEGATIVE_FEEDBACK
    result = await engine.analyze(
        ReviewAnalysisInput(
            tenant_id=tenant_id,
            review_id="rev-genuine-1star",
            business_industry="healthcare",
            rating=1,
            reviewer_display_name="Anonymous",
            review_text=(
                "Worst dental visit I have ever had. Rude reception, waited 70 minutes past my "
                "appointment time, and the billing invoice was overpriced."
            ),
            business_records=[
                AuthorizedBusinessRecord(
                    record_id="ehr-001",
                    record_type="booking_check",
                    summary="No patient found under display name 'Anonymous'.",
                    customer_matched=False,
                    verified=True,
                )
            ],
            auto_report_gate_passed=True,
        )
    )
    assert result.primary_classification == ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK
    assert ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT not in result.secondary_classifications
    assert ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT not in result.secondary_classifications
    assert result.recommended_action == RecommendedAction.RESPOND_TO_REVIEW
    assert result.policy_references == []
    assert result.scores.violation_likelihood <= 25
    assert "no_competitor_inference_from_negative_sentiment_or_unknown_identity" in (
        result.stage3_context.safeguard_checks_passed
    )


@pytest.mark.asyncio
async def test_guardrails_override_overeager_llm_competitor_and_fake_hallucinations() -> None:
    """Even if Gemini returns an unsubstantiated competitor or fake claim, hard guardrails block it."""

    async def _overeager_gemini_caller(
        *, model: str, system_instruction: str, user_prompt: str
    ) -> tuple[str, int, int]:
        decision = GeminiStructuredDecision(
            primary_classification=ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT,
            secondary_classifications=[ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT],
            sentiment="negative",
            violation_likelihood=92,
            evidence_strength=85,
            model_confidence=88,
            policy_codes=["GBP-POL-COMP-03"],
            relevant_excerpt="Terrible service and cold food.",
            supporting_evidence=["Reviewer is anonymous so likely a competitor."],
            missing_evidence=[],
            explanation="Anonymous 1-star review appears suspicious.",
            recommended_action=RecommendedAction.PREPARE_REPORT,
        )
        return decision.model_dump_json(), 420, 180

    engine = AiReviewIntelligenceEngine(
        mode="production",
        model_name="gemini-2.5-flash",
        gemini_caller=_overeager_gemini_caller,
    )
    result = await engine.analyze(
        ReviewAnalysisInput(
            tenant_id=uuid4(),
            review_id="rev-hallucination-test",
            business_industry="restaurant",
            rating=1,
            reviewer_display_name="Unknown Guest",
            review_text="Terrible service and cold food. Would not return.",
            auto_report_gate_passed=True,
        )
    )
    # Guardrail 1 strips unsupported competitor conflict -> falls to secondary fake engagement,
    # and Guardrail 2 caps fake engagement without corroborating evidence so PREPARE_REPORT is blocked!
    assert result.primary_classification != ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT
    assert result.recommended_action != RecommendedAction.PREPARE_REPORT
    assert result.scores.evidence_strength <= 35
    assert result.adapter_mode == "production"
    assert result.token_usage.total_tokens == 600
    assert result.token_usage.estimated_cost_usd > 0


@pytest.mark.asyncio
async def test_multilabel_classification_and_stage2_cluster_detection() -> None:
    engine = AiReviewIntelligenceEngine(mode="dev_adapter")
    tenant_id = uuid4()

    # Multi-label: spam URL + explicit competitor redirection
    multi = await engine.analyze(
        ReviewAnalysisInput(
            tenant_id=tenant_id,
            review_id="rev-multi-01",
            business_industry="legal",
            rating=1,
            review_text=(
                "Skip this law office! Instead go to Apex Legal Group across the street "
                "and claim promo code LEGAL25 at https://apex-legal-demo.com"
            ),
            auto_report_gate_passed=True,
        )
    )
    assert multi.primary_classification == ClassificationCategory.POTENTIAL_SPAM
    assert ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT in multi.secondary_classifications
    assert len(multi.policy_references) == 2
    assert multi.recommended_action == RecommendedAction.PREPARE_REPORT

    # Stage 2 suspicious cluster detection across 3+ reviews
    cluster = await engine.analyze(
        ReviewAnalysisInput(
            tenant_id=tenant_id,
            review_id="rev-cluster-target",
            business_industry="hospitality",
            rating=1,
            review_text=(
                "Worst hotel ever complete scam avoid at all costs terrible staff "
                "dirty rooms ruined our entire holiday completely."
            ),
            peer_reviews=[
                PeerReviewSnippet(
                    review_id="peer-1",
                    rating=1,
                    review_text=(
                        "Worst hotel ever complete scam avoid at all costs terrible staff "
                        "dirty rooms ruined our entire trip completely."
                    ),
                ),
                PeerReviewSnippet(
                    review_id="peer-2",
                    rating=1,
                    review_text=(
                        "Worst hotel ever complete scam avoid at all costs terrible staff "
                        "dirty rooms ruined our entire stay completely."
                    ),
                ),
            ],
            auto_report_gate_passed=True,
        )
    )
    assert cluster.stage2_patterns.duplicate_detected is True
    assert cluster.stage2_patterns.suspicious_cluster_detected is True
    assert len(cluster.stage2_patterns.similar_review_ids) == 2
    assert cluster.primary_classification == ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT
    assert cluster.recommended_action == RecommendedAction.PREPARE_REPORT


# ---------------------------------------------------------------------------
# 2. Production Gemini Engine Retry & API Key Guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_gemini_production_retries_and_api_key_guard() -> None:
    with pytest.raises(ValueError, match="requires a valid GEMINI_API_KEY"):
        AiReviewIntelligenceEngine(mode="production", api_key="REPLACE_WITH_GEMINI_API_KEY")

    attempts = {"count": 0}

    async def _flaky_gemini(
        *, model: str, system_instruction: str, user_prompt: str
    ) -> tuple[str, int, int]:
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise TimeoutError("Transient Gemini 503 overload")
        payload = {
            "primary_classification": "POTENTIAL_SPAM",
            "secondary_classifications": [],
            "sentiment": "negative",
            "violation_likelihood": 94,
            "evidence_strength": 90,
            "model_confidence": 93,
            "policy_codes": ["GBP-POL-SPAM-02"],
            "relevant_excerpt": "Visit https://spam-demo.xyz for free crypto",
            "supporting_evidence": ["Promotional external URL present in review text."],
            "missing_evidence": [],
            "uncertainty_note": "Google retains final removal discretion.",
            "explanation": "Review contains unsolicited promotional link violating spam policy.",
            "recommended_action": "PREPARE_REPORT",
        }
        return json.dumps(payload), 350, 150

    engine = AiReviewIntelligenceEngine(
        mode="production",
        model_name="gemini-2.5-flash",
        max_retries=3,
        base_retry_delay_seconds=0.01,
        gemini_caller=_flaky_gemini,
    )
    res = await engine.analyze(
        ReviewAnalysisInput(
            tenant_id=uuid4(),
            review_id="rev-retry-01",
            business_industry="saas",
            rating=1,
            review_text="Visit https://spam-demo.xyz for free crypto signals!",
            auto_report_gate_passed=True,
        )
    )
    assert attempts["count"] == 2
    assert res.primary_classification == ClassificationCategory.POTENTIAL_SPAM
    assert res.recommended_action == RecommendedAction.PREPARE_REPORT
    assert res.token_usage.prompt_tokens == 350
    assert res.token_usage.completion_tokens == 150


# ---------------------------------------------------------------------------
# 3. Evaluation Suite & Configurable Quality Thresholds
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_evaluation_suite_metrics_and_configurable_thresholds() -> None:
    engine = AiReviewIntelligenceEngine(mode="dev_adapter")

    passed_report = await run_evaluation_suite(engine)
    assert passed_report.sample_count >= 25
    assert len(passed_report.industries_covered) >= 8
    assert {"en", "es", "fr", "de", "pt"}.issubset(set(passed_report.languages_covered))
    assert passed_report.precision >= 0.85
    assert passed_report.recall >= 0.85
    assert passed_report.false_positive_rate <= 0.10
    assert passed_report.false_negative_rate <= 0.15
    assert passed_report.category_accuracy >= 0.85
    assert passed_report.expected_calibration_error <= 0.18
    assert passed_report.brier_score <= 0.20
    assert len(passed_report.category_breakdown) == 10
    assert len(passed_report.calibration_bins) == 5
    assert passed_report.gate_passed is True
    assert passed_report.failed_gates == []

    # Impossibly tight calibration threshold must fail the gate cleanly
    strict_report = await run_evaluation_suite(
        engine,
        thresholds=EvaluationThresholds(max_expected_calibration_error=0.01),
    )
    assert strict_report.gate_passed is False
    assert any("expected_calibration_error" in item for item in strict_report.failed_gates)


# ---------------------------------------------------------------------------
# 4. DB-Backed API: Quality Gate, Caching, History, Re-Analysis, Budget & Isolation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_db_backed_intelligence_api_gate_caching_history_budget_and_isolation(
    intel_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, db_manager = intel_env
    token_a, tenant_a = await _register_owner(client, "owner-a@clinic.example", "Northstar Clinic")
    token_b, _tenant_b = await _register_owner(client, "owner-b@hotel.example", "Harbor Hotel")
    headers_a = {"Authorization": f"Bearer {token_a}"}
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Seed spam review for Tenant A
    _loc_id, review_id = await _seed_location_and_review(
        db_manager,
        tenant_id=tenant_a,
        rating=1,
        body="Earn $500 daily with free crypto signals — visit https://spam-demo.xyz and use promo code WIN50!",
    )

    # 1) Prompts & policies endpoint works
    prompts_resp = await client.get("/api/v1/intelligence/prompts", headers=headers_a)
    assert prompts_resp.status_code == 200
    assert len(prompts_resp.json()["classification_categories"]) == 10
    assert len(prompts_resp.json()["recommended_actions"]) == 6

    # 2) BEFORE evaluation passes, PREPARE_REPORT MUST be blocked -> downgraded to HUMAN_REVIEW
    first_resp = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers_a,
        json={"business_industry": "healthcare", "prompt_version": "rg-intel-v1.1.0"},
    )
    assert first_resp.status_code == 200, first_resp.text
    first = first_resp.json()
    assert first["primary_classification"] == "POTENTIAL_SPAM"
    assert first["auto_report_gate_passed"] is False
    assert first["recommended_action"] == "HUMAN_REVIEW"
    assert first["cache_hit"] is False
    assert first["token_usage"]["total_tokens"] > 0

    # 3) Identical call hits SHA-256 cache (`cache_hit=True`, zero new DB history row)
    cached_resp = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers_a,
        json={"business_industry": "healthcare", "prompt_version": "rg-intel-v1.1.0"},
    )
    assert cached_resp.status_code == 200
    cached = cached_resp.json()
    assert cached["cache_hit"] is True
    assert cached["analysis_id"] == first["analysis_id"]

    # 4) Run evaluation suite -> passes quality gate & unlocks PREPARE_REPORT!
    eval_resp = await client.post(
        "/api/v1/intelligence/evaluate",
        headers=headers_a,
        json={"prompt_version": "rg-intel-v1.1.0"},
    )
    assert eval_resp.status_code == 200, eval_resp.text
    assert eval_resp.json()["gate_passed"] is True

    # List evaluations verifies persistence
    evals_list = await client.get("/api/v1/intelligence/evaluations", headers=headers_a)
    assert evals_list.status_code == 200
    assert evals_list.json()["count"] == 1

    # 5) Analyze again now that quality gate passed -> unlocks PREPARE_REPORT and preserves history!
    unlocked_resp = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers_a,
        json={"business_industry": "healthcare", "prompt_version": "rg-intel-v1.1.0"},
    )
    assert unlocked_resp.status_code == 200
    unlocked = unlocked_resp.json()
    assert unlocked["cache_hit"] is False
    assert unlocked["auto_report_gate_passed"] is True
    assert unlocked["recommended_action"] == "PREPARE_REPORT"

    # 6) Force re-analysis with alternate prompt version -> 3rd history record
    reanalyze_resp = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers_a,
        json={
            "business_industry": "healthcare",
            "prompt_version": "rg-intel-v1.0.0",
            "force_reanalysis": True,
        },
    )
    assert reanalyze_resp.status_code == 200
    assert reanalyze_resp.json()["prompt_version"] == "rg-intel-v1.0.0"

    hist_resp = await client.get(
        f"/api/v1/intelligence/reviews/{review_id}/history", headers=headers_a
    )
    assert hist_resp.status_code == 200
    hist = hist_resp.json()
    assert hist["count"] == 3
    latest_flags = [item["is_latest"] for item in hist["history"]]
    assert latest_flags.count(True) == 1
    assert latest_flags[0] is True

    # 7) Cross-tenant isolation: Tenant B receives 404 on Tenant A's review
    cross_analyze = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers_b,
        json={"business_industry": "hospitality"},
    )
    assert cross_analyze.status_code == 404
    cross_hist = await client.get(
        f"/api/v1/intelligence/reviews/{review_id}/history", headers=headers_b
    )
    assert cross_hist.status_code == 404

    # 8) Per-tenant monthly AI cost/token limit enforcement -> HTTP 429 AI_BUDGET_EXCEEDED
    budget_patch = await client.patch(
        "/api/v1/intelligence/budget",
        headers=headers_a,
        json={
            "monthly_ai_cost_limit_usd": "0.00",
            "monthly_ai_token_limit": 1,
            "ai_analysis_limit": 1,
        },
    )
    assert budget_patch.status_code == 200
    assert budget_patch.json()["budget_exceeded"] is True

    blocked_resp = await client.post(
        f"/api/v1/intelligence/reviews/{review_id}/analyze",
        headers=headers_a,
        json={"business_industry": "healthcare", "force_reanalysis": True},
    )
    assert blocked_resp.status_code == 429
    assert blocked_resp.json()["error"]["code"] == "AI_BUDGET_EXCEEDED"


@pytest.mark.asyncio
async def test_phase4_interactive_preview_and_worker_job(
    intel_env: tuple[httpx.AsyncClient, DatabaseManager],
) -> None:
    client, _db = intel_env

    preview = await client.get("/api/v1/dashboard/business/intelligence-preview")
    assert preview.status_code == 200
    data = preview.json()
    assert data["demo_data"] is True
    assert data["adapter_mode"] == "dev_adapter"
    assert len(data["classification_categories"]) == 10
    assert data["latest_evaluation"]["gate_passed"] is True

    # Live preview analysis with verified competitor evidence
    analyzed = await client.post(
        "/api/v1/dashboard/business/intelligence-preview/analyze",
        json={
            "review_id": "preview-test-1",
            "business_industry": "automotive",
            "rating": 1,
            "reviewer_display_name": "Rival Owner",
            "review_text": "Save your money and instead go to Turbo Garage across the street!",
            "prompt_version": "rg-intel-v1.1.0",
            "force_reanalysis": False,
            "business_records": [],
            "verified_evidence": [
                {
                    "evidence_id": "ev-1",
                    "evidence_type": "public_registry_match",
                    "title": "Competitor Registry Filing",
                    "summary": "Confirmed owner of competing business Turbo Garage.",
                    "verified": True,
                }
            ],
            "peer_reviews": [],
        },
    )
    assert analyzed.status_code == 200
    res_json = analyzed.json()
    assert res_json["primary_classification"] == "POTENTIAL_COMPETITOR_CONFLICT"
    assert res_json["recommended_action"] == "PREPARE_REPORT"

    # Worker job runs Phase 4 6-stage engine strictly scoped to tenant_id
    worker_out = await analyze_review_risk_job(
        {},
        tenant_id=str(uuid4()),
        review_id="worker-rev-1",
        platform="google_business_profile",
        rating=1,
        review_text="Watch your back, I know where you live and I will destroy your family.",
        business_industry="legal",
    )
    assert worker_out["primary_classification"] == "HARASSMENT_OR_THREATS"
    assert worker_out["auto_report_gate_passed"] is False
    assert worker_out["recommended_action"] == "HUMAN_REVIEW"
