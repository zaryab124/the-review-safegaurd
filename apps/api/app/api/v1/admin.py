"""Versioned Phase 10 Privileged Platform Administration & Operational Monitoring APIs.

Every route except `/auth/elevate` enforces a separate privileged admin JWT signed with
`ADMIN_JWT_SECRET` (`aud=ai-reviewguard-admin`) and least-privilege `AdminScope` grants.
"""
from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.admin_security import (
    AdminPrincipal,
    AdminScope,
    elevate_admin_session,
    require_admin_scope,
)
from app.core.config import Settings, get_settings
from app.core.errors import AppError, ResourceNotFoundError
from app.core.security import AuthPrincipal, resolve_authenticated_principal
from app.db.models import Subscription, Tenant
from app.db.session import get_db_manager, get_db_session
from app.queue.redis_client import get_redis_manager
from app.services import admin_service, billing_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/admin", tags=["Platform Administration (Privileged)"])


class AdminElevateRequest(BaseModel):
    password: str = Field(min_length=8, max_length=128)
    requested_scopes: list[str] = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=5, max_length=300)


class EmergencyReasonRequest(BaseModel):
    reason: str = Field(min_length=5, max_length=400)


class TenantLimitsOverrideRequest(BaseModel):
    custom_limits_override: dict[str, Any] = Field(default_factory=dict)
    reason: str = Field(min_length=5, max_length=400)


class CreatePromptVersionRequest(BaseModel):
    prompt_key: Literal["review_intelligence", "response_studio", "analytics_insights"]
    version: str = Field(min_length=3, max_length=60)
    model_name: str = Field(default="gemini-2.5-flash", min_length=3, max_length=80)
    system_prompt: str = Field(min_length=10, max_length=8000)
    change_notes: str = Field(min_length=3, max_length=500)


class CreatePolicyRuleVersionRequest(BaseModel):
    catalog_version: str = Field(min_length=4, max_length=60)
    platform: str = Field(default="google_business_profile", min_length=3, max_length=60)
    rule_code: str = Field(min_length=3, max_length=80)
    category: str = Field(min_length=3, max_length=80)
    title: str = Field(min_length=3, max_length=180)
    description: str = Field(min_length=5, max_length=1000)
    policy_excerpt: str = Field(min_length=5, max_length=1000)
    official_url: str | None = Field(default=None, max_length=500)


class CreateSupportTicketRequest(BaseModel):
    tenant_id: UUID
    subject: str = Field(min_length=3, max_length=200)
    category: Literal["billing", "integration", "ai_quality", "security", "agency", "general"] = "general"
    priority: Literal["low", "medium", "high", "critical"] = "medium"
    summary: str = Field(min_length=5, max_length=2000)


class UpdateSupportTicketRequest(BaseModel):
    status: Literal["open", "in_progress", "waiting_customer", "resolved", "closed"] | None = None
    priority: Literal["low", "medium", "high", "critical"] | None = None
    internal_notes: str | None = Field(default=None, max_length=3000)
    resolution_summary: str | None = Field(default=None, max_length=3000)
    assign_to_self: bool = False


class UpdateAlertRequest(BaseModel):
    status: Literal["acknowledged", "resolved"]
    note: str | None = Field(default=None, max_length=500)


# ---------------------------------------------------------------------------
# 1. Separate Privileged Admin Step-Up Elevation
# ---------------------------------------------------------------------------


