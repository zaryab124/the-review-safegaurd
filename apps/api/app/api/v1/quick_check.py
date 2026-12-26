"""Simplified 1-Click Review Checker, Google Appeal Builder & Case Tracker (`/api/v1/quick-check`).

Designed for non-technical business owners and staff:
- Accepts a pasted Google Review / Maps link, star rating (1-5), and review text
- Automatically finds or creates the workspace's default location (zero manual setup)
- Runs the full 6-stage AI Intelligence Engine (ethical guardrails intact)
- Generates BOTH a ready-to-copy Google Removal Appeal letter (backed by a real DB Report)
  AND a ready-to-copy polite Customer Reply (backed by a real DB ReviewResponse)
- Never scrapes Google Maps or fakes Google submissions; provides the official Google
  Review Removal & Appeal workflow link and tracks human-confirmed status updates.
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import unquote_plus, urlparse
from uuid import UUID, uuid4

from ai_intelligence import (
    VIOLATION_CATEGORIES,
    AuthorizedBusinessRecord,
    ClassificationCategory,
    ResponseLength,
    ResponseTone,
)
from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field, field_validator
from reporting import ReportWorkflowState
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError, AuthorizationError, ResourceNotFoundError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.base import utcnow
from app.db.models import Location, Report, Review, ReviewAnalysis, ReviewResponse, Tenant
from app.db.session import get_db_session
from app.services import intelligence_service, reporting_service, response_studio_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/quick-check", tags=["Simple Review Checker & Appeal"])

OFFICIAL_GOOGLE_REMOVAL_URL = "https://support.google.com/business/workflow/9945796"

_MAPS_PLACE_RE = re.compile(r"/maps/place/([^/@?#]+)", re.IGNORECASE)

_PLAIN_ENGLISH_CATEGORY: dict[str, tuple[str, str]] = {
    ClassificationCategory.POTENTIAL_SPAM.value: (
        "Spam or Promotional Content",
        "This review appears to include spam, promotional links, or advertising, which violates Google's Spam & Fake Content policy.",
    ),
    ClassificationCategory.POTENTIAL_FAKE_ENGAGEMENT.value: (
        "Suspected Fake or Coordinated Review",
        "This review shows strong signs of fake engagement or someone who never visited your business, which violates Google's Fake Engagement policy.",
    ),
    ClassificationCategory.POTENTIAL_COMPETITOR_CONFLICT.value: (
        "Competitor Promotion or Conflict",
        "This review promotes a competitor or suggests a conflict of interest, which violates Google's Conflict of Interest policy.",
    ),
    ClassificationCategory.POTENTIAL_CONFLICT_OF_INTEREST.value: (
        "Conflict of Interest",
        "This review suggests an insider, ex-employee, or biased conflict of interest, which violates Google's Conflict of Interest policy.",
    ),
    ClassificationCategory.HARASSMENT_OR_THREATS.value: (
        "Harassment or Threats",
        "This review contains personal threats, intimidation, or harassment, which violates Google's Harassment policy.",
    ),
    ClassificationCategory.HATE_OR_DISCRIMINATORY_CONTENT.value: (
        "Hate Speech or Discrimination",
        "This review includes hateful or discriminatory language, which violates Google's Hate Speech policy.",
    ),
    ClassificationCategory.UNSUPPORTED_FACTUAL_ALLEGATION.value: (
        "Serious Unsupported Accusation",
        "This review makes serious legal or criminal accusations without supporting facts, which may violate Google's Misrepresentation / Defamation rules.",
    ),
    ClassificationCategory.GENUINE_NEGATIVE_FEEDBACK.value: (
        "Real Customer Complaint",
        "This looks like an unhappy customer sharing their opinion. Google usually does not remove genuine negative reviews — even 1-star ones — so posting a calm, helpful public reply is the strongest way to protect your reputation.",
    ),
    ClassificationCategory.GENUINE_POSITIVE_FEEDBACK.value: (
        "Happy Customer Review",
        "This is positive customer feedback! Thanking them politely helps build trust with future customers.",
    ),
    ClassificationCategory.UNCERTAIN.value: (
        "Needs a Closer Look",
        "The review is short or unclear. If you believe this person was never a real customer, gather a quick screenshot from your bookings/receipts before appealing to Google.",
    ),
}


def extract_business_name_from_google_url(url: str | None) -> str | None:
    """Safely parse optional business name hint from standard Google Maps place URLs (zero scraping)."""
    if not url:
        return None
    match = _MAPS_PLACE_RE.search(url)
    if not match:
        return None
    cleaned = unquote_plus(match.group(1)).replace("+", " ").strip()
    if 2 <= len(cleaned) <= 120:
        return cleaned
    return None


def _build_plain_appeal_letter(
    *,
    business_name: str,
    google_review_url: str | None,
    reviewer_name: str,
    rating: int,
    review_text: str,
    policy_name: str,
    explanation: str,
    not_a_customer_note: bool,
) -> str:
    lines = [
        f"Subject: Request to Remove Policy-Violating {rating}-Star Google Review — {business_name}",
        "",
        "Hello Google Business Profile Support Team,",
        "",
        f"I am requesting a policy review and removal of a {rating}-star review posted on our Google Business Profile ({business_name}) by \"{reviewer_name}\".",
    ]
    if google_review_url:
        lines.append(f"Review Link: {google_review_url}")
    lines.extend(
        [
            "",
            f"Google Policy Violated: {policy_name}",
            f"Why This Review Violates Policy: {explanation}",
        ]
    )
    if not_a_customer_note:
        lines.append(
            "Additional Factual Note: We checked our customer records and found no visit, order, or appointment matching this reviewer."
        )
    snippet = review_text.strip()
    if len(snippet) > 400:
        snippet = snippet[:397] + "..."
    lines.extend(
        [
            "",
            f"Exact Review Text: \"{snippet}\"",
            "",
            "Please review this submission against Google's Maps user-contributed content policies and remove the review if confirmed in violation.",
            "",
            "Thank you for your help,",
            f"{business_name} Management",
        ]
    )
    return "\n".join(lines)


def _compute_simple_verdict(
    *,
    primary: ClassificationCategory,
    violation_likelihood: int,
    rating: int,
    not_a_customer: bool,
) -> tuple[Literal["strong_removal_case", "needs_proof", "reply_recommended", "positive_review"], str, str]:
    is_violation = primary in VIOLATION_CATEGORIES
    if is_violation and violation_likelihood >= 60:
        return (
            "strong_removal_case",
            "Strong Case to Appeal & Remove on Google",
            "This review shows clear signs of breaking Google's rules. Copy the appeal letter below and submit it through Google's official removal tool.",
        )
    if is_violation or (not_a_customer and rating <= 2):
        return (
            "needs_proof",
            "Possible Removal — Attach Quick Proof Before Appealing",
            "Google is more likely to remove this review if you attach a quick screenshot (for example, showing no booking or receipt for this person).",
        )
    if rating >= 4 or primary == ClassificationCategory.GENUINE_POSITIVE_FEEDBACK:
        return (
            "positive_review",
            "Great Review — Thank Your Customer",
            "This is positive feedback. Copy the polite thank-you reply below and post it on Google.",
        )
    return (
        "reply_recommended",
        "Real Customer Complaint — Reply Politely Instead of Appealing",
        "Google rarely removes a genuine customer's opinion, even when it is 1 star. Post the calm, professional reply below to show future customers you care.",
    )


class QuickCheckRequest(BaseModel):
    google_review_url: str | None = Field(default=None, max_length=2000)
    business_name: str | None = Field(default=None, max_length=140)
    reviewer_name: str | None = Field(default=None, max_length=120)
    rating: int = Field(default=1, ge=1, le=5)
    review_text: str = Field(min_length=2, max_length=10_000)
    was_real_customer: Literal["unknown", "yes", "no"] = "unknown"

    @field_validator("google_review_url")
    @classmethod
    def _validate_url_scheme(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        if not trimmed:
            return None
        parsed = urlparse(trimmed)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Please paste a valid web link starting with https://")
        return trimmed


class QuickCaseStatusUpdate(BaseModel):
    simple_status: Literal["submitted", "removed", "not_removed", "appealed"]
    note: str | None = Field(default=None, max_length=500)


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="One-click review analysis, Google removal appeal letter & polite customer reply",
)
async def run_quick_check(
    payload: QuickCheckRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_TRIAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one_or_none()
    tenant_name = tenant.name if tenant else "My Business"

    detected_business = (
        (payload.business_name or "").strip()
        or extract_business_name_from_google_url(payload.google_review_url)
        or tenant_name
    )

    # 1. Auto-find or auto-create a default Location so non-technical users NEVER hit a setup wall
    location = (
        await session.execute(
            select(Location)
            .where(Location.tenant_id == principal.tenant_id, Location.is_active.is_(True))
            .order_by(Location.created_at.asc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if location is None:
        location = Location(
            tenant_id=principal.tenant_id,
            name=detected_business,
            data_origin="manual",
            timezone="UTC",
            is_active=True,
        )
        session.add(location)
        await session.flush()

    # 2. Save the real review + pasted Google link
    now = utcnow()
    reviewer_label = (payload.reviewer_name or "").strip() or "Google Reviewer"
    sentiment = (
        "positive"
        if payload.rating >= 4
        else "negative"
        if payload.rating <= 2
        else "neutral"
    )
    review = Review(
        tenant_id=principal.tenant_id,
        location_id=location.id,
        platform="google_business_profile",
        external_review_id=f"quick-{uuid4().hex[:16]}",
        data_origin="manual",
        reviewer_name=reviewer_label,
        reviewer_profile_url=payload.google_review_url,
        rating=payload.rating,
        body=payload.review_text.strip(),
        sentiment=sentiment,
        workflow_status="new",
        published_at=now,
        external_updated_at=now,
        last_synced_at=now,
        metadata_json={
            "google_review_url": payload.google_review_url,
            "business_name": detected_business,
            "was_real_customer": payload.was_real_customer,
        },
    )
    session.add(review)
    await session.flush()

    # Update location aggregates cleanly
    stats = (
        await session.execute(
            select(func.count(Review.id), func.avg(Review.rating)).where(
                Review.tenant_id == principal.tenant_id,
                Review.location_id == location.id,
            )
        )
    ).one()
    location.review_total_count = int(stats[0] or 0)
    location.review_average_rating = (
        Decimal(str(round(float(stats[1]), 2))) if stats[1] is not None else None
    )
    location.last_synced_at = now

    # 3. Run full 6-stage AI Intelligence analysis (passing optional non-customer note honestly)
    business_records: list[AuthorizedBusinessRecord] = []
    if payload.was_real_customer == "no":
        business_records.append(
            AuthorizedBusinessRecord(
                record_id=f"owner-check-{uuid4().hex[:8]}",
                record_type="crm_check",
                summary="Business owner checked records and reports no matching visit, booking, or purchase for this reviewer.",
                customer_matched=False,
                verified=False,
            )
        )

    analysis_result, _analysis_id = await intelligence_service.analyze_stored_review(
        session,
        tenant_id=principal.tenant_id,
        review_id=review.id,
        settings=settings,
        actor_user_id=principal.user_id,
        business_records=business_records,
        force_reanalysis=True,
    )

    primary = analysis_result.primary_classification
    plain_label, plain_summary = _PLAIN_ENGLISH_CATEGORY.get(
        primary.value,
        (primary.value.replace("_", " ").title(), analysis_result.explanation),
    )
    verdict_level, verdict_headline, verdict_subtext = _compute_simple_verdict(
        primary=primary,
        violation_likelihood=analysis_result.scores.violation_likelihood,
        rating=payload.rating,
        not_a_customer=(payload.was_real_customer == "no"),
    )

    policy_name = (
        analysis_result.policy_references[0].policy_name
        if analysis_result.policy_references
        else "Google Maps Prohibited & Restricted Content (Spam / Fake Engagement)"
    )

    # 4. Prepare structured Google Appeal Report in DB + plain-English copyable Appeal Letter
    report_dict = await reporting_service.prepare_ai_report(
        session,
        tenant_id=principal.tenant_id,
        review_id=review.id,
        actor_user_id=principal.user_id,
        business_name_override=detected_business,
        initial_status=ReportWorkflowState.READY_FOR_APPROVAL,
    )

    appeal_letter = _build_plain_appeal_letter(
        business_name=detected_business,
        google_review_url=payload.google_review_url,
        reviewer_name=reviewer_label,
        rating=payload.rating,
        review_text=payload.review_text,
        policy_name=policy_name,
        explanation=analysis_result.explanation,
        not_a_customer_note=(payload.was_real_customer == "no"),
    )

    # 5. Generate ready-to-copy polite Customer Reply in DB
    reply_tone = (
        ResponseTone.EMPATHETIC if payload.rating <= 2 else ResponseTone.FRIENDLY
    )
    reply_dict = await response_studio_service.generate_review_response(
        session,
        tenant_id=principal.tenant_id,
        review_id=review.id,
        settings=settings,
        actor_user_id=principal.user_id,
        tone=reply_tone,
        preferred_length=ResponseLength.MEDIUM,
    )

    await record_audit_event(
        session,
        action="quick_check.completed",
        resource_type="review",
        resource_id=str(review.id),
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        request=request,
        details={
            "rating": payload.rating,
            "verdict_level": verdict_level,
            "primary_classification": primary.value,
            "has_google_link": bool(payload.google_review_url),
        },
    )
    await session.commit()

    return {
        "review_id": str(review.id),
        "report_id": report_dict["id"],
        "response_id": reply_dict["id"],
        "business_name": detected_business,
        "google_review_url": payload.google_review_url,
        "official_google_appeal_url": OFFICIAL_GOOGLE_REMOVAL_URL,
        "rating": payload.rating,
        "reviewer_name": reviewer_label,
        "review_text": review.body,
        "verdict_level": verdict_level,
        "verdict_headline": verdict_headline,
        "verdict_subtext": verdict_subtext,
        "plain_category": plain_label,
        "plain_explanation": plain_summary,
        "detailed_ai_explanation": analysis_result.explanation,
        "policy_name": policy_name,
        "violation_likelihood": analysis_result.scores.violation_likelihood,
        "missing_proof_tips": list(analysis_result.missing_evidence),
        "appeal_letter": appeal_letter,
        "customer_reply": reply_dict.get("draft_body", ""),
        "report_status": report_dict.get("status", "READY_FOR_APPROVAL"),
        "created_at": now.isoformat(),
    }


@router.get(
    "/cases",
    summary="List checked reviews and Google appeal cases in plain everyday language",
)
async def list_quick_cases(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    reviews = (
        await session.execute(
            select(Review)
            .where(Review.tenant_id == principal.tenant_id)
            .order_by(Review.created_at.desc())
            .limit(50)
        )
    ).scalars().all()

    if not reviews:
        return {"items": []}

    review_ids = [r.id for r in reviews]
    reports = (
        await session.execute(
            select(Report)
            .where(Report.tenant_id == principal.tenant_id, Report.review_id.in_(review_ids))
            .order_by(Report.created_at.desc())
        )
    ).scalars().all()
    analyses = (
        await session.execute(
            select(ReviewAnalysis)
            .where(
                ReviewAnalysis.tenant_id == principal.tenant_id,
                ReviewAnalysis.review_id.in_(review_ids),
            )
            .order_by(ReviewAnalysis.created_at.desc())
        )
    ).scalars().all()
    responses = (
        await session.execute(
            select(ReviewResponse)
            .where(
                ReviewResponse.tenant_id == principal.tenant_id,
                ReviewResponse.review_id.in_(review_ids),
            )
            .order_by(ReviewResponse.created_at.desc())
        )
    ).scalars().all()

    report_by_review: dict[UUID, Report] = {}
    for rep in reports:
        report_by_review.setdefault(rep.review_id, rep)
    analysis_by_review: dict[UUID, ReviewAnalysis] = {}
    for an in analyses:
        analysis_by_review.setdefault(an.review_id, an)
    response_by_review: dict[UUID, ReviewResponse] = {}
    for resp in responses:
        response_by_review.setdefault(resp.review_id, resp)

    items: list[dict[str, Any]] = []
    for rev in reviews:
        rep = report_by_review.get(rev.id)
        an = analysis_by_review.get(rev.id)
        resp = response_by_review.get(rev.id)
        meta = rev.metadata_json or {}
        google_url = meta.get("google_review_url") or rev.reviewer_profile_url
        biz_name = (
            (rep.business_name if rep else None)
            or meta.get("business_name")
            or "My Business"
        )
        primary_val = an.primary_category if an else ClassificationCategory.UNCERTAIN.value
        plain_label, plain_summary = _PLAIN_ENGLISH_CATEGORY.get(
            primary_val, (primary_val.replace("_", " ").title(), "")
        )
        policy_name = (
            rep.suspected_policy_category.replace("_", " ").title()
            if rep and rep.suspected_policy_category
            else plain_label
        )
        explanation = (an.summary if an else None) or plain_summary
        appeal_letter = _build_plain_appeal_letter(
            business_name=biz_name,
            google_review_url=google_url,
            reviewer_name=rev.reviewer_name or "Google Reviewer",
            rating=rev.rating,
            review_text=rev.body,
            policy_name=policy_name,
            explanation=explanation,
            not_a_customer_note=(meta.get("was_real_customer") == "no"),
        )
        items.append(
            {
                "review_id": str(rev.id),
                "report_id": str(rep.id) if rep else None,
                "response_id": str(resp.id) if resp else None,
                "business_name": biz_name,
                "reviewer_name": rev.reviewer_name or "Google Reviewer",
                "rating": rev.rating,
                "review_text": rev.body,
                "google_review_url": google_url,
                "official_google_appeal_url": OFFICIAL_GOOGLE_REMOVAL_URL,
                "plain_category": plain_label,
                "violation_likelihood": int(an.violation_likelihood) if an else 0,
                "report_status": rep.status if rep else "NOT_STARTED",
                "appeal_letter": appeal_letter,
                "customer_reply": (resp.published_body or resp.draft_body) if resp else None,
                "created_at": rev.created_at.isoformat(),
            }
        )
    return {"items": items}


@router.post(
    "/cases/{report_id}/status",
    summary="Update Google appeal status with a single click",
)
async def update_quick_case_status(
    report_id: UUID,
    payload: QuickCaseStatusUpdate,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_APPROVE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("Active workspace required.")

    report = (
        await session.execute(
            select(Report).where(
                Report.id == report_id,
                Report.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if report is None:
        raise ResourceNotFoundError("Report", str(report_id))

    now = utcnow()
    note = (payload.note or "").strip()

    if payload.simple_status == "submitted":
        if report.status in {"DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"}:
            await reporting_service.approve_report(
                session,
                tenant_id=principal.tenant_id,
                report_id=report_id,
                actor_user_id=principal.user_id,
                approval_note="Approved via quick appeal submission.",
            )
        updated = await reporting_service.record_external_submission(
            session,
            tenant_id=principal.tenant_id,
            report_id=report_id,
            actor_user_id=principal.user_id,
            human_submission_confirmed=True,
            submitted_externally_at=now,
            submission_note=note or "Submitted by business owner through Google Review Removal tool.",
        )
    else:
        # Ensure report has moved into SUBMITTED_EXTERNALLY before recording an outcome if user skipped clicking "Submitted"
        if report.status in {"DETECTED", "INVESTIGATING", "NEEDS_EVIDENCE", "READY_FOR_APPROVAL"}:
            await reporting_service.approve_report(
                session,
                tenant_id=principal.tenant_id,
                report_id=report_id,
                actor_user_id=principal.user_id,
                approval_note="Auto-approved before recording Google outcome.",
            )
            await reporting_service.record_external_submission(
                session,
                tenant_id=principal.tenant_id,
                report_id=report_id,
                actor_user_id=principal.user_id,
                human_submission_confirmed=True,
                submitted_externally_at=now,
                submission_note="Confirmed submitted to Google prior to outcome update.",
            )
        elif report.status == "APPROVED":
            await reporting_service.record_external_submission(
                session,
                tenant_id=principal.tenant_id,
                report_id=report_id,
                actor_user_id=principal.user_id,
                human_submission_confirmed=True,
                submitted_externally_at=now,
                submission_note="Confirmed submitted to Google prior to outcome update.",
            )
        outcome_map = {
            "removed": ReportWorkflowState.REMOVED,
            "not_removed": ReportWorkflowState.NOT_REMOVED,
            "appealed": ReportWorkflowState.APPEALED,
        }
        target = outcome_map[payload.simple_status]
        try:
            updated = await reporting_service.record_google_outcome(
                session,
                tenant_id=principal.tenant_id,
                report_id=report_id,
                actor_user_id=principal.user_id,
                outcome_status=target,
                google_response_summary=note or f"Marked as {target.value} by user.",
            )
        except AppError:
            # Handle re-appeal from SUBMITTED_EXTERNALLY cleanly by going through NOT_REMOVED if needed
            if target == ReportWorkflowState.APPEALED:
                await reporting_service.record_google_outcome(
                    session,
                    tenant_id=principal.tenant_id,
                    report_id=report_id,
                    actor_user_id=principal.user_id,
                    outcome_status=ReportWorkflowState.NOT_REMOVED,
                    google_response_summary="Google initially kept review; escalating to appeal.",
                )
                updated = await reporting_service.record_google_outcome(
                    session,
                    tenant_id=principal.tenant_id,
                    report_id=report_id,
                    actor_user_id=principal.user_id,
                    outcome_status=ReportWorkflowState.APPEALED,
                    google_response_summary=note or "Escalated appeal submitted to Google.",
                )
            else:
                raise

    await session.commit()
    return updated
