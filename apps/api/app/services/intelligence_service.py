"""Phase 4 DB-backed AI Review Intelligence Service.

Provides:
- Deterministic result caching keyed by `(tenant_id, review_id, input_fingerprint, prompt_version)`
- Full versioned analysis history (`is_latest` tracking + `force_reanalysis`)
- Per-tenant monthly AI cost, token, and analysis count limits (HTTP 429 `AI_BUDGET_EXCEEDED`)
- Evaluation quality gate enforcement blocking automatic `PREPARE_REPORT` until thresholds pass
- Automatic same-location peer review loading (Stage 2) & verified DB evidence loading (Stage 3)
"""
from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from ai_intelligence import (
    DEFAULT_PROMPT_VERSION,
    AiReviewIntelligenceEngine,
    AssessmentScores,
    AuthorizedBusinessRecord,
    AuthorizedEvidenceInput,
    ClassificationCategory,
    EvaluationReport,
    EvaluationThresholds,
    EvidenceProvenanceItem,
    PeerReviewSnippet,
    PolicyReferenceMatch,
    RecommendedAction,
    ReviewAnalysisInput,
    ReviewIntelligenceResult,
    Stage1LanguageAnalysis,
    Stage2PatternAnalysis,
    Stage3ContextualAnalysis,
    TokenUsageMetrics,
    compute_analysis_fingerprint,
    get_prompt_template,
    run_evaluation_suite,
)
from fastapi import status
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, ResourceNotFoundError
from app.db.models import (
    AiEvaluationRun,
    AuditLog,
    Client,
    Evidence,
    Review,
    ReviewAnalysis,
    Subscription,
    UsageRecord,
)

DEFAULT_MONTHLY_COST_LIMIT_USD = Decimal("50.00")
DEFAULT_MONTHLY_TOKEN_LIMIT = 2_000_000
DEFAULT_MONTHLY_ANALYSIS_LIMIT = 500


def build_intelligence_engine(settings: Settings) -> AiReviewIntelligenceEngine:
    return AiReviewIntelligenceEngine(
        mode=settings.ai_provider_mode,
        api_key=settings.gemini_api_key,
        model_name=settings.gemini_model,
    )


def _current_month_window(now: datetime | None = None) -> tuple[datetime, datetime]:
    ref = now or datetime.now(UTC)
    start = ref.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if start.month == 12:
        end = start.replace(year=start.year + 1, month=1)
    else:
        end = start.replace(month=start.month + 1)
    return start, end


def _severity_from_scores(violation_likelihood: int, primary: ClassificationCategory) -> str:
    if primary in {
        ClassificationCategory.HARASSMENT_OR_THREATS,
        ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT,
    }:
        return "critical"
    if violation_likelihood >= 80:
        return "high"
    if violation_likelihood >= 50:
        return "medium"
    return "low"


async def get_tenant_ai_budget(
    session: AsyncSession,
    *,
    tenant_id: UUID,
) -> dict[str, Any]:
    period_start, period_end = _current_month_window()

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()

    cost_limit_usd = (
        Decimal(sub.monthly_ai_cost_limit_usd)
        if sub is not None
        else DEFAULT_MONTHLY_COST_LIMIT_USD
    )
    token_limit = (
        int(sub.monthly_ai_token_limit) if sub is not None else DEFAULT_MONTHLY_TOKEN_LIMIT
    )
    analysis_limit = (
        int(sub.ai_analysis_limit) if sub is not None else DEFAULT_MONTHLY_ANALYSIS_LIMIT
    )

    rows = (
        await session.execute(
            select(UsageRecord.metric_name, func.coalesce(func.sum(UsageRecord.quantity), 0))
            .where(
                UsageRecord.tenant_id == tenant_id,
                UsageRecord.period_start >= period_start,
                UsageRecord.metric_name.in_(
                    ("ai_tokens", "ai_cost_microusd", "ai_analysis_count")
                ),
            )
            .group_by(UsageRecord.metric_name)
        )
    ).all()
    totals = {name: int(qty) for name, qty in rows}

    used_tokens = totals.get("ai_tokens", 0)
    used_microusd = totals.get("ai_cost_microusd", 0)
    used_cost_usd = (Decimal(used_microusd) / Decimal(1_000_000)).quantize(Decimal("0.000001"))
    used_analyses = totals.get("ai_analysis_count", 0)

    budget_exceeded = (
        used_cost_usd >= cost_limit_usd
        or used_tokens >= token_limit
        or used_analyses >= analysis_limit
    )

    return {
        "tenant_id": str(tenant_id),
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "monthly_ai_cost_limit_usd": float(cost_limit_usd),
        "monthly_ai_token_limit": token_limit,
        "monthly_ai_analysis_limit": analysis_limit,
        "used_cost_usd": float(used_cost_usd),
        "used_tokens": used_tokens,
        "used_analyses": used_analyses,
        "remaining_cost_usd": float(max(Decimal("0.000000"), cost_limit_usd - used_cost_usd)),
        "remaining_tokens": max(0, token_limit - used_tokens),
        "remaining_analyses": max(0, analysis_limit - used_analyses),
        "budget_exceeded": budget_exceeded,
    }


