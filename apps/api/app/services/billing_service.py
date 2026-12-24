"""Phase 9 Core SaaS Billing, Configurable Tiers, Usage Metering, Webhooks & Enforcement Engine."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from fastapi import status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import AppError, AuthorizationError, ResourceNotFoundError
from app.core.security import AuthPrincipal
from app.db.models import (
    AuditLog,
    BillingIdempotencyKey,
    BillingInvoice,
    BillingPlan,
    BillingWebhookEvent,
    Client,
    Evidence,
    Location,
    Notification,
    Report,
    Review,
    ReviewAnalysis,
    Subscription,
    Tenant,
    UsageRecord,
)
from app.services.payment_provider import (
    get_payment_provider,
)

MeteredMetricName = Literal[
    "reviews_synchronized",
    "ai_analyses",
    "ai_tokens",
    "evidence_storage_mb",
    "connected_locations",
    "active_clients",
    "report_generations",
]

DEFAULT_BILLING_PLANS: tuple[dict[str, Any], ...] = (
    {
        "code": "starter",
        "display_name": "Starter",
        "description": "One business and up to two monitored locations.",
        "sort_order": 1,
        "monthly_price_cents": 4900,
        "annual_price_cents": 47000,
        "currency": "USD",
        "is_custom_pricing": False,
        "trial_days": 14,
        "business_limit": 1,
        "location_limit": 2,
        "client_limit": 1,
        "seat_limit": 3,
        "review_sync_limit": 1000,
        "ai_analysis_limit": 250,
        "monthly_ai_token_limit": 500_000,
        "monthly_ai_cost_limit_usd": Decimal("25.00"),
        "evidence_storage_limit_mb": 250,
        "report_generation_limit": 20,
        "white_label_enabled": False,
    },
    {
        "code": "growth",
        "display_name": "Growth",
        "description": "Three businesses and up to ten monitored locations.",
        "sort_order": 2,
        "monthly_price_cents": 14900,
        "annual_price_cents": 143000,
        "currency": "USD",
        "is_custom_pricing": False,
        "trial_days": 14,
        "business_limit": 3,
        "location_limit": 10,
        "client_limit": 3,
        "seat_limit": 10,
        "review_sync_limit": 10_000,
        "ai_analysis_limit": 1500,
        "monthly_ai_token_limit": 3_000_000,
        "monthly_ai_cost_limit_usd": Decimal("100.00"),
        "evidence_storage_limit_mb": 2048,
        "report_generation_limit": 150,
        "white_label_enabled": False,
    },
    {
        "code": "professional",
        "display_name": "Professional",
        "description": "Ten businesses and up to thirty monitored locations.",
        "sort_order": 3,
        "monthly_price_cents": 34900,
        "annual_price_cents": 335000,
        "currency": "USD",
        "is_custom_pricing": False,
        "trial_days": 14,
        "business_limit": 10,
        "location_limit": 30,
        "client_limit": 10,
        "seat_limit": 25,
        "review_sync_limit": 50_000,
        "ai_analysis_limit": 5000,
        "monthly_ai_token_limit": 10_000_000,
        "monthly_ai_cost_limit_usd": Decimal("250.00"),
        "evidence_storage_limit_mb": 10_240,
        "report_generation_limit": 500,
        "white_label_enabled": False,
    },
    {
        "code": "agency",
        "display_name": "Agency",
        "description": "Thirty clients, one hundred locations, and full white-labeling.",
        "sort_order": 4,
        "monthly_price_cents": 69900,
        "annual_price_cents": 671000,
        "currency": "USD",
        "is_custom_pricing": False,
        "trial_days": 14,
        "business_limit": 30,
        "location_limit": 100,
        "client_limit": 30,
        "seat_limit": 50,
        "review_sync_limit": 200_000,
        "ai_analysis_limit": 15_000,
        "monthly_ai_token_limit": 30_000_000,
        "monthly_ai_cost_limit_usd": Decimal("600.00"),
        "evidence_storage_limit_mb": 51_200,
        "report_generation_limit": 2500,
        "white_label_enabled": True,
    },
    {
        "code": "enterprise",
        "display_name": "Enterprise",
        "description": "Custom limits, dedicated SLAs, and negotiated pricing.",
        "sort_order": 5,
        "monthly_price_cents": 0,
        "annual_price_cents": 0,
        "currency": "USD",
        "is_custom_pricing": True,
        "trial_days": 30,
        "business_limit": 100,
        "location_limit": 500,
        "client_limit": 100,
        "seat_limit": 200,
        "review_sync_limit": 1_000_000,
        "ai_analysis_limit": 100_000,
        "monthly_ai_token_limit": 200_000_000,
        "monthly_ai_cost_limit_usd": Decimal("2500.00"),
        "evidence_storage_limit_mb": 204_800,
        "report_generation_limit": 25_000,
        "white_label_enabled": True,
    },
)

PLAN_RANK: dict[str, int] = {
    "starter": 1,
    "growth": 2,
    "professional": 3,
    "agency": 4,
    "agency_pro": 4,
    "enterprise": 5,
}


def _ensure_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


def _current_cycle_window(sub: Subscription | None) -> tuple[datetime, datetime]:
    now = datetime.now(UTC)
    if sub and sub.current_period_start and sub.current_period_end:
        return _ensure_utc(sub.current_period_start) or now, _ensure_utc(sub.current_period_end) or (
            now + timedelta(days=30)
        )
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (
        start.replace(year=start.year + 1, month=1)
        if start.month == 12
        else start.replace(month=start.month + 1)
    )
    return start, end


def _generate_invoice_number() -> str:
    stamp = datetime.now(UTC).strftime("%Y%m")
    return f"INV-RG-{stamp}-{uuid4().hex[:6].upper()}"


def _hash_payload(payload: dict[str, Any]) -> str:
    canonical = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


# ---------------------------------------------------------------------------
# Plan Catalog Seeding & Platform Admin Configuration
# ---------------------------------------------------------------------------


async def ensure_default_plans_seeded(session: AsyncSession) -> None:
    existing_codes = set(
        (await session.execute(select(BillingPlan.code))).scalars().all()
    )
    inserted = False
    for spec in DEFAULT_BILLING_PLANS:
        if spec["code"] not in existing_codes:
            session.add(BillingPlan(**spec))
            inserted = True
    if inserted:
        await session.flush()


def serialize_plan(plan: BillingPlan) -> dict[str, Any]:
    return {
        "id": str(plan.id),
        "code": plan.code,
        "display_name": plan.display_name,
        "description": plan.description,
        "sort_order": plan.sort_order,
        "monthly_price_cents": int(plan.monthly_price_cents),
        "monthly_price_usd": round(plan.monthly_price_cents / 100.0, 2),
        "annual_price_cents": int(plan.annual_price_cents),
        "annual_price_usd": round(plan.annual_price_cents / 100.0, 2),
        "currency": plan.currency,
        "is_custom_pricing": plan.is_custom_pricing,
        "trial_days": plan.trial_days,
        "limits": {
            "business_limit": plan.business_limit,
            "location_limit": plan.location_limit,
            "client_limit": plan.client_limit,
            "seat_limit": plan.seat_limit,
            "review_sync_limit": plan.review_sync_limit,
            "ai_analysis_limit": plan.ai_analysis_limit,
            "monthly_ai_token_limit": int(plan.monthly_ai_token_limit),
            "monthly_ai_cost_limit_usd": float(plan.monthly_ai_cost_limit_usd),
            "evidence_storage_limit_mb": plan.evidence_storage_limit_mb,
            "report_generation_limit": plan.report_generation_limit,
        },
        "white_label_enabled": plan.white_label_enabled,
        "is_active": plan.is_active,
        "updated_at": plan.updated_at.isoformat(),
    }


def serialize_invoice(inv: BillingInvoice) -> dict[str, Any]:
    return {
        "id": str(inv.id),
        "tenant_id": str(inv.tenant_id),
        "subscription_id": str(inv.subscription_id) if inv.subscription_id else None,
        "invoice_number": inv.invoice_number,
        "provider_name": inv.provider_name,
        "external_invoice_id": inv.external_invoice_id,
        "status": inv.status,
        "billing_reason": inv.billing_reason,
        "currency": inv.currency,
        "amount_due_cents": int(inv.amount_due_cents),
        "amount_due_usd": round(inv.amount_due_cents / 100.0, 2),
        "amount_paid_cents": int(inv.amount_paid_cents),
        "amount_paid_usd": round(inv.amount_paid_cents / 100.0, 2),
        "period_start": inv.period_start.isoformat() if inv.period_start else None,
        "period_end": inv.period_end.isoformat() if inv.period_end else None,
        "issued_at": inv.issued_at.isoformat(),
        "paid_at": inv.paid_at.isoformat() if inv.paid_at else None,
        "failure_reason": inv.failure_reason,
        "hosted_invoice_url": inv.hosted_invoice_url,
    }


def effective_subscription_limits(sub: Subscription) -> dict[str, Any]:
    """Merge base subscription limits with any Enterprise custom_limits_override."""
    overrides = sub.custom_limits_override or {}
    return {
        "business_limit": int(overrides.get("business_limit", sub.business_limit)),
        "location_limit": int(overrides.get("location_limit", sub.location_limit)),
        "client_limit": int(overrides.get("client_limit", sub.client_limit)),
        "seat_limit": int(overrides.get("seat_limit", sub.seat_limit)),
        "review_sync_limit": int(overrides.get("review_sync_limit", sub.review_sync_limit)),
        "ai_analysis_limit": int(overrides.get("ai_analysis_limit", sub.ai_analysis_limit)),
        "monthly_ai_token_limit": int(
            overrides.get("monthly_ai_token_limit", sub.monthly_ai_token_limit)
        ),
        "monthly_ai_cost_limit_usd": float(
            overrides.get("monthly_ai_cost_limit_usd", sub.monthly_ai_cost_limit_usd)
        ),
        "evidence_storage_limit_mb": int(
            overrides.get("evidence_storage_limit_mb", sub.evidence_storage_limit_mb)
        ),
        "report_generation_limit": int(
            overrides.get("report_generation_limit", sub.report_generation_limit)
        ),
        "white_label_enabled": bool(
            overrides.get("white_label_enabled", sub.white_label_enabled)
        ),
    }


def serialize_subscription(sub: Subscription) -> dict[str, Any]:
    now = datetime.now(UTC)
    trial_end = _ensure_utc(sub.trial_ends_at)
    trial_days_remaining = (
        max(0, (trial_end - now).days) if (trial_end and sub.status == "trialing") else 0
    )
    return {
        "id": str(sub.id),
        "tenant_id": str(sub.tenant_id),
        "plan_tier": sub.plan_tier,
        "billing_cycle": sub.billing_cycle,
        "status": sub.status,
        "payment_status": sub.payment_status,
        "provider_name": sub.provider_name,
        "currency": sub.currency,
        "monthly_price_cents": int(sub.monthly_price_cents),
        "monthly_price_usd": round(sub.monthly_price_cents / 100.0, 2),
        "annual_price_cents": int(sub.annual_price_cents),
        "annual_price_usd": round(sub.annual_price_cents / 100.0, 2),
        "limits": effective_subscription_limits(sub),
        "custom_limits_override": sub.custom_limits_override or {},
        "trial_starts_at": sub.trial_starts_at.isoformat() if sub.trial_starts_at else None,
        "trial_ends_at": sub.trial_ends_at.isoformat() if sub.trial_ends_at else None,
        "trial_days_remaining": trial_days_remaining,
        "current_period_start": (
            sub.current_period_start.isoformat() if sub.current_period_start else None
        ),
        "current_period_end": (
            sub.current_period_end.isoformat() if sub.current_period_end else None
        ),
        "canceled_at": sub.canceled_at.isoformat() if sub.canceled_at else None,
        "cancel_at_period_end": sub.cancel_at_period_end,
        "grace_period_ends_at": (
            sub.grace_period_ends_at.isoformat() if sub.grace_period_ends_at else None
        ),
        "failed_payment_count": sub.failed_payment_count,
        "last_payment_error": sub.last_payment_error,
        "external_customer_id": sub.external_customer_id,
        "external_subscription_id": sub.external_subscription_id,
        "updated_at": sub.updated_at.isoformat(),
    }


def _apply_plan_to_subscription(
    sub: Subscription, plan: BillingPlan, *, billing_cycle: str
) -> None:
    sub.plan_tier = plan.code
    sub.billing_cycle = billing_cycle
    sub.currency = plan.currency
    sub.monthly_price_cents = int(plan.monthly_price_cents)
    sub.annual_price_cents = int(plan.annual_price_cents)
    sub.business_limit = plan.business_limit
    sub.location_limit = plan.location_limit
    sub.client_limit = plan.client_limit
    sub.seat_limit = plan.seat_limit
    sub.review_sync_limit = plan.review_sync_limit
    sub.ai_analysis_limit = plan.ai_analysis_limit
    sub.monthly_ai_token_limit = int(plan.monthly_ai_token_limit)
    sub.monthly_ai_cost_limit_usd = Decimal(plan.monthly_ai_cost_limit_usd)
    sub.evidence_storage_limit_mb = plan.evidence_storage_limit_mb
    sub.report_generation_limit = plan.report_generation_limit
    sub.white_label_enabled = plan.white_label_enabled


async def list_billing_plans(session: AsyncSession) -> list[dict[str, Any]]:
    await ensure_default_plans_seeded(session)
    plans = (
        await session.execute(
            select(BillingPlan)
            .where(BillingPlan.is_active.is_(True))
            .order_by(BillingPlan.sort_order.asc())
        )
    ).scalars().all()
    return [serialize_plan(p) for p in plans]


async def get_plan_by_code(session: AsyncSession, plan_code: str) -> BillingPlan:
    await ensure_default_plans_seeded(session)
    normalized = plan_code.strip().lower()
    if normalized == "agency_pro":
        normalized = "agency"
    plan = (
        await session.execute(
            select(BillingPlan).where(BillingPlan.code == normalized)
        )
    ).scalar_one_or_none()
    if plan is None:
        raise ResourceNotFoundError("BillingPlan", plan_code)
    return plan


async def admin_update_plan(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    plan_code: str,
    updates: dict[str, Any],
    sync_existing_subscriptions: bool = True,
) -> dict[str, Any]:
    if not principal.is_super_admin:
        raise AuthorizationError("Only Platform Administrators can configure plan limits.")
    plan = await get_plan_by_code(session, plan_code)
    editable_fields = {
        "display_name",
        "description",
        "monthly_price_cents",
        "annual_price_cents",
        "currency",
        "is_custom_pricing",
        "trial_days",
        "business_limit",
        "location_limit",
        "client_limit",
        "seat_limit",
        "review_sync_limit",
        "ai_analysis_limit",
        "monthly_ai_token_limit",
        "monthly_ai_cost_limit_usd",
        "evidence_storage_limit_mb",
        "report_generation_limit",
        "white_label_enabled",
        "is_active",
    }
    for key, val in updates.items():
        if key in editable_fields and val is not None:
            if key == "monthly_ai_cost_limit_usd":
                setattr(plan, key, Decimal(str(val)))
            else:
                setattr(plan, key, val)

    synced_tenants = 0
    if sync_existing_subscriptions:
        subs = (
            await session.execute(
                select(Subscription).where(Subscription.plan_tier == plan.code)
            )
        ).scalars().all()
        for sub in subs:
            _apply_plan_to_subscription(sub, plan, billing_cycle=sub.billing_cycle)
            synced_tenants += 1

    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="billing.admin_plan_updated",
            resource_type="billing_plan",
            resource_id=plan.code,
            outcome="success",
            details={
                "updated_fields": sorted(updates.keys()),
                "synced_subscriptions": synced_tenants,
            },
        )
    )
    await session.flush()
    return {**serialize_plan(plan), "synced_subscriptions": synced_tenants}


async def admin_override_tenant_subscription(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    target_tenant_id: UUID,
    plan_code: str = "enterprise",
    negotiated_monthly_price_cents: int | None = None,
    negotiated_annual_price_cents: int | None = None,
    custom_limits_override: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not principal.is_super_admin:
        raise AuthorizationError("Only Platform Administrators can set custom tenant overrides.")
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == target_tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(target_tenant_id))

    plan = await get_plan_by_code(session, plan_code)
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == target_tenant_id)
        )
    ).scalar_one_or_none()
    now = datetime.now(UTC)
    if sub is None:
        sub = Subscription(
            tenant_id=target_tenant_id,
            status="active",
            payment_status="paid",
            current_period_start=now,
            current_period_end=now + timedelta(days=30),
        )
        session.add(sub)
    _apply_plan_to_subscription(sub, plan, billing_cycle=sub.billing_cycle)
    if negotiated_monthly_price_cents is not None:
        sub.monthly_price_cents = negotiated_monthly_price_cents
    if negotiated_annual_price_cents is not None:
        sub.annual_price_cents = negotiated_annual_price_cents
    if custom_limits_override is not None:
        merged = {**(sub.custom_limits_override or {}), **custom_limits_override}
        sub.custom_limits_override = merged
        if "white_label_enabled" in merged:
            sub.white_label_enabled = bool(merged["white_label_enabled"])
    tenant.plan_tier = plan.code

    session.add(
        AuditLog(
            tenant_id=target_tenant_id,
            actor_user_id=principal.user_id,
            action="billing.admin_enterprise_override",
            resource_type="subscription",
            resource_id=str(sub.id),
            outcome="success",
            details={
                "plan_code": plan.code,
                "negotiated_monthly_price_cents": sub.monthly_price_cents,
                "custom_limits_override": sub.custom_limits_override,
            },
        )
    )
    await session.flush()
    return serialize_subscription(sub)


# ---------------------------------------------------------------------------
# Idempotency Key Guard
# ---------------------------------------------------------------------------


async def lookup_idempotency(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    operation: str,
    idempotency_key: str | None,
    payload: dict[str, Any],
) -> dict[str, Any] | None:
    if not idempotency_key:
        return None
    req_hash = _hash_payload(payload)
    existing = (
        await session.execute(
            select(BillingIdempotencyKey).where(
                BillingIdempotencyKey.tenant_id == tenant_id,
                BillingIdempotencyKey.operation == operation,
                BillingIdempotencyKey.idempotency_key == idempotency_key.strip(),
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        return None
    if existing.request_hash != req_hash:
        raise AppError(
            code="IDEMPOTENCY_KEY_CONFLICT",
            message="This Idempotency-Key was already used with a different request payload.",
            status_code=status.HTTP_409_CONFLICT,
        )
    return {**(existing.response_body or {}), "idempotent_replay": True}


async def store_idempotency(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    operation: str,
    idempotency_key: str | None,
    payload: dict[str, Any],
    response_body: dict[str, Any],
    status_code: int = 200,
) -> None:
    if not idempotency_key:
        return
    session.add(
        BillingIdempotencyKey(
            tenant_id=tenant_id,
            operation=operation,
            idempotency_key=idempotency_key.strip(),
            request_hash=_hash_payload(payload),
            response_status_code=status_code,
            response_body=response_body,
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
    )
    await session.flush()


# ---------------------------------------------------------------------------
# 7-Metric Usage Metering & Quota Enforcement
# ---------------------------------------------------------------------------


async def get_tenant_usage_metering(
    session: AsyncSession, *, tenant_id: UUID
) -> dict[str, Any]:
    await ensure_default_plans_seeded(session)
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    period_start, period_end = _current_cycle_window(sub)
    limits = (
        effective_subscription_limits(sub)
        if sub is not None
        else {
            "business_limit": 1,
            "location_limit": 2,
            "client_limit": 1,
            "seat_limit": 3,
            "review_sync_limit": 1000,
            "ai_analysis_limit": 250,
            "monthly_ai_token_limit": 500_000,
            "monthly_ai_cost_limit_usd": 25.0,
            "evidence_storage_limit_mb": 250,
            "report_generation_limit": 20,
            "white_label_enabled": False,
        }
    )

    # Aggregate UsageRecord totals in current billing period
    usage_rows = (
        await session.execute(
            select(
                UsageRecord.metric_name,
                func.coalesce(func.sum(UsageRecord.quantity), 0),
            )
            .where(
                UsageRecord.tenant_id == tenant_id,
                UsageRecord.recorded_at >= period_start,
                UsageRecord.recorded_at <= period_end,
            )
            .group_by(UsageRecord.metric_name)
        )
    ).all()
    usage_map = {str(m): int(q) for m, q in usage_rows}

    # Live entity counts & storage bytes strictly scoped to tenant_id
    live_reviews = int(
        (
            await session.execute(
                select(func.count(Review.id)).where(Review.tenant_id == tenant_id)
            )
        ).scalar_one()
    )
    live_analyses = int(
        (
            await session.execute(
                select(func.count(ReviewAnalysis.id)).where(
                    ReviewAnalysis.tenant_id == tenant_id
                )
            )
        ).scalar_one()
    )
    live_tokens = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(ReviewAnalysis.total_tokens), 0)).where(
                    ReviewAnalysis.tenant_id == tenant_id
                )
            )
        ).scalar_one()
    )
    live_evidence_bytes = int(
        (
            await session.execute(
                select(func.coalesce(func.sum(Evidence.file_size_bytes), 0)).where(
                    Evidence.tenant_id == tenant_id
                )
            )
        ).scalar_one()
    )
    live_locations = int(
        (
            await session.execute(
                select(func.count(Location.id)).where(
                    Location.tenant_id == tenant_id, Location.is_active.is_(True)
                )
            )
        ).scalar_one()
    )
    live_clients = int(
        (
            await session.execute(
                select(func.count(Client.id)).where(
                    Client.tenant_id == tenant_id, Client.status != "archived"
                )
            )
        ).scalar_one()
    )
    live_reports = int(
        (
            await session.execute(
                select(func.count(Report.id)).where(Report.tenant_id == tenant_id)
            )
        ).scalar_one()
    )

    reviews_synced = max(live_reviews, usage_map.get("reviews_synchronized", 0))
    ai_analyses = max(live_analyses, usage_map.get("ai_analyses", 0))
    ai_tokens = max(
        live_tokens,
        usage_map.get("ai_tokens", 0) + usage_map.get("ai_tokens_total", 0),
    )
    evidence_bytes = max(
        live_evidence_bytes, usage_map.get("evidence_storage_bytes", 0)
    )
    evidence_mb = round(evidence_bytes / (1024 * 1024), 2)
    reports_generated = max(live_reports, usage_map.get("report_generations", 0))

    def _meter(
        key: str, label: str, used: float, limit: float, unit: str
    ) -> dict[str, Any]:
        pct = round((float(used) / float(limit)) * 100.0, 1) if limit > 0 else 0.0
        return {
            "metric": key,
            "label": label,
            "used": used,
            "limit": limit,
            "unit": unit,
            "utilization_pct": min(pct, 100.0),
            "over_limit": float(used) > float(limit) if limit > 0 else False,
        }

    meters = [
        _meter(
            "reviews_synchronized",
            "Reviews Synchronized",
            reviews_synced,
            limits["review_sync_limit"],
            "reviews",
        ),
        _meter(
            "ai_analyses",
            "AI Review Analyses",
            ai_analyses,
            limits["ai_analysis_limit"],
            "analyses",
        ),
        _meter(
            "ai_tokens",
            "AI Token Consumption",
            ai_tokens,
            limits["monthly_ai_token_limit"],
            "tokens",
        ),
        _meter(
            "evidence_storage_mb",
            "Evidence Storage",
            evidence_mb,
            limits["evidence_storage_limit_mb"],
            "MB",
        ),
        _meter(
            "connected_locations",
            "Connected Locations",
            live_locations,
            limits["location_limit"],
            "locations",
        ),
        _meter(
            "active_clients",
            "Active Clients / Businesses",
            live_clients,
            max(limits["client_limit"], limits["business_limit"]),
            "clients",
        ),
        _meter(
            "report_generations",
            "Report Generation Usage",
            reports_generated,
            limits["report_generation_limit"],
            "reports",
        ),
    ]

    return {
        "tenant_id": str(tenant_id),
        "plan_tier": sub.plan_tier if sub else "starter",
        "subscription_status": sub.status if sub else "trialing",
        "period_start": period_start.isoformat(),
        "period_end": period_end.isoformat(),
        "evidence_storage_bytes": evidence_bytes,
        "meters": meters,
        "by_metric": {m["metric"]: m for m in meters},
    }


async def enforce_usage_quota(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    metric_name: MeteredMetricName,
    increment: float = 1,
) -> dict[str, Any]:
    """Block quota-exceeding writes or inactive/past-grace subscriptions with HTTP 402."""
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        return {"enforced": False}

    now = datetime.now(UTC)
    if sub.status == "canceled":
        raise AppError(
            code="SUBSCRIPTION_INACTIVE",
            message="Subscription is canceled. Reactivate or select a plan to continue.",
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
        )
    if sub.status == "past_due" and sub.grace_period_ends_at is not None:
        grace_end = _ensure_utc(sub.grace_period_ends_at)
        if grace_end is not None and now > grace_end:
            raise AppError(
                code="SUBSCRIPTION_PAST_DUE_LOCKED",
                message="Subscription payment is past due beyond the grace period. Update payment method to restore writes.",
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
            )

    usage = await get_tenant_usage_metering(session, tenant_id=tenant_id)
    meter = usage["by_metric"].get(metric_name)
    if meter is None:
        return {"enforced": False}

    projected = float(meter["used"]) + float(increment)
    limit = float(meter["limit"])
    if limit > 0 and projected > limit:
        raise AppError(
            code="USAGE_LIMIT_EXCEEDED",
            message=(
                f"{meter['label']} quota exceeded for plan '{sub.plan_tier}' "
                f"({meter['used']} + {increment} > {meter['limit']} {meter['unit']}). Upgrade your subscription."
            ),
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            details={
                "metric": metric_name,
                "used": meter["used"],
                "increment": increment,
                "limit": meter["limit"],
                "plan_tier": sub.plan_tier,
            },
        )
    return {"enforced": True, "metric": metric_name, "projected": projected, "limit": limit}


async def record_metered_usage(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    metric_name: MeteredMetricName,
    quantity: int,
    enforce: bool = True,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if enforce:
        increment_val: float | int = (
            round(quantity / (1024 * 1024), 4)
            if metric_name == "evidence_storage_mb" and quantity > 1024
            else quantity
        )
        await enforce_usage_quota(
            session,
            tenant_id=tenant_id,
            metric_name=metric_name,
            increment=increment_val,
        )

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    period_start, period_end = _current_cycle_window(sub)
    stored_metric = (
        "evidence_storage_bytes"
        if metric_name == "evidence_storage_mb"
        else metric_name
    )
    unit_map = {
        "reviews_synchronized": "reviews",
        "ai_analyses": "analyses",
        "ai_tokens": "tokens",
        "evidence_storage_bytes": "bytes",
        "connected_locations": "locations",
        "active_clients": "clients",
        "report_generations": "reports",
    }
    rec = UsageRecord(
        tenant_id=tenant_id,
        metric_name=stored_metric,
        quantity=quantity,
        unit=unit_map.get(stored_metric, "count"),
        period_start=period_start,
        period_end=period_end,
        metadata_json=metadata or {},
    )
    session.add(rec)
    await session.flush()
    return await get_tenant_usage_metering(session, tenant_id=tenant_id)


# ---------------------------------------------------------------------------
# Subscription Lifecycle (Create, Select, Upgrade, Downgrade, Cancel, Renew)
# ---------------------------------------------------------------------------


async def get_tenant_billing_summary(
    session: AsyncSession, *, tenant_id: UUID
) -> dict[str, Any]:
    await ensure_default_plans_seeded(session)
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        starter = await get_plan_by_code(session, "starter")
        now = datetime.now(UTC)
        sub = Subscription(
            tenant_id=tenant_id,
            status="trialing",
            payment_status="trialing",
            trial_starts_at=now,
            trial_ends_at=now + timedelta(days=starter.trial_days),
            current_period_start=now,
            current_period_end=now + timedelta(days=starter.trial_days),
        )
        _apply_plan_to_subscription(sub, starter, billing_cycle="monthly")
        session.add(sub)
        await session.flush()

    invoices = (
        await session.execute(
            select(BillingInvoice)
            .where(BillingInvoice.tenant_id == tenant_id)
            .order_by(BillingInvoice.issued_at.desc())
            .limit(50)
        )
    ).scalars().all()
    usage = await get_tenant_usage_metering(session, tenant_id=tenant_id)
    return {
        "subscription": serialize_subscription(sub),
        "usage": usage,
        "invoices": [serialize_invoice(inv) for inv in invoices],
    }


async def create_or_select_subscription(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    plan_code: str,
    billing_cycle: Literal["monthly", "annual"],
    start_trial: bool,
    provider_override: str | None,
    settings: Settings,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    """Create or select a plan. NEVER accepts or trusts frontend payment_status='paid'."""
    op_payload = {
        "plan_code": plan_code.lower(),
        "billing_cycle": billing_cycle,
        "start_trial": start_trial,
        "provider_override": provider_override,
    }
    cached = await lookup_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.select",
        idempotency_key=idempotency_key,
        payload=op_payload,
    )
    if cached is not None:
        return cached

    plan = await get_plan_by_code(session, plan_code)
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one()
    provider = get_payment_provider(settings, provider_override=provider_override)
    now = datetime.now(UTC)
    cycle_days = 365 if billing_cycle == "annual" else 30
    amount_cents = (
        int(plan.annual_price_cents)
        if billing_cycle == "annual"
        else int(plan.monthly_price_cents)
    )

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        sub = Subscription(tenant_id=principal.tenant_id)
        session.add(sub)

    checkout = await provider.create_subscription_checkout(
        tenant_id=str(principal.tenant_id),
        tenant_name=tenant.name,
        plan_code=plan.code,
        billing_cycle=billing_cycle,
        amount_cents=amount_cents,
        currency=plan.currency,
        start_trial=start_trial and plan.trial_days > 0,
        idempotency_key=idempotency_key or f"sub-sel-{uuid4().hex}",
        existing_customer_id=sub.external_customer_id,
    )

    _apply_plan_to_subscription(sub, plan, billing_cycle=billing_cycle)
    sub.provider_name = checkout.provider_name
    sub.external_customer_id = checkout.external_customer_id
    sub.external_subscription_id = checkout.external_subscription_id
    sub.cancel_at_period_end = False
    sub.canceled_at = None
    sub.failed_payment_count = 0
    sub.last_payment_error = None
    sub.grace_period_ends_at = None
    tenant.plan_tier = plan.code

    invoice: BillingInvoice | None = None
    if start_trial and plan.trial_days > 0:
        sub.status = "trialing"
        sub.payment_status = "trialing"
        sub.trial_starts_at = now
        sub.trial_ends_at = now + timedelta(days=plan.trial_days)
        sub.current_period_start = now
        sub.current_period_end = sub.trial_ends_at
    else:
        # Paid plans stay `incomplete` / `pending` until verified via signed provider webhook!
        sub.status = "incomplete" if checkout.requires_webhook_confirmation else "active"
        sub.payment_status = checkout.server_payment_status
        sub.trial_starts_at = None
        sub.trial_ends_at = None
        sub.current_period_start = now
        sub.current_period_end = now + timedelta(days=cycle_days)
        await session.flush()

        invoice = BillingInvoice(
            tenant_id=principal.tenant_id,
            subscription_id=sub.id,
            invoice_number=_generate_invoice_number(),
            provider_name=checkout.provider_name,
            external_invoice_id=checkout.external_invoice_id,
            status="open" if checkout.requires_webhook_confirmation else "paid",
            billing_reason="subscription_create",
            currency=plan.currency,
            amount_due_cents=amount_cents,
            amount_paid_cents=0 if checkout.requires_webhook_confirmation else amount_cents,
            period_start=sub.current_period_start,
            period_end=sub.current_period_end,
            issued_at=now,
            paid_at=None if checkout.requires_webhook_confirmation else now,
            hosted_invoice_url=checkout.checkout_url,
            metadata_json={"plan_code": plan.code, "billing_cycle": billing_cycle},
        )
        session.add(invoice)

    await session.flush()
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="billing.subscription_selected",
            resource_type="subscription",
            resource_id=str(sub.id),
            outcome="success",
            details={
                "plan_code": plan.code,
                "billing_cycle": billing_cycle,
                "status": sub.status,
                "payment_status": sub.payment_status,
                "provider": checkout.provider_name,
            },
        )
    )
    await session.flush()

    response = {
        "subscription": serialize_subscription(sub),
        "checkout": {
            "provider_name": checkout.provider_name,
            "adapter_mode": checkout.adapter_mode,
            "checkout_session_id": checkout.checkout_session_id,
            "checkout_url": checkout.checkout_url,
            "requires_webhook_confirmation": checkout.requires_webhook_confirmation,
            "server_payment_status": checkout.server_payment_status,
        },
        "invoice": serialize_invoice(invoice) if invoice else None,
        "idempotent_replay": False,
    }
    await store_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.select",
        idempotency_key=idempotency_key,
        payload=op_payload,
        response_body=response,
        status_code=201,
    )
    return response


async def change_subscription_plan(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    target_plan_code: str,
    billing_cycle: Literal["monthly", "annual"] | None,
    settings: Settings,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    op_payload = {
        "target_plan_code": target_plan_code.lower(),
        "billing_cycle": billing_cycle,
    }
    cached = await lookup_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.change_plan",
        idempotency_key=idempotency_key,
        payload=op_payload,
    )
    if cached is not None:
        return cached

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        raise ResourceNotFoundError("Subscription", str(principal.tenant_id))

    target_plan = await get_plan_by_code(session, target_plan_code)
    new_cycle = billing_cycle or sub.billing_cycle
    old_rank = PLAN_RANK.get(sub.plan_tier.lower(), 1)
    new_rank = PLAN_RANK.get(target_plan.code.lower(), 1)
    change_direction = (
        "upgrade" if new_rank > old_rank else ("downgrade" if new_rank < old_rank else "cycle_change")
    )

    # Guard downgrades if live resource usage exceeds target plan capacity
    if change_direction == "downgrade":
        usage = await get_tenant_usage_metering(session, tenant_id=principal.tenant_id)
        live_locs = int(usage["by_metric"]["connected_locations"]["used"])
        live_clients = int(usage["by_metric"]["active_clients"]["used"])
        violations: list[str] = []
        if live_locs > target_plan.location_limit:
            violations.append(
                f"Active locations ({live_locs}) exceed {target_plan.display_name} limit ({target_plan.location_limit})."
            )
        if live_clients > max(target_plan.client_limit, target_plan.business_limit):
            violations.append(
                f"Active clients ({live_clients}) exceed {target_plan.display_name} limit ({target_plan.client_limit})."
            )
        if violations:
            raise AppError(
                code="DOWNGRADE_USAGE_EXCEEDS_TARGET",
                message=" ".join(violations),
                status_code=status.HTTP_409_CONFLICT,
                details={"violations": violations},
            )

    old_price = (
        int(sub.annual_price_cents)
        if sub.billing_cycle == "annual"
        else int(sub.monthly_price_cents)
    )
    new_price = (
        int(target_plan.annual_price_cents)
        if new_cycle == "annual"
        else int(target_plan.monthly_price_cents)
    )
    prorated_diff = max(0, new_price - old_price) if sub.status != "trialing" else 0

    provider = get_payment_provider(settings, provider_override=sub.provider_name)
    checkout = await provider.change_subscription_plan(
        external_subscription_id=sub.external_subscription_id or f"sub_{sub.id}",
        target_plan_code=target_plan.code,
        billing_cycle=new_cycle,
        prorated_amount_cents=prorated_diff,
        currency=target_plan.currency,
        idempotency_key=idempotency_key or f"sub-chg-{uuid4().hex}",
    )

    old_plan_tier = sub.plan_tier
    _apply_plan_to_subscription(sub, target_plan, billing_cycle=new_cycle)
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one()
    tenant.plan_tier = target_plan.code

    now = datetime.now(UTC)
    invoice: BillingInvoice | None = None
    if prorated_diff > 0:
        sub.payment_status = "pending"
        invoice = BillingInvoice(
            tenant_id=principal.tenant_id,
            subscription_id=sub.id,
            invoice_number=_generate_invoice_number(),
            provider_name=checkout.provider_name,
            external_invoice_id=checkout.external_invoice_id,
            status="open",
            billing_reason=f"subscription_{change_direction}",
            currency=target_plan.currency,
            amount_due_cents=prorated_diff,
            amount_paid_cents=0,
            period_start=sub.current_period_start or now,
            period_end=sub.current_period_end or (now + timedelta(days=30)),
            issued_at=now,
            hosted_invoice_url=checkout.checkout_url,
            metadata_json={
                "from_plan": old_plan_tier,
                "to_plan": target_plan.code,
                "direction": change_direction,
            },
        )
        session.add(invoice)

    await session.flush()
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action=f"billing.subscription_{change_direction}",
            resource_type="subscription",
            resource_id=str(sub.id),
            outcome="success",
            details={
                "from_plan": old_plan_tier,
                "to_plan": target_plan.code,
                "prorated_diff_cents": prorated_diff,
            },
        )
    )
    await session.flush()

    response = {
        "change_direction": change_direction,
        "from_plan": old_plan_tier,
        "to_plan": target_plan.code,
        "prorated_amount_cents": prorated_diff,
        "subscription": serialize_subscription(sub),
        "invoice": serialize_invoice(invoice) if invoice else None,
        "idempotent_replay": False,
    }
    await store_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.change_plan",
        idempotency_key=idempotency_key,
        payload=op_payload,
        response_body=response,
        status_code=200,
    )
    return response


async def cancel_subscription(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    cancel_at_period_end: bool,
    reason: str | None,
    settings: Settings,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    op_payload = {
        "cancel_at_period_end": cancel_at_period_end,
        "reason": reason,
    }
    cached = await lookup_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.cancel",
        idempotency_key=idempotency_key,
        payload=op_payload,
    )
    if cached is not None:
        return cached

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        raise ResourceNotFoundError("Subscription", str(principal.tenant_id))

    provider = get_payment_provider(settings, provider_override=sub.provider_name)
    await provider.cancel_subscription(
        external_subscription_id=sub.external_subscription_id or f"sub_{sub.id}",
        cancel_at_period_end=cancel_at_period_end,
        idempotency_key=idempotency_key or f"sub-can-{uuid4().hex}",
    )

    now = datetime.now(UTC)
    if cancel_at_period_end:
        sub.cancel_at_period_end = True
    else:
        sub.cancel_at_period_end = False
        sub.status = "canceled"
        sub.payment_status = "canceled"
        sub.canceled_at = now

    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="billing.subscription_canceled",
            resource_type="subscription",
            resource_id=str(sub.id),
            outcome="success",
            details={"cancel_at_period_end": cancel_at_period_end, "reason": reason},
        )
    )
    await session.flush()

    response = {
        "subscription": serialize_subscription(sub),
        "idempotent_replay": False,
    }
    await store_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.cancel",
        idempotency_key=idempotency_key,
        payload=op_payload,
        response_body=response,
        status_code=200,
    )
    return response


async def renew_subscription(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    settings: Settings,
    idempotency_key: str | None = None,
    simulate_failure: bool = False,
) -> dict[str, Any]:
    op_payload = {"simulate_failure": simulate_failure}
    cached = await lookup_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.renew",
        idempotency_key=idempotency_key,
        payload=op_payload,
    )
    if cached is not None:
        return cached

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        raise ResourceNotFoundError("Subscription", str(principal.tenant_id))

    if simulate_failure and settings.is_production:
        raise AuthorizationError("Payment failure simulation is forbidden in production.")

    amount_cents = (
        int(sub.annual_price_cents)
        if sub.billing_cycle == "annual"
        else int(sub.monthly_price_cents)
    )
    provider = get_payment_provider(settings, provider_override=sub.provider_name)
    result = await provider.renew_subscription(
        external_subscription_id=sub.external_subscription_id or f"sub_{sub.id}",
        amount_cents=amount_cents,
        currency=sub.currency,
        idempotency_key=idempotency_key or f"sub-ren-{uuid4().hex}",
        simulate_failure=simulate_failure,
    )

    now = datetime.now(UTC)
    cycle_days = 365 if sub.billing_cycle == "annual" else 30
    if result.succeeded:
        sub.status = "active"
        sub.payment_status = "paid"
        sub.failed_payment_count = 0
        sub.last_payment_error = None
        sub.grace_period_ends_at = None
        sub.cancel_at_period_end = False
        sub.canceled_at = None
        sub.current_period_start = now
        sub.current_period_end = now + timedelta(days=cycle_days)
        invoice = BillingInvoice(
            tenant_id=principal.tenant_id,
            subscription_id=sub.id,
            invoice_number=_generate_invoice_number(),
            provider_name=result.provider_name,
            external_invoice_id=result.external_invoice_id,
            status="paid",
            billing_reason="subscription_cycle",
            currency=sub.currency,
            amount_due_cents=amount_cents,
            amount_paid_cents=result.amount_paid_cents,
            period_start=sub.current_period_start,
            period_end=sub.current_period_end,
            issued_at=now,
            paid_at=now,
        )
        session.add(invoice)
    else:
        sub.status = "past_due"
        sub.payment_status = "failed"
        sub.failed_payment_count += 1
        sub.last_payment_error = result.failure_reason
        if sub.grace_period_ends_at is None:
            sub.grace_period_ends_at = now + timedelta(
                days=settings.billing_grace_period_days
            )
        invoice = BillingInvoice(
            tenant_id=principal.tenant_id,
            subscription_id=sub.id,
            invoice_number=_generate_invoice_number(),
            provider_name=result.provider_name,
            external_invoice_id=result.external_invoice_id,
            status="payment_failed",
            billing_reason="subscription_cycle",
            currency=sub.currency,
            amount_due_cents=amount_cents,
            amount_paid_cents=0,
            period_start=sub.current_period_start or now,
            period_end=sub.current_period_end or (now + timedelta(days=cycle_days)),
            issued_at=now,
            failure_reason=result.failure_reason,
        )
        session.add(invoice)
        session.add(
            Notification(
                tenant_id=principal.tenant_id,
                user_id=principal.user_id,
                channel="email",
                recipient=principal.email,
                subject="[AI ReviewGuard Billing] Subscription Renewal Payment Failed",
                body=(
                    f"Renewal payment failed ({result.failure_reason}). "
                    f"Your workspace entered a {settings.billing_grace_period_days}-day grace period."
                ),
                status="queued",
                adapter_mode="dev_adapter",
                metadata_json={"invoice_number": invoice.invoice_number},
            )
        )

    await session.flush()
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="billing.subscription_renewed" if result.succeeded else "billing.renewal_failed",
            resource_type="subscription",
            resource_id=str(sub.id),
            outcome="success" if result.succeeded else "failure",
            details={
                "invoice_number": invoice.invoice_number,
                "failure_reason": result.failure_reason,
            },
        )
    )
    await session.flush()

    response = {
        "renewed": result.succeeded,
        "subscription": serialize_subscription(sub),
        "invoice": serialize_invoice(invoice),
        "idempotent_replay": False,
    }
    await store_idempotency(
        session,
        tenant_id=principal.tenant_id,
        operation="subscription.renew",
        idempotency_key=idempotency_key,
        payload=op_payload,
        response_body=response,
        status_code=200,
    )
    return response


# ---------------------------------------------------------------------------
# Cryptographically Verified & Idempotent Webhook Processor
# ---------------------------------------------------------------------------


async def process_billing_webhook(
    session: AsyncSession,
    *,
    provider_name: str,
    raw_body: bytes,
    signature_header: str | None,
    settings: Settings,
) -> dict[str, Any]:
    """Validate HMAC signature, deduplicate event ID, and reconcile authoritative payment state."""
    provider = get_payment_provider(settings, provider_override=provider_name)
    payload_sha = hashlib.sha256(raw_body).hexdigest()

    if not provider.verify_webhook_signature(
        raw_body, signature_header, settings=settings
    ):
        session.add(
            BillingWebhookEvent(
                provider_name=provider.provider_name,
                external_event_id=f"rejected_{uuid4().hex[:16]}",
                event_type="unknown",
                payload_sha256=payload_sha,
                signature_verified=False,
                processing_status="rejected_signature",
                error_detail="Invalid or expired HMAC webhook signature.",
                payload={},
            )
        )
        await session.flush()
        raise AppError(
            code="INVALID_WEBHOOK_SIGNATURE",
            message="Payment webhook signature validation failed.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    event = provider.parse_webhook_event(raw_body)

    # Strict replay deduplication on (provider_name, external_event_id)
    existing_evt = (
        await session.execute(
            select(BillingWebhookEvent).where(
                BillingWebhookEvent.provider_name == event.provider_name,
                BillingWebhookEvent.external_event_id == event.external_event_id,
            )
        )
    ).scalar_one_or_none()
    if existing_evt is not None:
        return {
            "status": "duplicate_ignored",
            "provider_name": event.provider_name,
            "external_event_id": event.external_event_id,
            "event_type": event.event_type,
        }

    # Resolve subscription authoritatively by tenant_id or external_subscription_id
    sub: Subscription | None = None
    if event.tenant_id:
        try:
            t_uuid = UUID(event.tenant_id)
            sub = (
                await session.execute(
                    select(Subscription).where(Subscription.tenant_id == t_uuid)
                )
            ).scalar_one_or_none()
        except ValueError:
            sub = None
    if sub is None and event.external_subscription_id:
        sub = (
            await session.execute(
                select(Subscription).where(
                    Subscription.external_subscription_id
                    == event.external_subscription_id
                )
            )
        ).scalar_one_or_none()

    now = datetime.now(UTC)
    evt_row = BillingWebhookEvent(
        tenant_id=sub.tenant_id if sub else None,
        provider_name=event.provider_name,
        external_event_id=event.external_event_id,
        event_type=event.event_type,
        payload_sha256=payload_sha,
        signature_verified=True,
        processing_status="received",
        payload=event.raw_payload,
    )
    session.add(evt_row)
    await session.flush()

    if sub is None:
        evt_row.processing_status = "failed"
        evt_row.error_detail = "No matching subscription found for webhook event."
        await session.flush()
        raise ResourceNotFoundError(
            "Subscription", event.external_subscription_id or str(event.tenant_id)
        )

    cycle_days = 365 if sub.billing_cycle == "annual" else 30
    invoice_row: BillingInvoice | None = None
    if event.external_invoice_id:
        invoice_row = (
            await session.execute(
                select(BillingInvoice).where(
                    BillingInvoice.tenant_id == sub.tenant_id,
                    BillingInvoice.external_invoice_id == event.external_invoice_id,
                )
            )
        ).scalar_one_or_none()

    if event.event_type in {"checkout.completed", "invoice.paid", "subscription.renewed"}:
        if event.plan_code:
            plan = await get_plan_by_code(session, event.plan_code)
            _apply_plan_to_subscription(sub, plan, billing_cycle=sub.billing_cycle)
        sub.status = "active"
        sub.payment_status = "paid"
        sub.failed_payment_count = 0
        sub.last_payment_error = None
        sub.grace_period_ends_at = None
        if event.event_type == "subscription.renewed" or sub.current_period_start is None:
            sub.current_period_start = now
            sub.current_period_end = now + timedelta(days=cycle_days)

        paid_amt = event.amount_cents or int(sub.monthly_price_cents)
        if invoice_row is not None:
            invoice_row.status = "paid"
            invoice_row.amount_paid_cents = paid_amt
            invoice_row.paid_at = now
            invoice_row.failure_reason = None
        else:
            invoice_row = BillingInvoice(
                tenant_id=sub.tenant_id,
                subscription_id=sub.id,
                invoice_number=_generate_invoice_number(),
                provider_name=event.provider_name,
                external_invoice_id=event.external_invoice_id or f"inv_wh_{uuid4().hex[:10]}",
                status="paid",
                billing_reason="subscription_cycle"
                if event.event_type == "subscription.renewed"
                else "subscription_create",
                currency=event.currency,
                amount_due_cents=paid_amt,
                amount_paid_cents=paid_amt,
                period_start=sub.current_period_start,
                period_end=sub.current_period_end,
                issued_at=now,
                paid_at=now,
            )
            session.add(invoice_row)

    elif event.event_type == "invoice.payment_failed":
        sub.status = "past_due"
        sub.payment_status = "failed"
        sub.failed_payment_count += 1
        sub.last_payment_error = event.failure_reason or "payment_declined_by_gateway"
        if sub.grace_period_ends_at is None:
            sub.grace_period_ends_at = now + timedelta(
                days=settings.billing_grace_period_days
            )
        due_amt = event.amount_cents or int(sub.monthly_price_cents)
        if invoice_row is not None:
            invoice_row.status = "payment_failed"
            invoice_row.failure_reason = sub.last_payment_error
        else:
            invoice_row = BillingInvoice(
                tenant_id=sub.tenant_id,
                subscription_id=sub.id,
                invoice_number=_generate_invoice_number(),
                provider_name=event.provider_name,
                external_invoice_id=event.external_invoice_id or f"inv_fail_{uuid4().hex[:10]}",
                status="payment_failed",
                billing_reason="subscription_cycle",
                currency=event.currency,
                amount_due_cents=due_amt,
                amount_paid_cents=0,
                period_start=sub.current_period_start or now,
                period_end=sub.current_period_end or (now + timedelta(days=cycle_days)),
                issued_at=now,
                failure_reason=sub.last_payment_error,
            )
            session.add(invoice_row)

        session.add(
            Notification(
                tenant_id=sub.tenant_id,
                channel="email",
                recipient="billing@tenant.local",
                subject="[AI ReviewGuard] Payment Failed — Action Required",
                body=(
                    f"Payment failed ({sub.last_payment_error}). "
                    f"Grace period ends {sub.grace_period_ends_at.isoformat()}."
                ),
                status="queued",
                adapter_mode="dev_adapter",
                metadata_json={"external_event_id": event.external_event_id},
            )
        )

    elif event.event_type == "subscription.canceled":
        sub.status = "canceled"
        sub.payment_status = "canceled"
        sub.canceled_at = now

    elif event.event_type == "subscription.trial_ending":
        session.add(
            Notification(
                tenant_id=sub.tenant_id,
                channel="email",
                recipient="billing@tenant.local",
                subject="[AI ReviewGuard] Your Trial Period Is Ending Soon",
                body="Add a payment method to avoid interruption when your trial concludes.",
                status="queued",
                adapter_mode="dev_adapter",
                metadata_json={"external_event_id": event.external_event_id},
            )
        )

    evt_row.processing_status = "processed"
    evt_row.processed_at = now
    session.add(
        AuditLog(
            tenant_id=sub.tenant_id,
            action=f"billing.webhook_{event.event_type.replace('.', '_')}",
            resource_type="subscription",
            resource_id=str(sub.id),
            outcome="success",
            details={
                "provider_name": event.provider_name,
                "external_event_id": event.external_event_id,
                "subscription_status": sub.status,
                "payment_status": sub.payment_status,
            },
        )
    )
    await session.flush()

    return {
        "status": "processed",
        "provider_name": event.provider_name,
        "external_event_id": event.external_event_id,
        "event_type": event.event_type,
        "subscription": serialize_subscription(sub),
        "invoice": serialize_invoice(invoice_row) if invoice_row else None,
    }


# ---------------------------------------------------------------------------
# Platform Admin Billing Analytics Overview
# ---------------------------------------------------------------------------


async def get_admin_billing_overview(session: AsyncSession) -> dict[str, Any]:
    plans = await list_billing_plans(session)
    subs = (await session.execute(select(Subscription))).scalars().all()
    recent_webhooks = (
        await session.execute(
            select(BillingWebhookEvent)
            .order_by(BillingWebhookEvent.created_at.desc())
            .limit(20)
        )
    ).scalars().all()

    total_mrr_cents = 0
    by_status: dict[str, int] = {}
    tier_stats: dict[str, dict[str, Any]] = {}
    for sub in subs:
        by_status[sub.status] = by_status.get(sub.status, 0) + 1
        eff_monthly = (
            int(sub.annual_price_cents // 12)
            if sub.billing_cycle == "annual" and sub.annual_price_cents > 0
            else int(sub.monthly_price_cents)
        )
        if sub.status in {"active", "past_due"}:
            total_mrr_cents += eff_monthly
        bucket = tier_stats.setdefault(
            sub.plan_tier, {"tier": sub.plan_tier, "tenants": 0, "mrr_cents": 0}
        )
        bucket["tenants"] += 1
        if sub.status in {"active", "past_due"}:
            bucket["mrr_cents"] += eff_monthly

    return {
        "total_subscriptions": len(subs),
        "mrr_cents": total_mrr_cents,
        "mrr_usd": round(total_mrr_cents / 100.0, 2),
        "status_counts": by_status,
        "tier_breakdown": [
            {
                "tier": v["tier"],
                "tenants": v["tenants"],
                "mrr_usd": round(v["mrr_cents"] / 100.0, 2),
            }
            for v in tier_stats.values()
        ],
        "plans": plans,
        "recent_webhooks": [
            {
                "id": str(w.id),
                "provider_name": w.provider_name,
                "external_event_id": w.external_event_id,
                "event_type": w.event_type,
                "signature_verified": w.signature_verified,
                "processing_status": w.processing_status,
                "created_at": w.created_at.isoformat(),
            }
            for w in recent_webhooks
        ],
    }
