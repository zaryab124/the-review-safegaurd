"""Versioned Phase 4 AI Review Intelligence REST APIs (`/api/v1/intelligence/*`)."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any
from uuid import UUID

from ai_intelligence import (
    DEFAULT_PROMPT_VERSION,
    GOOGLE_POLICY_CATALOG,
    POLICY_CATALOG_VERSION,
    PROMPT_REGISTRY,
    AuthorizedBusinessRecord,
    AuthorizedEvidenceInput,
    ClassificationCategory,
    EvaluationThresholds,
    PeerReviewSnippet,
    RecommendedAction,
    ReviewAnalysisInput,
)
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.models import AiEvaluationRun, Subscription
from app.db.session import get_db_session
from app.services import intelligence_service

router = APIRouter(prefix="/intelligence", tags=["AI Review Intelligence"])


class AdHocAnalyzeRequest(BaseModel):
    review_id: str = Field(default="adhoc-review", min_length=1, max_length=120)
    platform: str = "google_business_profile"
    business_industry: str = Field(default="general", min_length=2, max_length=80)
    rating: int = Field(ge=1, le=5)
    review_text: str = Field(min_length=1, max_length=10000)
    reviewer_display_name: str | None = None
    review_date: datetime | None = None
    prompt_version: str = DEFAULT_PROMPT_VERSION
    business_records: list[AuthorizedBusinessRecord] = Field(default_factory=list)
    verified_evidence: list[AuthorizedEvidenceInput] = Field(default_factory=list)
    peer_reviews: list[PeerReviewSnippet] = Field(default_factory=list)


class StoredReviewAnalyzeRequest(BaseModel):
    business_industry: str | None = Field(default=None, max_length=80)
    prompt_version: str = DEFAULT_PROMPT_VERSION
    force_reanalysis: bool = False
    business_records: list[AuthorizedBusinessRecord] = Field(default_factory=list)
    verified_evidence: list[AuthorizedEvidenceInput] = Field(default_factory=list)


class RunEvaluationRequest(BaseModel):
    prompt_version: str = DEFAULT_PROMPT_VERSION
    thresholds: EvaluationThresholds = Field(default_factory=EvaluationThresholds)
    global_scope: bool = False


class UpdateBudgetLimitsRequest(BaseModel):
    monthly_ai_cost_limit_usd: Decimal = Field(ge=Decimal("0.00"), le=Decimal("100000.00"))
    monthly_ai_token_limit: int = Field(ge=0, le=1_000_000_000)
    ai_analysis_limit: int = Field(default=500, ge=1, le=10_000_000)


@router.post(
    "/analyze",
    summary="Run 6-stage AI review analysis on an ad-hoc review payload",
)
async def analyze_adhoc(
    payload: AdHocAnalyzeRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_ANALYZE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    req = ReviewAnalysisInput(
        tenant_id=principal.tenant_id,
        review_id=payload.review_id,
        platform=payload.platform,
        business_industry=payload.business_industry,
        rating=payload.rating,
        review_text=payload.review_text,
        reviewer_display_name=payload.reviewer_display_name,
        review_date=payload.review_date,
        prompt_version=payload.prompt_version,
        business_records=payload.business_records,
        verified_evidence=payload.verified_evidence,
        peer_reviews=payload.peer_reviews,
    )
    result = await intelligence_service.analyze_ad_hoc_review(
        session,
        tenant_id=principal.tenant_id,
        req=req,
        settings=settings,
        actor_user_id=principal.user_id,
    )
    await session.commit()
    return result.model_dump(mode="json")


@router.post(
    "/reviews/{review_id}/analyze",
    summary="Analyze a stored tenant review with caching, history, peer clustering & budget limits",
)
async def analyze_stored_review(
    review_id: UUID,
    payload: StoredReviewAnalyzeRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_ANALYZE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    result, analysis_id = await intelligence_service.analyze_stored_review(
        session,
        tenant_id=principal.tenant_id,
        review_id=review_id,
        settings=settings,
        actor_user_id=principal.user_id,
        business_industry=payload.business_industry,
        prompt_version=payload.prompt_version,
        business_records=payload.business_records,
        extra_verified_evidence=payload.verified_evidence,
        force_reanalysis=payload.force_reanalysis,
    )
    await session.commit()
    return {
        "analysis_id": str(analysis_id),
        **result.model_dump(mode="json"),
    }


@router.get(
    "/reviews/{review_id}/history",
    summary="Retrieve full versioned AI analysis history for a stored tenant review",
)
async def get_review_analysis_history(
    review_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    items = await intelligence_service.list_review_analysis_history(
        session, tenant_id=principal.tenant_id, review_id=review_id
    )
    return {
        "review_id": str(review_id),
        "count": len(items),
        "history": items,
    }


@router.get(
    "/prompts",
    summary="List versioned prompt templates, 10 classification categories, and Google policy catalog",
)
async def list_prompts_and_policies(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    return {
        "tenant_id": str(principal.tenant_id),
        "default_prompt_version": DEFAULT_PROMPT_VERSION,
        "policy_catalog_version": POLICY_CATALOG_VERSION,
        "ai_provider_mode": settings.ai_provider_mode,
        "configured_model": settings.gemini_model,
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
    }


@router.get(
    "/budget",
    summary="Retrieve tenant monthly AI cost, token & analysis limits alongside quality gate state",
)
async def get_budget_and_gate(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    prompt_version: Annotated[str, Query()] = DEFAULT_PROMPT_VERSION,
) -> dict[str, Any]:
    budget = await intelligence_service.get_tenant_ai_budget(
        session, tenant_id=principal.tenant_id
    )
    gate_passed, latest_run = await intelligence_service.get_auto_report_gate_status(
        session, tenant_id=principal.tenant_id, prompt_version=prompt_version
    )
    return {
        "budget": budget,
        "auto_report_gate": {
            "prompt_version": prompt_version,
            "gate_passed": gate_passed,
            "latest_evaluation_id": str(latest_run.id) if latest_run else None,
            "evaluated_at": latest_run.evaluated_at.isoformat() if latest_run else None,
            "failed_gates": latest_run.failed_gates if latest_run else ["not_yet_evaluated"],
        },
    }


@router.patch(
    "/budget",
    summary="Configure monthly AI cost, token, and analysis limits for the current tenant",
)
async def update_budget_limits(
    payload: UpdateBudgetLimitsRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        sub = Subscription(
            tenant_id=principal.tenant_id,
            monthly_ai_cost_limit_usd=payload.monthly_ai_cost_limit_usd,
            monthly_ai_token_limit=payload.monthly_ai_token_limit,
            ai_analysis_limit=payload.ai_analysis_limit,
        )
        session.add(sub)
    else:
        sub.monthly_ai_cost_limit_usd = payload.monthly_ai_cost_limit_usd
        sub.monthly_ai_token_limit = payload.monthly_ai_token_limit
        sub.ai_analysis_limit = payload.ai_analysis_limit
    await session.commit()
    return await intelligence_service.get_tenant_ai_budget(
        session, tenant_id=principal.tenant_id
    )


@router.post(
    "/evaluate",
    summary="Run labeled multi-industry, multi-language evaluation suite and update quality gate",
)
async def run_evaluation(
    payload: RunEvaluationRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_ANALYZE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    eval_tenant_id = None if (payload.global_scope and principal.is_super_admin) else principal.tenant_id
    report, run_id = await intelligence_service.run_and_persist_evaluation(
        session,
        tenant_id=eval_tenant_id,
        settings=settings,
        actor_user_id=principal.user_id,
        prompt_version=payload.prompt_version,
        thresholds=payload.thresholds,
    )
    await session.commit()
    return {
        "evaluation_run_id": str(run_id),
        **report.model_dump(mode="json"),
    }


@router.get(
    "/evaluations",
    summary="List recent AI evaluation runs and quality gate outcomes",
)
async def list_evaluations(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(AiEvaluationRun)
            .where(
                or_(
                    AiEvaluationRun.tenant_id == principal.tenant_id,
                    AiEvaluationRun.tenant_id.is_(None),
                )
            )
            .order_by(AiEvaluationRun.evaluated_at.desc())
            .limit(limit)
        )
    ).scalars().all()
    return {
        "count": len(rows),
        "evaluations": [
            {
                "evaluation_run_id": str(r.id),
                "prompt_version": r.prompt_version,
                "policy_catalog_version": r.policy_catalog_version,
                "model_name": r.model_name,
                "adapter_mode": r.adapter_mode,
                "dataset_version": r.dataset_version,
                "sample_count": r.sample_count,
                "precision": float(r.precision),
                "recall": float(r.recall),
                "f1_score": float(r.f1_score),
                "false_positive_rate": float(r.false_positive_rate),
                "false_negative_rate": float(r.false_negative_rate),
                "category_accuracy": float(r.category_accuracy),
                "expected_calibration_error": float(r.expected_calibration_error),
                "brier_score": float(r.brier_score),
                "thresholds": r.thresholds_json,
                "category_breakdown": r.category_breakdown_json,
                "calibration_bins": r.calibration_bins_json,
                "gate_passed": r.gate_passed,
                "failed_gates": r.failed_gates,
                "evaluated_at": r.evaluated_at.isoformat(),
            }
            for r in rows
        ],
    }