async def assert_tenant_ai_budget(
    session: AsyncSession,
    *,
    tenant_id: UUID,
) -> dict[str, Any]:
    budget = await get_tenant_ai_budget(session, tenant_id=tenant_id)
    if budget["budget_exceeded"]:
        raise AppError(
            code="AI_BUDGET_EXCEEDED",
            message=(
                "Tenant monthly AI cost, token, or analysis limit has been reached. "
                "Increase the tenant subscription limit or wait for the next billing period."
            ),
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            details=budget,
        )
    return budget


async def record_ai_usage(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    token_usage: TokenUsageMetrics,
    review_id: str,
    prompt_version: str,
    model_name: str,
) -> None:
    period_start, period_end = _current_month_window()
    microusd = (
        max(1, round(token_usage.estimated_cost_usd * 1_000_000))
        if token_usage.total_tokens > 0
        else 0
    )
    meta = {
        "review_id": review_id,
        "prompt_version": prompt_version,
        "model_name": model_name,
        "prompt_tokens": token_usage.prompt_tokens,
        "completion_tokens": token_usage.completion_tokens,
    }
    session.add_all(
        [
            UsageRecord(
                tenant_id=tenant_id,
                metric_name="ai_tokens",
                quantity=token_usage.total_tokens,
                unit="tokens",
                period_start=period_start,
                period_end=period_end,
                metadata_json=meta,
            ),
            UsageRecord(
                tenant_id=tenant_id,
                metric_name="ai_cost_microusd",
                quantity=microusd,
                unit="microusd",
                period_start=period_start,
                period_end=period_end,
                metadata_json=meta,
            ),
            UsageRecord(
                tenant_id=tenant_id,
                metric_name="ai_analysis_count",
                quantity=1,
                unit="count",
                period_start=period_start,
                period_end=period_end,
                metadata_json=meta,
            ),
        ]
    )


