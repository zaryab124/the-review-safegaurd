"""Versioned Phase 9 SaaS Billing, Subscriptions, Usage Metering & Verified Webhooks APIs."""
from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.session import get_db_session
from app.services import billing_service
from app.services.billing_service import MeteredMetricName
from app.services.payment_provider import describe_payment_providers_for_country

router = APIRouter(prefix="/billing", tags=["Billing & Subscriptions"])


class SelectSubscriptionRequest(BaseModel):
    # Strictly forbid untrusted frontend fields like `payment_status` or `status`
    model_config = ConfigDict(extra="forbid")

    plan_code: Literal["starter", "growth", "professional", "agency", "enterprise"]
    billing_cycle: Literal["monthly", "annual"] = "monthly"
    start_trial: bool = False
    provider_override: Literal["test_gateway", "stripe", "regional_gateway"] | None = None


class ChangePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_plan_code: Literal["starter", "growth", "professional", "agency", "enterprise"]
    billing_cycle: Literal["monthly", "annual"] | None = None


class CancelSubscriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cancel_at_period_end: bool = True
    reason: str | None = Field(default=None, max_length=500)


class RenewSubscriptionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    simulate_failure: bool = False


class RecordUsageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_name: MeteredMetricName
    quantity: int = Field(ge=1, le=100_000_000)
    enforce_quota: bool = True
    metadata: dict[str, Any] = Field(default_factory=dict)


class AdminUpdatePlanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=2, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    monthly_price_cents: int | None = Field(default=None, ge=0)
    annual_price_cents: int | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, min_length=3, max_length=3)
    is_custom_pricing: bool | None = None
    trial_days: int | None = Field(default=None, ge=0, le=90)
    business_limit: int | None = Field(default=None, ge=1)
    location_limit: int | None = Field(default=None, ge=1)
    client_limit: int | None = Field(default=None, ge=1)
    seat_limit: int | None = Field(default=None, ge=1)
    review_sync_limit: int | None = Field(default=None, ge=100)
    ai_analysis_limit: int | None = Field(default=None, ge=10)
    monthly_ai_token_limit: int | None = Field(default=None, ge=10_000)
    monthly_ai_cost_limit_usd: float | None = Field(default=None, ge=1.0)
    evidence_storage_limit_mb: int | None = Field(default=None, ge=50)
    report_generation_limit: int | None = Field(default=None, ge=1)
    white_label_enabled: bool | None = None
    is_active: bool | None = None
    sync_existing_subscriptions: bool = True


class AdminEnterpriseOverrideRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_code: Literal["starter", "growth", "professional", "agency", "enterprise"] = "enterprise"
    negotiated_monthly_price_cents: int | None = Field(default=None, ge=0)
    negotiated_annual_price_cents: int | None = Field(default=None, ge=0)
    custom_limits_override: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# Public / Tenant Plan Catalog & Regional Payment Gateway Discovery
# ---------------------------------------------------------------------------


