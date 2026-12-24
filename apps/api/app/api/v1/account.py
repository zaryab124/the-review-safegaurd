"""Versioned self-service Account Management endpoints (profile, password, deletion)."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import hash_password, verify_password
from app.core.errors import AppError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.base import utcnow
from app.db.models import Tenant, TenantMember, User, UserSession
from app.db.session import get_db_session
from app.services import auth_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/account", tags=["Account Management"])


class UpdateAccountRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    timezone: str | None = Field(default=None, min_length=2, max_length=64)
    avatar_url: str | None = Field(default=None, max_length=500)


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class DeleteAccountRequest(BaseModel):
    confirm_phrase: str = Field(min_length=1, max_length=40)


@router.get("", summary="Get authenticated user's profile and memberships")
async def get_account(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.ACCOUNT_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    user = (
        await db.execute(select(User).where(User.id == principal.user_id))
    ).scalar_one()
    memberships = (
        await db.execute(
            select(TenantMember, Tenant)
            .join(Tenant, Tenant.id == TenantMember.tenant_id)
            .where(TenantMember.user_id == principal.user_id)
        )
    ).all()
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "email_verified": user.email_verified,
        "is_super_admin": user.is_super_admin,
        "auth_provider": user.auth_provider,
        "google_signin_linked": bool(user.google_signin_sub),
        "timezone": user.timezone,
        "avatar_url": user.avatar_url,
        "active_tenant_id": str(principal.tenant_id) if principal.tenant_id else None,
        "active_role": principal.role.value,
        "effective_permissions": sorted(p.value for p in principal.permissions),
        "memberships": [
            {
                "tenant_id": str(tenant.id),
                "tenant_name": tenant.name,
                "tenant_type": tenant.tenant_type,
                "role": member.role,
                "status": member.status,
            }
            for member, tenant in memberships
        ],
    }


@router.patch("", summary="Update authenticated user's account settings")
async def update_account(
    payload: UpdateAccountRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.ACCOUNT_UPDATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    user = (
        await db.execute(select(User).where(User.id == principal.user_id))
    ).scalar_one()
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.timezone is not None:
        user.timezone = payload.timezone.strip()
    if payload.avatar_url is not None:
        user.avatar_url = payload.avatar_url

    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="account.updated",
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    await db.commit()
    return {
        "id": str(user.id),
        "email": user.email,
        "full_name": user.full_name,
        "timezone": user.timezone,
        "avatar_url": user.avatar_url,
    }


@router.post("/change-password", summary="Change password and revoke other active sessions")
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.ACCOUNT_UPDATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    user = (
        await db.execute(select(User).where(User.id == principal.user_id))
    ).scalar_one()
    if not user.password_hash or not verify_password(payload.current_password, user.password_hash):
        raise AppError(
            code="INVALID_CURRENT_PASSWORD",
            message="Current password is incorrect.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user.password_hash = hash_password(payload.new_password)
    other_sessions = (
        await db.execute(
            select(UserSession).where(
                UserSession.user_id == user.id,
                UserSession.id != principal.session_id,
                UserSession.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    now = utcnow()
    for sess in other_sessions:
        sess.revoked_at = now

    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="account.password_changed",
        resource_type="user",
        resource_id=user.id,
        request=request,
        details={"revoked_other_sessions": len(other_sessions)},
    )
    await db.commit()
    return {"password_changed": True, "revoked_other_sessions": len(other_sessions)}


@router.delete("", summary="Delete account, anonymize PII, and revoke all sessions")
async def delete_account(
    payload: DeleteAccountRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.ACCOUNT_DELETE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if payload.confirm_phrase != "DELETE":
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message="confirm_phrase must equal 'DELETE' to delete the account.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    user = (
        await db.execute(select(User).where(User.id == principal.user_id))
    ).scalar_one()

    now = utcnow()
    user.is_active = False
    user.deleted_at = now
    user.password_hash = None
    user.google_signin_sub = None
    user.full_name = "Deleted User"
    user.email = f"deleted-{user.id.hex}@anonymized.local"

    revoked_sessions = await auth_service.revoke_all_user_sessions(
        db,
        user_id=user.id,
        tenant_id=principal.tenant_id,
        action="account.deleted",
        request=request,
    )
    await db.commit()
    return {
        "deleted": True,
        "user_id": str(user.id),
        "revoked_sessions": revoked_sessions,
    }
