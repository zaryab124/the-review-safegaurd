"""Versioned Tenant Members API with strict role-escalation & IDOR protection."""
from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, AuthorizationError, ResourceNotFoundError
from app.core.rbac import (
    Permission,
    RoleName,
    can_assign_role_and_permissions,
    parse_permissions,
    parse_role,
    resolve_effective_permissions,
)
from app.core.security import AuthPrincipal, require_permission
from app.db.base import utcnow
from app.db.models import TenantMember, User
from app.db.session import get_db_session
from app.services.audit import record_audit_event

router = APIRouter(prefix="/members", tags=["Tenant Members"])


class InviteMemberRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    role: RoleName = RoleName.ANALYST
    granted_permissions: list[str] = Field(default_factory=list)
    revoked_permissions: list[str] = Field(default_factory=list)
    client_scope_ids: list[str] = Field(default_factory=list)
    location_scope_ids: list[str] = Field(default_factory=list)


class UpdateMemberRequest(BaseModel):
    role: RoleName | None = None
    granted_permissions: list[str] | None = None
    revoked_permissions: list[str] | None = None
    client_scope_ids: list[str] | None = None
    location_scope_ids: list[str] | None = None
    status: str | None = Field(default=None, pattern="^(invited|active|suspended)$")


def _serialize_member(member: TenantMember, user: User) -> dict[str, Any]:
    role = parse_role(member.role)
    effective = resolve_effective_permissions(
        role=role,
        granted_permissions=member.granted_permissions or (),
        revoked_permissions=member.revoked_permissions or (),
        is_super_admin=bool(user.is_super_admin),
    )
    return {
        "id": str(member.id),
        "tenant_id": str(member.tenant_id),
        "user_id": str(member.user_id),
        "email": user.email,
        "full_name": user.full_name,
        "role": member.role,
        "status": member.status,
        "granted_permissions": member.granted_permissions or [],
        "revoked_permissions": member.revoked_permissions or [],
        "effective_permissions": sorted(p.value for p in effective),
        "client_scope_ids": member.client_scope_ids or [],
        "location_scope_ids": member.location_scope_ids or [],
        "joined_at": member.joined_at.isoformat() if member.joined_at else None,
        "created_at": member.created_at.isoformat(),
    }