@router.post(
    "/auth/elevate",
    summary="Step-up password verification issuing a separate least-privilege admin JWT",
)
async def elevate_admin_token(
    payload: AdminElevateRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    try:
        elevated = await elevate_admin_session(
            session,
            settings=settings,
            user_id=principal.user_id,
            session_id=principal.session_id,
            password=payload.password,
            requested_scopes=payload.requested_scopes,
            reason=payload.reason,
            request=request,
        )
    except AppError:
        await session.commit()
        raise
    await session.commit()
    return elevated


# ---------------------------------------------------------------------------
# 2. Super-Admin Overview (11 Platform KPIs)
# ---------------------------------------------------------------------------


@router.get(
    "/overview",
    summary="Platform admin overview: users, tenants, subscriptions, Google accounts, locations, reviews, AI, reports, revenue & costs",
)
async def get_platform_admin_overview(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.OVERVIEW_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await admin_service.get_admin_overview(session)


# ---------------------------------------------------------------------------
# 3. User Management & Emergency Account Suspension
# ---------------------------------------------------------------------------


@router.get("/users", summary="List registered platform users (metadata only)")
async def list_admin_users(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.USERS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    search: Annotated[str | None, Query()] = None,
    is_active: Annotated[bool | None, Query()] = None,
) -> dict[str, Any]:
    items = await admin_service.list_platform_users(
        session, search=search, is_active=is_active
    )
    return {"count": len(items), "items": items}


@router.post(
    "/users/{user_id}/suspend",
    summary="Emergency user suspension: deactivates account and revokes all active sessions",
)
async def emergency_suspend_user(
    user_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[
        AdminPrincipal,
        Depends(require_admin_scope(AdminScope.USERS_MANAGE, AdminScope.EMERGENCY_ACT)),
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await admin_service.emergency_set_user_active(
        session,
        admin=admin,
        user_id=user_id,
        active=False,
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return result


@router.post("/users/{user_id}/reactivate", summary="Reactivate a suspended user account")
async def reactivate_user(
    user_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.USERS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await admin_service.emergency_set_user_active(
        session,
        admin=admin,
        user_id=user_id,
        active=True,
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return result


# ---------------------------------------------------------------------------
# 4. Tenant Management, Agency Management & Usage Limit Overrides
# ---------------------------------------------------------------------------


@router.get("/tenants", summary="List all tenants with subscription, usage & RLS metadata")
async def list_admin_tenants(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.TENANTS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    tenant_type: Annotated[str | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    search: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    items = await admin_service.list_platform_tenants(
        session, tenant_type=tenant_type, status_filter=status_filter, search=search
    )
    return {"count": len(items), "items": items}


@router.get("/agencies", summary="Dedicated agency tenant management listing")
async def list_admin_agencies(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.TENANTS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    search: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    items = await admin_service.list_platform_tenants(
        session, tenant_type="marketing_agency", search=search
    )
    return {"count": len(items), "items": items}


@router.post(
    "/tenants/{tenant_id}/suspend",
    summary="Emergency tenant suspension: locks workspace and revokes active tenant sessions",
)
async def emergency_suspend_tenant(
    tenant_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[
        AdminPrincipal,
        Depends(require_admin_scope(AdminScope.TENANTS_MANAGE, AdminScope.EMERGENCY_ACT)),
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await admin_service.emergency_set_tenant_status(
        session,
        admin=admin,
        tenant_id=tenant_id,
        target_status="suspended",
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return result


@router.post("/tenants/{tenant_id}/reactivate", summary="Reactivate a suspended tenant")
async def reactivate_tenant(
    tenant_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.TENANTS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await admin_service.emergency_set_tenant_status(
        session,
        admin=admin,
        tenant_id=tenant_id,
        target_status="active",
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return result


@router.patch(
    "/tenants/{tenant_id}/limits",
    summary="Override tenant usage limits (Enterprise / Support escalation)",
)
async def update_tenant_usage_limits(
    tenant_id: UUID,
    payload: TenantLimitsOverrideRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.BILLING_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        raise ResourceNotFoundError("Subscription", str(tenant_id))

    sub.custom_limits_override = {
        **(sub.custom_limits_override or {}),
        **payload.custom_limits_override,
    }
    await record_audit_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=admin.user_id,
        action="admin.tenant_usage_limits_updated",
        resource_type="subscription",
        resource_id=str(sub.id),
        outcome="success",
        request=request,
        details={
            "custom_limits_override": sub.custom_limits_override,
            "reason": payload.reason,
        },
    )
    await session.commit()
    return billing_service.serialize_subscription(sub)


@router.get("/subscriptions", summary="Privileged view of subscriptions & configurable plans")
async def get_admin_subscriptions(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.BILLING_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    overview = await billing_service.get_admin_billing_overview(session)
    await session.commit()
    return overview


# ---------------------------------------------------------------------------
# 5. Integration Monitoring & Emergency Disconnection (ZERO OAuth Token Access)
# ---------------------------------------------------------------------------


@router.get(
    "/integrations",
    summary="Integration health monitoring (strictly redacted — ZERO customer OAuth tokens)",
)
async def list_admin_integrations(
    _admin: Annotated[
        AdminPrincipal, Depends(require_admin_scope(AdminScope.INTEGRATIONS_MANAGE))
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    provider: Annotated[str | None, Query()] = None,
    status_filter: Annotated[str | None, Query(alias="status")] = None,
) -> dict[str, Any]:
    items = await admin_service.list_platform_integrations(
        session, provider=provider, status_filter=status_filter
    )
    return {"count": len(items), "items": items}


@router.post(
    "/integrations/{integration_id}/disconnect",
    summary="Emergency integration disconnection: revokes status and wipes stored OAuth credentials",
)
async def emergency_disconnect_integration(
    integration_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[
        AdminPrincipal,
        Depends(
            require_admin_scope(
                AdminScope.INTEGRATIONS_MANAGE, AdminScope.EMERGENCY_ACT
            )
        ),
    ],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await admin_service.emergency_disconnect_integration(
        session,
        admin=admin,
        integration_id=integration_id,
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return result


# ---------------------------------------------------------------------------
# 6. AI Prompt Management & Policy Rule Versioning
# ---------------------------------------------------------------------------


@router.get("/prompts", summary="List versioned AI system prompts")
async def list_admin_prompts(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.PROMPTS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    items = await admin_service.list_ai_prompts(session)
    await session.commit()
    return {"count": len(items), "items": items}


@router.post(
    "/prompts",
    status_code=status.HTTP_201_CREATED,
    summary="Create a draft AI prompt version",
)
async def create_admin_prompt(
    payload: CreatePromptVersionRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.PROMPTS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await admin_service.create_ai_prompt_version(
        session,
        admin=admin,
        prompt_key=payload.prompt_key,
        version=payload.version,
        model_name=payload.model_name,
        system_prompt=payload.system_prompt,
        change_notes=payload.change_notes,
        request=request,
    )
    await session.commit()
    return created


@router.post(
    "/prompts/{prompt_id}/activate",
    summary="Promote a draft AI prompt version to active (archives prior active version)",
)
async def activate_admin_prompt(
    prompt_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.PROMPTS_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    activated = await admin_service.activate_ai_prompt_version(
        session,
        admin=admin,
        prompt_id=prompt_id,
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return activated


@router.get("/policy-versions", summary="List versioned Google/platform policy rules")
async def list_admin_policy_versions(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.POLICIES_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    items = await admin_service.list_policy_rule_versions(session)
    await session.commit()
    return {"count": len(items), "items": items}


@router.post(
    "/policy-versions",
    status_code=status.HTTP_201_CREATED,
    summary="Create a new draft versioned policy rule",
)
async def create_admin_policy_version(
    payload: CreatePolicyRuleVersionRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.POLICIES_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await admin_service.create_policy_rule_version(
        session,
        admin=admin,
        catalog_version=payload.catalog_version,
        platform=payload.platform,
        rule_code=payload.rule_code,
        category=payload.category,
        title=payload.title,
        description=payload.description,
        policy_excerpt=payload.policy_excerpt,
        official_url=payload.official_url,
        request=request,
    )
    await session.commit()
    return created


@router.post(
    "/policy-versions/{version_id}/publish",
    summary="Publish a versioned policy rule into active catalog",
)
async def publish_admin_policy_version(
    version_id: UUID,
    payload: EmergencyReasonRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.POLICIES_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    published = await admin_service.publish_policy_rule_version(
        session,
        admin=admin,
        version_id=version_id,
        reason=payload.reason,
        request=request,
    )
    await session.commit()
    return published


# ---------------------------------------------------------------------------
# 7. Support Management & Audit Logs
# ---------------------------------------------------------------------------


@router.get("/support/tickets", summary="List platform support tickets")
async def list_admin_support_tickets(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.SUPPORT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    status_filter: Annotated[str | None, Query(alias="status")] = None,
    priority: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    items = await admin_service.list_support_tickets(
        session, status_filter=status_filter, priority_filter=priority
    )
    return {"count": len(items), "items": items}


@router.post(
    "/support/tickets",
    status_code=status.HTTP_201_CREATED,
    summary="Create a support ticket linked to a tenant workspace",
)
async def create_admin_support_ticket(
    payload: CreateSupportTicketRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.SUPPORT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await admin_service.create_support_ticket(
        session,
        admin=admin,
        tenant_id=payload.tenant_id,
        subject=payload.subject,
        category=payload.category,
        priority=payload.priority,
        summary=payload.summary,
        request=request,
    )
    await session.commit()
    return created


@router.patch("/support/tickets/{ticket_id}", summary="Update support ticket status or resolution")
async def update_admin_support_ticket(
    ticket_id: UUID,
    payload: UpdateSupportTicketRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.SUPPORT_MANAGE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await admin_service.update_support_ticket(
        session,
        admin=admin,
        ticket_id=ticket_id,
        updates=payload.model_dump(exclude_none=True),
        request=request,
    )
    await session.commit()
    return updated


@router.get("/audit-logs", summary="Query immutable platform & admin audit logs")
async def get_admin_audit_logs(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.AUDIT_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    action_prefix: Annotated[str | None, Query()] = None,
    outcome: Annotated[str | None, Query()] = None,
    tenant_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=250)] = 100,
) -> dict[str, Any]:
    items = await admin_service.list_audit_logs(
        session,
        action_prefix=action_prefix,
        outcome=outcome,
        tenant_id=tenant_id,
        limit=limit,
    )
    return {"count": len(items), "items": items}


# ---------------------------------------------------------------------------
# 8. Operational Monitoring (10 Dimensions) & Automated Alerts
# ---------------------------------------------------------------------------


@router.get(
    "/monitoring",
    summary="10-dimension operational monitoring: backend, DB, Redis, jobs, Google/Gemini errors, syncs, latency, backlog & costs",
)
async def get_admin_operational_monitoring(
    _admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.MONITORING_READ))],
    settings: Annotated[Settings, Depends(get_settings)],
    db_manager: Annotated[Any, Depends(get_db_manager)],
    redis_manager: Annotated[Any, Depends(get_redis_manager)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await admin_service.get_operational_monitoring(
        session,
        settings=settings,
        db_manager=db_manager,
        redis_manager=redis_manager,
    )


@router.post(
    "/alerts/evaluate",
    summary="Evaluate live infrastructure, API, latency, backlog & cost thresholds and open alerts",
)
async def evaluate_admin_alerts(
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.MONITORING_READ))],
    settings: Annotated[Settings, Depends(get_settings)],
    db_manager: Annotated[Any, Depends(get_db_manager)],
    redis_manager: Annotated[Any, Depends(get_redis_manager)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await admin_service.evaluate_operational_alerts(
        session,
        settings=settings,
        db_manager=db_manager,
        redis_manager=redis_manager,
        admin=admin,
        request=request,
    )
    await session.commit()
    return result


@router.patch(
    "/alerts/{alert_id}",
    summary="Acknowledge or resolve an operational monitoring alert",
)
async def update_admin_alert(
    alert_id: UUID,
    payload: UpdateAlertRequest,
    request: Request,
    admin: Annotated[AdminPrincipal, Depends(require_admin_scope(AdminScope.MONITORING_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await admin_service.update_operational_alert(
        session,
        admin=admin,
        alert_id=alert_id,
        target_status=payload.status,
        note=payload.note,
        request=request,
    )
    await session.commit()
    return updated
