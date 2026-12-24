"""Versioned Authentication, Session, Verification, Reset, and Google Sign-In endpoints."""
from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AuthorizationError
from app.core.rbac import RoleName, TenantType
from app.core.security import AuthPrincipal, resolve_authenticated_principal
from app.db.models import TenantMember, User, UserSession
from app.db.session import get_db_session
from app.services import auth_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/auth", tags=["Authentication"])


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    organization_name: str = Field(min_length=2, max_length=140)
    tenant_type: TenantType = TenantType.INDIVIDUAL_BUSINESS


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(BaseModel):
    refresh_token: str = Field(min_length=16, max_length=256)


class VerifyEmailConfirmRequest(BaseModel):
    token: str = Field(min_length=16, max_length=256)


class PasswordResetRequestBody(BaseModel):
    email: EmailStr


class PasswordResetConfirmBody(BaseModel):
    token: str = Field(min_length=16, max_length=256)
    new_password: str = Field(min_length=8, max_length=128)


class GoogleSignInCallbackRequest(BaseModel):
    state: str = Field(min_length=16, max_length=256)
    code: str | None = None
    dev_email: EmailStr | None = None
    dev_full_name: str | None = None
    dev_google_sub: str | None = None


class SwitchTenantRequest(BaseModel):
    tenant_id: UUID


@router.post("/register", status_code=status.HTTP_201_CREATED, summary="Register user and initial tenant")
async def register(
    payload: RegisterRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await auth_service.register_email_user(
        db,
        settings=settings,
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name,
        organization_name=payload.organization_name,
        tenant_type=payload.tenant_type,
        request=request,
    )
    await db.commit()
    return result


@router.post("/login", summary="Authenticate with email and password")
async def login(
    payload: LoginRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    try:
        result = await auth_service.login_email_user(
            db,
            settings=settings,
            email=str(payload.email),
            password=payload.password,
            request=request,
        )
        await db.commit()
        return result
    except Exception:
        await db.commit()
        raise


@router.post("/refresh", summary="Rotate refresh token and issue fresh access token")
async def refresh(
    payload: RefreshRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await auth_service.refresh_user_session(
        db,
        settings=settings,
        raw_refresh_token=payload.refresh_token,
        request=request,
    )
    await db.commit()
    return result


@router.post("/logout", summary="Revoke current authenticated session")
async def logout(
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    await auth_service.revoke_session(
        db,
        session_id=principal.session_id,
        actor_user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        request=request,
    )
    await db.commit()
    return {"logged_out": True, "session_id": str(principal.session_id)}


@router.post("/logout-all", summary="Revoke all sessions for current user")
async def logout_all(
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    revoked = await auth_service.revoke_all_user_sessions(
        db,
        user_id=principal.user_id,
        tenant_id=principal.tenant_id,
        request=request,
    )
    await db.commit()
    return {"logged_out_all": True, "revoked_sessions": revoked}


@router.post("/verify-email/request", summary="Issue email verification token")
async def verify_email_request(
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    user = (
        await db.execute(select(User).where(User.id == principal.user_id))
    ).scalar_one()
    res = await auth_service.request_email_verification(
        db, settings=settings, user=user, request=request
    )
    await db.commit()
    return res


@router.post("/verify-email/confirm", summary="Confirm email verification token")
async def verify_email_confirm(
    payload: VerifyEmailConfirmRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    res = await auth_service.confirm_email_verification(
        db, raw_token=payload.token, request=request
    )
    await db.commit()
    return res


@router.post("/password-reset/request", summary="Request password reset token")
async def password_reset_request(
    payload: PasswordResetRequestBody,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    res = await auth_service.request_password_reset(
        db, settings=settings, email=str(payload.email), request=request
    )
    await db.commit()
    return res


@router.post("/password-reset/confirm", summary="Confirm password reset and revoke active sessions")
async def password_reset_confirm(
    payload: PasswordResetConfirmBody,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    res = await auth_service.confirm_password_reset(
        db,
        raw_token=payload.token,
        new_password=payload.new_password,
        request=request,
    )
    await db.commit()
    return res


@router.get(
    "/oauth/google/start",
    summary="Start Google Sign-In OAuth (identity scopes only, separate from GBP)",
)
async def google_signin_start(
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    res = await auth_service.start_google_signin_oauth(db, settings=settings)
    await db.commit()
    return res


@router.post(
    "/oauth/google/callback",
    summary="Complete Google Sign-In OAuth callback",
)
async def google_signin_callback(
    payload: GoogleSignInCallbackRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    res = await auth_service.complete_google_signin_oauth(
        db,
        settings=settings,
        state=payload.state,
        code=payload.code,
        dev_email=str(payload.dev_email) if payload.dev_email else None,
        dev_full_name=payload.dev_full_name,
        dev_google_sub=payload.dev_google_sub,
        request=request,
    )
    await db.commit()
    return res


@router.get("/sessions", summary="List sessions for the authenticated user")
async def list_sessions(
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(UserSession)
            .where(UserSession.user_id == principal.user_id)
            .order_by(UserSession.created_at.desc())
        )
    ).scalars().all()
    return {
        "items": [
            {
                "id": str(row.id),
                "active_tenant_id": str(row.active_tenant_id) if row.active_tenant_id else None,
                "auth_method": row.auth_method,
                "ip_address": row.ip_address,
                "is_current": row.id == principal.session_id,
                "revoked": row.revoked_at is not None,
                "expires_at": row.expires_at.isoformat(),
                "last_seen_at": row.last_seen_at.isoformat(),
            }
            for row in rows
        ]
    }


@router.post(
    "/switch-tenant",
    summary="Switch active session tenant after verifying DB membership",
)
async def switch_tenant(
    payload: SwitchTenantRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    # Never trust an unverified frontend tenant_id: confirm active membership in DB
    membership = (
        await db.execute(
            select(TenantMember).where(
                TenantMember.tenant_id == payload.tenant_id,
                TenantMember.user_id == principal.user_id,
                TenantMember.status == "active",
            )
        )
    ).scalar_one_or_none()
    if membership is None and not principal.is_super_admin:
        await record_audit_event(
            db,
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="auth.switch_tenant_denied",
            resource_type="tenant",
            resource_id=payload.tenant_id,
            outcome="denied",
            request=request,
        )
        await db.commit()
        raise AuthorizationError("You do not hold an active membership in the requested tenant.")

    session_obj = (
        await db.execute(select(UserSession).where(UserSession.id == principal.session_id))
    ).scalar_one()
    user = (
        await db.execute(select(User).where(User.id == principal.user_id))
    ).scalar_one()

    next_role = (
        RoleName.SUPER_ADMIN
        if principal.is_super_admin
        else RoleName(membership.role)  # type: ignore[union-attr]
    )
    session_obj.active_tenant_id = payload.tenant_id
    access_token, expires_in = auth_service.issue_access_token(
        settings=settings,
        user=user,
        session_obj=session_obj,
        tenant_id=payload.tenant_id,
        role=next_role,
    )

    await record_audit_event(
        db,
        tenant_id=payload.tenant_id,
        actor_user_id=principal.user_id,
        action="auth.switch_tenant",
        resource_type="tenant",
        resource_id=payload.tenant_id,
        request=request,
        details={"role": next_role.value},
    )
    await db.commit()
    return {
        "access_token": access_token,
        "token_type": "bearer",
        "expires_in": expires_in,
        "active_tenant_id": str(payload.tenant_id),
        "role": next_role.value,
    }