@router.get("", summary="List members of the active tenant")
async def list_members(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.MEMBERS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    stmt = (
        select(TenantMember, User)
        .join(User, User.id == TenantMember.user_id)
        .where(TenantMember.tenant_id == principal.tenant_id)
        .order_by(TenantMember.created_at.asc())
    )
    rows = (await db.execute(stmt)).all()
    return {"items": [_serialize_member(m, u) for m, u in rows]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Invite or add a member to the active tenant")
async def invite_member(
    payload: InviteMemberRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.MEMBERS_INVITE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("An active tenant is required to invite members.")

    try:
        granted = parse_permissions(payload.granted_permissions)
        parse_permissions(payload.revoked_permissions)
    except ValueError as exc:
        raise AppError(
            code="INVALID_PERMISSION", message=str(exc), status_code=status.HTTP_400_BAD_REQUEST
        ) from exc

    allowed, reason = can_assign_role_and_permissions(
        actor_role=principal.role,
        actor_permissions=principal.permissions,
        actor_is_super_admin=principal.is_super_admin,
        target_role=payload.role,
        target_granted_permissions=granted,
        is_self=False,
    )
    if not allowed:
        await record_audit_event(
            db,
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="rbac.escalation_blocked",
            resource_type="tenant_member",
            resource_id=str(payload.email),
            outcome="denied",
            request=request,
            details={"attempted_role": payload.role.value, "reason": reason},
        )
        await db.commit()
        raise AuthorizationError(reason or "Role escalation is not permitted.")

    normalized_email = str(payload.email).strip().lower()
    user = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if user is None:
        user = User(
            email=normalized_email,
            full_name=payload.full_name.strip(),
            auth_provider="email",
            is_active=True,
            email_verified=False,
        )
        db.add(user)
        await db.flush()

    existing = (
        await db.execute(
            select(TenantMember).where(
                TenantMember.tenant_id == principal.tenant_id,
                TenantMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            code="MEMBER_ALREADY_EXISTS",
            message="This user is already a member of the active tenant.",
            status_code=status.HTTP_409_CONFLICT,
        )

    member = TenantMember(
        tenant_id=principal.tenant_id,
        user_id=user.id,
        role=payload.role.value,
        granted_permissions=sorted(p.value for p in granted),
        revoked_permissions=sorted(set(payload.revoked_permissions)),
        client_scope_ids=payload.client_scope_ids,
        location_scope_ids=payload.location_scope_ids,
        status="active",
        invited_by_user_id=principal.user_id,
        joined_at=utcnow(),
    )
    db.add(member)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="member.invited",
        resource_type="tenant_member",
        resource_id=member.id,
        request=request,
        details={"email": user.email, "role": member.role},
    )
    await db.commit()
    return _serialize_member(member, user)


@router.patch("/{member_id}", summary="Update member role or granular permissions")
async def update_member(
    member_id: UUID,
    payload: UpdateMemberRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.MEMBERS_UPDATE_ROLE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    row = (
        await db.execute(
            select(TenantMember, User)
            .join(User, User.id == TenantMember.user_id)
            .where(
                TenantMember.id == member_id,
                TenantMember.tenant_id == principal.tenant_id,
            )
        )
    ).one_or_none()
    if row is None:
        raise ResourceNotFoundError("TenantMember", str(member_id))

    member, user = row
    next_role = payload.role or parse_role(member.role)
    raw_grants = (
        payload.granted_permissions
        if payload.granted_permissions is not None
        else (member.granted_permissions or [])
    )
    raw_revokes = (
        payload.revoked_permissions
        if payload.revoked_permissions is not None
        else (member.revoked_permissions or [])
    )

    try:
        granted = parse_permissions(raw_grants)
        parse_permissions(raw_revokes)
    except ValueError as exc:
        raise AppError(
            code="INVALID_PERMISSION", message=str(exc), status_code=status.HTTP_400_BAD_REQUEST
        ) from exc

    allowed, reason = can_assign_role_and_permissions(
        actor_role=principal.role,
        actor_permissions=principal.permissions,
        actor_is_super_admin=principal.is_super_admin,
        target_role=next_role,
        target_granted_permissions=granted,
        target_existing_role=parse_role(member.role),
        is_self=(member.user_id == principal.user_id),
    )
    if not allowed:
        await record_audit_event(
            db,
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="rbac.escalation_blocked",
            resource_type="tenant_member",
            resource_id=member.id,
            outcome="denied",
            request=request,
            details={"attempted_role": next_role.value, "reason": reason},
        )
        await db.commit()
        raise AuthorizationError(reason or "Privilege escalation blocked.")

    member.role = next_role.value
    member.granted_permissions = sorted(p.value for p in granted)
    member.revoked_permissions = sorted(set(raw_revokes))
    if payload.client_scope_ids is not None:
        member.client_scope_ids = payload.client_scope_ids
    if payload.location_scope_ids is not None:
        member.location_scope_ids = payload.location_scope_ids
    if payload.status is not None:
        member.status = payload.status

    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="member.updated",
        resource_type="tenant_member",
        resource_id=member.id,
        request=request,
        details={"role": member.role, "status": member.status},
    )
    await db.commit()
    return _serialize_member(member, user)


@router.delete("/{member_id}", summary="Remove a member from the active tenant")
async def delete_member(
    member_id: UUID,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.MEMBERS_REMOVE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    member = (
        await db.execute(
            select(TenantMember).where(
                TenantMember.id == member_id,
                TenantMember.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise ResourceNotFoundError("TenantMember", str(member_id))
    if member.user_id == principal.user_id:
        raise AppError(
            code="CANNOT_REMOVE_SELF",
            message="Use account deletion or transfer ownership before leaving the tenant.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    await db.delete(member)
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="member.removed",
        resource_type="tenant_member",
        resource_id=member_id,
        request=request,
    )
    await db.commit()
    return {"deleted": True, "member_id": str(member_id)}
