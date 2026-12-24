"""Versioned Multi-Tenant workspace endpoints with strict ownership validation."""
from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthorizationError, ResourceNotFoundError
from app.core.rbac import Permission, RoleName, TenantType
from app.core.security import (
    AuthPrincipal,
    require_permission,
    resolve_authenticated_principal,
)
from app.db.base import utcnow
from app.db.models import Subscription, Tenant, TenantMember
from app.db.session import get_db_session
from app.services.audit import record_audit_event
from app.services.auth_service import _unique_tenant_slug

router = APIRouter(prefix="/tenants", tags=["Tenants"])


class CreateTenantRequest(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    tenant_type: TenantType = TenantType.INDIVIDUAL_BUSINESS
    parent_tenant_id: UUID | None = None
    plan_tier: str = Field(default="starter", max_length=40)


class UpdateTenantRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    settings: dict[str, Any] | None = None
    white_label_settings: dict[str, Any] | None = None


def _serialize_tenant(tenant: Tenant, role: str | None = None) -> dict[str, Any]:
    return {
        "id": str(tenant.id),
        "slug": tenant.slug,
        "name": tenant.name,
        "tenant_type": tenant.tenant_type,
        "parent_tenant_id": str(tenant.parent_tenant_id) if tenant.parent_tenant_id else None,
        "status": tenant.status,
        "plan_tier": tenant.plan_tier,
        "settings": tenant.settings,
        "white_label_settings": tenant.white_label_settings,
        "membership_role": role,
        "created_at": tenant.created_at.isoformat(),
        "updated_at": tenant.updated_at.isoformat(),
    }


@router.get("", summary="List tenants accessible to the authenticated user")
async def list_tenants(
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.is_super_admin:
        tenants = (await db.execute(select(Tenant).order_by(Tenant.created_at.desc()))).scalars().all()
        return {"items": [_serialize_tenant(t, RoleName.SUPER_ADMIN.value) for t in tenants]}

    stmt = (
        select(Tenant, TenantMember.role)
        .join(TenantMember, TenantMember.tenant_id == Tenant.id)
        .where(
            TenantMember.user_id == principal.user_id,
            TenantMember.status == "active",
        )
        .order_by(Tenant.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    return {"items": [_serialize_tenant(t, role) for t, role in rows]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a new tenant workspace")
async def create_tenant(
    payload: CreateTenantRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.TENANTS_CREATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if payload.tenant_type == TenantType.PLATFORM_ADMIN and not principal.is_super_admin:
        raise AuthorizationError("Only SUPER_ADMIN can create platform_admin tenants.")

    parent_id = payload.parent_tenant_id
    if parent_id is not None and not principal.is_super_admin and parent_id != principal.tenant_id:
        raise AuthorizationError("Cannot link a child tenant to an unowned parent tenant.")

    slug = await _unique_tenant_slug(db, payload.name)
    tenant = Tenant(
        name=payload.name.strip(),
        slug=slug,
        tenant_type=payload.tenant_type.value,
        parent_tenant_id=parent_id,
        status="active",
        plan_tier=payload.plan_tier,
    )
    db.add(tenant)
    await db.flush()

    owner_role = (
        RoleName.AGENCY_OWNER
        if payload.tenant_type == TenantType.MARKETING_AGENCY
        else RoleName.BUSINESS_OWNER
    )
    db.add(
        TenantMember(
            tenant_id=tenant.id,
            user_id=principal.user_id,
            role=owner_role.value,
            status="active",
            joined_at=utcnow(),
        )
    )
    db.add(
        Subscription(
            tenant_id=tenant.id,
            plan_tier=payload.plan_tier,
            status="trialing",
        )
    )
    await record_audit_event(
        db,
        tenant_id=tenant.id,
        actor_user_id=principal.user_id,
        action="tenant.created",
        resource_type="tenant",
        resource_id=tenant.id,
        request=request,
        details={"tenant_type": tenant.tenant_type},
    )
    await db.commit()
    return _serialize_tenant(tenant, owner_role.value)


@router.get("/current", summary="Get active session tenant details")
async def get_current_tenant(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.TENANTS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise ResourceNotFoundError("Tenant")
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(principal.tenant_id))
    return _serialize_tenant(tenant, principal.role.value)


@router.patch("/current", summary="Update active session tenant settings")
async def update_current_tenant(
    payload: UpdateTenantRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.TENANTS_UPDATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise ResourceNotFoundError("Tenant")
    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(principal.tenant_id))

    if payload.name is not None:
        tenant.name = payload.name.strip()
    if payload.settings is not None:
        tenant.settings = {**tenant.settings, **payload.settings}
    if payload.white_label_settings is not None:
        tenant.white_label_settings = {
            **tenant.white_label_settings,
            **payload.white_label_settings,
        }

    await record_audit_event(
        db,
        tenant_id=tenant.id,
        actor_user_id=principal.user_id,
        action="tenant.updated",
        resource_type="tenant",
        resource_id=tenant.id,
        request=request,
    )
    await db.commit()
    return _serialize_tenant(tenant, principal.role.value)


@router.get("/{tenant_id}", summary="Get tenant by ID (strictly validates ownership/membership)")
async def get_tenant_by_id(
    tenant_id: UUID,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if not principal.is_super_admin and tenant_id != principal.tenant_id:
        await record_audit_event(
            db,
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="tenant.cross_tenant_access_denied",
            resource_type="tenant",
            resource_id=tenant_id,
            outcome="denied",
            request=request,
        )
        await db.commit()
        raise AuthorizationError("Cross-tenant access denied.")

    tenant = (
        await db.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    if tenant is None:
        raise ResourceNotFoundError("Tenant", str(tenant_id))
    return _serialize_tenant(tenant, principal.role.value)