@router.get("/plans", summary="List all active SaaS subscription tiers and configurable limits")
async def get_billing_plans(
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    plans = await billing_service.list_billing_plans(session)
    await session.commit()
    return {"count": len(plans), "items": plans}


@router.get(
    "/providers",
    summary="Discover country-suitable payment providers (Stripe vs Regional Gateway)",
)
async def get_payment_providers(
    settings: Annotated[Settings, Depends(get_settings)],
    country: Annotated[str, Query(min_length=2, max_length=2)] = "US",
) -> dict[str, Any]:
    return describe_payment_providers_for_country(settings, country_code=country)


# ---------------------------------------------------------------------------
# Tenant Subscription Lifecycle, Usage Metering & Invoice History
# ---------------------------------------------------------------------------


@router.get(
    "/subscription",
    summary="Get active tenant subscription, 7-metric usage summary & invoice history",
)
async def get_tenant_subscription(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    summary = await billing_service.get_tenant_billing_summary(
        session, tenant_id=principal.tenant_id
    )
    await session.commit()
    return summary


@router.post(
    "/subscription",
    status_code=status.HTTP_201_CREATED,
    summary="Create or select a subscription plan (idempotent; never trusts frontend payment status)",
)
async def select_tenant_subscription(
    payload: SelectSubscriptionRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    result = await billing_service.create_or_select_subscription(
        session,
        principal=principal,
        plan_code=payload.plan_code,
        billing_cycle=payload.billing_cycle,
        start_trial=payload.start_trial,
        provider_override=payload.provider_override,
        settings=settings,
        idempotency_key=idempotency_key,
    )
    await session.commit()
    return result


@router.post(
    "/subscription/change-plan",
    summary="Upgrade or downgrade subscription tier with downgrade quota validation",
)
async def change_tenant_plan(
    payload: ChangePlanRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    result = await billing_service.change_subscription_plan(
        session,
        principal=principal,
        target_plan_code=payload.target_plan_code,
        billing_cycle=payload.billing_cycle,
        settings=settings,
        idempotency_key=idempotency_key,
    )
    await session.commit()
    return result


@router.post(
    "/subscription/cancel",
    summary="Cancel active subscription immediately or at period end",
)
async def cancel_tenant_subscription(
    payload: CancelSubscriptionRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    result = await billing_service.cancel_subscription(
        session,
        principal=principal,
        cancel_at_period_end=payload.cancel_at_period_end,
        reason=payload.reason,
        settings=settings,
        idempotency_key=idempotency_key,
    )
    await session.commit()
    return result


@router.post(
    "/subscription/renew",
    summary="Execute billing cycle renewal or failed-payment handling (test mode)",
)
async def renew_tenant_subscription(
    payload: RenewSubscriptionRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
) -> dict[str, Any]:
    result = await billing_service.renew_subscription(
        session,
        principal=principal,
        settings=settings,
        idempotency_key=idempotency_key,
        simulate_failure=payload.simulate_failure,
    )
    await session.commit()
    return result


@router.get(
    "/usage",
    summary="Live 7-metric tenant usage metering (reviews, AI, tokens, storage, locations, clients, reports)",
)
async def get_tenant_usage(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await billing_service.get_tenant_usage_metering(
        session, tenant_id=principal.tenant_id
    )


@router.post(
    "/usage/record",
    status_code=status.HTTP_201_CREATED,
    summary="Record metered usage event and enforce subscription tier quotas",
)
async def record_tenant_usage(
    payload: RecordUsageRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await billing_service.record_metered_usage(
        session,
        tenant_id=principal.tenant_id,
        metric_name=payload.metric_name,
        quantity=payload.quantity,
        enforce=payload.enforce_quota,
        metadata=payload.metadata,
    )
    await session.commit()
    return updated


@router.get("/invoices", summary="Tenant-isolated invoice history")
async def list_tenant_invoices(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.BILLING_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    summary = await billing_service.get_tenant_billing_summary(
        session, tenant_id=principal.tenant_id
    )
    return {"count": len(summary["invoices"]), "items": summary["invoices"]}


# ---------------------------------------------------------------------------
# Cryptographically Verified Payment Provider Webhook Receiver
# ---------------------------------------------------------------------------


@router.post(
    "/webhooks/{provider_name}",
    summary="Receive HMAC-verified & deduplicated payment webhooks from any configured provider",
)
async def receive_payment_webhook(
    provider_name: str,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    x_billing_signature: Annotated[str | None, Header(alias="X-Billing-Signature")] = None,
    stripe_signature: Annotated[str | None, Header(alias="Stripe-Signature")] = None,
) -> dict[str, Any]:
    raw_body = await request.body()
    sig_header = x_billing_signature or stripe_signature
    try:
        result = await billing_service.process_billing_webhook(
            session,
            provider_name=provider_name,
            raw_body=raw_body,
            signature_header=sig_header,
            settings=settings,
        )
    except AppError:
        await session.commit()
        raise
    await session.commit()
    return result


# ---------------------------------------------------------------------------
# Platform Administration: Configurable Tier Limits & Enterprise Custom Overrides
# ---------------------------------------------------------------------------


@router.get(
    "/admin/overview",
    summary="Platform admin subscription analytics, configurable plans & webhook audit log",
)
async def admin_billing_overview(
    _principal: Annotated[
        AuthPrincipal, Depends(require_permission(Permission.PLATFORM_TENANTS_MANAGE))
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    overview = await billing_service.get_admin_billing_overview(session)
    await session.commit()
    return overview


@router.patch(
    "/admin/plans/{plan_code}",
    summary="Platform admin: configure limits, pricing & trial period for any subscription tier",
)
async def admin_configure_plan(
    plan_code: str,
    payload: AdminUpdatePlanRequest,
    principal: Annotated[
        AuthPrincipal, Depends(require_permission(Permission.PLATFORM_TENANTS_MANAGE))
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updates = payload.model_dump(exclude_none=True)
    sync_existing = bool(updates.pop("sync_existing_subscriptions", True))
    updated = await billing_service.admin_update_plan(
        session,
        principal=principal,
        plan_code=plan_code,
        updates=updates,
        sync_existing_subscriptions=sync_existing,
    )
    await session.commit()
    return updated


@router.put(
    "/admin/tenants/{tenant_id}/subscription",
    summary="Platform admin: configure Enterprise custom limits & negotiated pricing for a tenant",
)
async def admin_set_enterprise_override(
    tenant_id: UUID,
    payload: AdminEnterpriseOverrideRequest,
    principal: Annotated[
        AuthPrincipal, Depends(require_permission(Permission.PLATFORM_TENANTS_MANAGE))
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await billing_service.admin_override_tenant_subscription(
        session,
        principal=principal,
        target_tenant_id=tenant_id,
        plan_code=payload.plan_code,
        negotiated_monthly_price_cents=payload.negotiated_monthly_price_cents,
        negotiated_annual_price_cents=payload.negotiated_annual_price_cents,
        custom_limits_override=payload.custom_limits_override,
    )
    await session.commit()
    return updated