async def get_auto_report_gate_status(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> tuple[bool, AiEvaluationRun | None]:
    """Return whether the latest evaluation run for this prompt_version passed quality thresholds."""
    latest_run = (
        await session.execute(
            select(AiEvaluationRun)
            .where(
                AiEvaluationRun.prompt_version == prompt_version,
                or_(
                    AiEvaluationRun.tenant_id == tenant_id,
                    AiEvaluationRun.tenant_id.is_(None),
                ),
            )
            .order_by(AiEvaluationRun.evaluated_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if latest_run is None:
        return False, None
    return bool(latest_run.gate_passed), latest_run


def serialize_analysis_row(row: ReviewAnalysis, *, cache_hit: bool = False) -> ReviewIntelligenceResult:
    stages = row.stage_outputs or {}
    stage1 = Stage1LanguageAnalysis.model_validate(
        stages.get(
            "stage1_language",
            {
                "detected_language": "en",
                "sentiment": row.sentiment,
                "review_intent": "historical_record",
                "offensive_or_threatening_detected": False,
                "offensive_markers": [],
                "extracted_claims": [],
            },
        )
    )
    stage2 = Stage2PatternAnalysis.model_validate(
        stages.get("stage2_patterns", {})
    )
    stage3 = Stage3ContextualAnalysis.model_validate(
        stages.get(
            "stage3_context",
            {"business_industry": "general"},
        )
    )

    return ReviewIntelligenceResult(
        review_id=str(row.review_id),
        tenant_id=row.tenant_id,
        primary_classification=ClassificationCategory(row.primary_category),
        secondary_classifications=[
            ClassificationCategory(c) for c in (row.secondary_categories or [])
        ],
        sentiment=row.sentiment,  # type: ignore[arg-type]
        scores=AssessmentScores(
            violation_likelihood=row.violation_likelihood,
            evidence_strength=row.evidence_strength,
            model_confidence=row.model_confidence,
        ),
        policy_references=[
            PolicyReferenceMatch.model_validate(ref) for ref in (row.policy_references or [])
        ],
        supporting_evidence=list(row.supporting_evidence or []),
        evidence_provenance=[
            EvidenceProvenanceItem.model_validate(ev) for ev in (row.evidence_provenance or [])
        ],
        missing_evidence=list(row.missing_evidence or []),
        explanation=row.summary,
        recommended_action=RecommendedAction(row.recommended_action),
        stage1_language=stage1,
        stage2_patterns=stage2,
        stage3_context=stage3,
        prompt_version=row.prompt_version,
        policy_catalog_version=row.policy_catalog_version,
        model_name=row.model_name,
        adapter_mode=row.adapter_mode,  # type: ignore[arg-type]
        token_usage=TokenUsageMetrics(
            prompt_tokens=row.prompt_tokens,
            completion_tokens=row.completion_tokens,
            total_tokens=row.total_tokens,
            estimated_cost_usd=float(row.estimated_cost_usd),
        ),
        cache_hit=cache_hit,
        auto_report_gate_passed=row.auto_report_gate_passed,
        input_fingerprint=row.input_fingerprint,
        analyzed_at=row.analyzed_at,
    )


async def analyze_stored_review(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
    settings: Settings,
    actor_user_id: UUID | None = None,
    business_industry: str | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    business_records: list[AuthorizedBusinessRecord] | None = None,
    extra_verified_evidence: list[AuthorizedEvidenceInput] | None = None,
    force_reanalysis: bool = False,
    engine_override: AiReviewIntelligenceEngine | None = None,
) -> tuple[ReviewIntelligenceResult, UUID]:
    """Analyze a persisted tenant review with caching, peer cluster comparison, history & budget."""
    # Validate prompt version upfront
    get_prompt_template(prompt_version)

    review = (
        await session.execute(
            select(Review).where(Review.id == review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Review", str(review_id))

    resolved_industry = business_industry
    if not resolved_industry and review.client_id is not None:
        client = (
            await session.execute(
                select(Client).where(
                    Client.id == review.client_id, Client.tenant_id == tenant_id
                )
            )
        ).scalar_one_or_none()
        if client and client.industry:
            resolved_industry = client.industry
    resolved_industry = resolved_industry or "general"

    # Load same-location peer reviews for Stage 2 pattern/cluster detection
    peer_rows = (
        await session.execute(
            select(Review)
            .where(
                Review.tenant_id == tenant_id,
                Review.location_id == review.location_id,
                Review.id != review.id,
            )
            .order_by(Review.published_at.desc())
            .limit(40)
        )
    ).scalars().all()
    peer_snippets = [
        PeerReviewSnippet(
            review_id=str(p.id),
            rating=p.rating,
            review_text=p.body or "",
            published_at=p.published_at,
        )
        for p in peer_rows
        if (p.body or "").strip()
    ]

    # Load verified DB evidence attached to this review
    db_evidence_rows = (
        await session.execute(
            select(Evidence).where(
                Evidence.tenant_id == tenant_id,
                Evidence.review_id == review.id,
                Evidence.verification_status == "verified",
            )
        )
    ).scalars().all()
    verified_evidence: list[AuthorizedEvidenceInput] = [
        AuthorizedEvidenceInput(
            evidence_id=str(ev.id),
            evidence_type=ev.evidence_type,
            title=ev.title,
            summary=ev.summary,
            verified=True,
        )
        for ev in db_evidence_rows
    ]
    if extra_verified_evidence:
        verified_evidence.extend(extra_verified_evidence)

    gate_passed, _ = await get_auto_report_gate_status(
        session, tenant_id=tenant_id, prompt_version=prompt_version
    )

    req = ReviewAnalysisInput(
        tenant_id=tenant_id,
        review_id=str(review.id),
        platform=review.platform,
        business_industry=resolved_industry,
        rating=review.rating,
        review_text=(review.body or "(No review text supplied)"),
        reviewer_display_name=review.reviewer_name,
        review_date=review.published_at,
        business_records=business_records or [],
        verified_evidence=verified_evidence,
        peer_reviews=peer_snippets,
        prompt_version=prompt_version,
        auto_report_gate_passed=gate_passed,
    )
    fingerprint = compute_analysis_fingerprint(req)

    # Check deterministic cache when not forcing re-analysis
    if not force_reanalysis:
        cached = (
            await session.execute(
                select(ReviewAnalysis)
                .where(
                    ReviewAnalysis.tenant_id == tenant_id,
                    ReviewAnalysis.review_id == review.id,
                    ReviewAnalysis.input_fingerprint == fingerprint,
                    ReviewAnalysis.prompt_version == prompt_version,
                    ReviewAnalysis.auto_report_gate_passed.is_(gate_passed),
                )
                .order_by(ReviewAnalysis.analyzed_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if cached is not None:
            return serialize_analysis_row(cached, cache_hit=True), cached.id

    # Enforce per-tenant monthly AI cost/token/analysis limit before calling model
    await assert_tenant_ai_budget(session, tenant_id=tenant_id)

    engine = engine_override or build_intelligence_engine(settings)
    result = await engine.analyze(req)

    # Mark previous versions non-latest while preserving full history
    await session.execute(
        update(ReviewAnalysis)
        .where(
            ReviewAnalysis.tenant_id == tenant_id,
            ReviewAnalysis.review_id == review.id,
            ReviewAnalysis.is_latest.is_(True),
        )
        .values(is_latest=False)
    )

    row = ReviewAnalysis(
        tenant_id=tenant_id,
        review_id=review.id,
        model_name=result.model_name,
        adapter_mode=result.adapter_mode,
        prompt_version=result.prompt_version,
        policy_catalog_version=result.policy_catalog_version,
        sentiment=result.sentiment,
        suspicion_score=Decimal(result.scores.violation_likelihood) / Decimal(100),
        confidence_score=Decimal(result.scores.model_confidence) / Decimal(100),
        violation_likelihood=result.scores.violation_likelihood,
        evidence_strength=result.scores.evidence_strength,
        model_confidence=result.scores.model_confidence,
        severity=_severity_from_scores(
            result.scores.violation_likelihood, result.primary_classification
        ),
        primary_category=result.primary_classification.value,
        secondary_categories=[c.value for c in result.secondary_classifications],
        recommended_action=result.recommended_action.value,
        summary=result.explanation,
        signals=result.supporting_evidence,
        recommended_next_steps=[result.recommended_action.value],
        policy_references=[ref.model_dump(mode="json") for ref in result.policy_references],
        supporting_evidence=result.supporting_evidence,
        evidence_provenance=[
            ev.model_dump(mode="json") for ev in result.evidence_provenance
        ],
        missing_evidence=result.missing_evidence,
        stage_outputs={
            "stage1_language": result.stage1_language.model_dump(mode="json"),
            "stage2_patterns": result.stage2_patterns.model_dump(mode="json"),
            "stage3_context": result.stage3_context.model_dump(mode="json"),
        },
        input_fingerprint=result.input_fingerprint,
        prompt_tokens=result.token_usage.prompt_tokens,
        completion_tokens=result.token_usage.completion_tokens,
        total_tokens=result.token_usage.total_tokens,
        estimated_cost_usd=Decimal(str(result.token_usage.estimated_cost_usd)),
        is_latest=True,
        auto_report_gate_passed=result.auto_report_gate_passed,
        analyzed_at=result.analyzed_at,
    )
    session.add(row)
    await session.flush()

    # Keep review sentiment synced (respecting ck_reviews_sentiment_valid)
    review.sentiment = "neutral" if result.sentiment == "mixed" else result.sentiment
    review.language_code = result.stage1_language.detected_language

    await record_ai_usage(
        session,
        tenant_id=tenant_id,
        token_usage=result.token_usage,
        review_id=str(review.id),
        prompt_version=result.prompt_version,
        model_name=result.model_name,
    )

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="ai.review.analyzed",
            resource_type="review",
            resource_id=str(review.id),
            outcome="success",
            details={
                "analysis_id": str(row.id),
                "primary_classification": result.primary_classification.value,
                "recommended_action": result.recommended_action.value,
                "prompt_version": result.prompt_version,
                "force_reanalysis": force_reanalysis,
                "total_tokens": result.token_usage.total_tokens,
                "auto_report_gate_passed": result.auto_report_gate_passed,
            },
        )
    )
    await session.flush()
    return result, row.id


async def analyze_ad_hoc_review(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    req: ReviewAnalysisInput,
    settings: Settings,
    actor_user_id: UUID | None = None,
    engine_override: AiReviewIntelligenceEngine | None = None,
) -> ReviewIntelligenceResult:
    """Analyze an ad-hoc review payload while respecting budget, quality gate & usage tracking."""
    get_prompt_template(req.prompt_version)
    await assert_tenant_ai_budget(session, tenant_id=tenant_id)
    gate_passed, _ = await get_auto_report_gate_status(
        session, tenant_id=tenant_id, prompt_version=req.prompt_version
    )
    bounded_req = req.model_copy(
        update={"tenant_id": tenant_id, "auto_report_gate_passed": gate_passed}
    )
    engine = engine_override or build_intelligence_engine(settings)
    result = await engine.analyze(bounded_req)

    await record_ai_usage(
        session,
        tenant_id=tenant_id,
        token_usage=result.token_usage,
        review_id=result.review_id,
        prompt_version=result.prompt_version,
        model_name=result.model_name,
    )
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="ai.review.analyzed_adhoc",
            resource_type="review",
            resource_id=result.review_id,
            outcome="success",
            details={
                "primary_classification": result.primary_classification.value,
                "recommended_action": result.recommended_action.value,
                "prompt_version": result.prompt_version,
                "total_tokens": result.token_usage.total_tokens,
            },
        )
    )
    await session.flush()
    return result


async def list_review_analysis_history(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    review_id: UUID,
) -> list[dict[str, Any]]:
    review = (
        await session.execute(
            select(Review.id).where(Review.id == review_id, Review.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if review is None:
        raise ResourceNotFoundError("Review", str(review_id))

    rows = (
        await session.execute(
            select(ReviewAnalysis)
            .where(
                ReviewAnalysis.tenant_id == tenant_id,
                ReviewAnalysis.review_id == review_id,
            )
            .order_by(ReviewAnalysis.analyzed_at.desc())
        )
    ).scalars().all()

    return [
        {
            "analysis_id": str(row.id),
            "is_latest": row.is_latest,
            "result": serialize_analysis_row(row, cache_hit=False).model_dump(mode="json"),
        }
        for row in rows
    ]


async def run_and_persist_evaluation(
    session: AsyncSession,
    *,
    tenant_id: UUID | None,
    settings: Settings,
    actor_user_id: UUID | None = None,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    thresholds: EvaluationThresholds | None = None,
    engine_override: AiReviewIntelligenceEngine | None = None,
) -> tuple[EvaluationReport, UUID]:
    prompt_tmpl = get_prompt_template(prompt_version)
    engine = engine_override or build_intelligence_engine(settings)
    report = await run_evaluation_suite(
        engine,
        thresholds=thresholds,
        prompt_version=prompt_tmpl.version,
    )

    run_row = AiEvaluationRun(
        tenant_id=tenant_id,
        triggered_by_user_id=actor_user_id,
        prompt_version=report.prompt_version,
        policy_catalog_version=prompt_tmpl.policy_catalog_version,
        model_name=report.model_name,
        adapter_mode=report.adapter_mode,
        dataset_version=report.dataset_version,
        sample_count=report.sample_count,
        precision=Decimal(str(report.precision)),
        recall=Decimal(str(report.recall)),
        f1_score=Decimal(str(report.f1_score)),
        false_positive_rate=Decimal(str(report.false_positive_rate)),
        false_negative_rate=Decimal(str(report.false_negative_rate)),
        category_accuracy=Decimal(str(report.category_accuracy)),
        expected_calibration_error=Decimal(str(report.expected_calibration_error)),
        brier_score=Decimal(str(report.brier_score)),
        thresholds_json=report.thresholds.model_dump(mode="json"),
        category_breakdown_json=[c.model_dump(mode="json") for c in report.category_breakdown],
        calibration_bins_json=[b.model_dump(mode="json") for b in report.calibration_bins],
        gate_passed=report.gate_passed,
        failed_gates=report.failed_gates,
        evaluated_at=report.evaluated_at,
    )
    session.add(run_row)
    await session.flush()

    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action="ai.evaluation.executed",
            resource_type="ai_evaluation_run",
            resource_id=str(run_row.id),
            outcome="success",
            details={
                "prompt_version": report.prompt_version,
                "dataset_version": report.dataset_version,
                "gate_passed": report.gate_passed,
                "precision": report.precision,
                "recall": report.recall,
                "category_accuracy": report.category_accuracy,
            },
        )
    )
    await session.flush()
    return report, run_row.id
