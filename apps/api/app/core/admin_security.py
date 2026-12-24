"""Separate Privileged Platform Admin Authorization & Least-Privilege Scope Guards (Phase 10).

Security invariants:
- Privileged admin endpoints NEVER accept standard tenant JWTs signed with `AUTH_JWT_SECRET`.
- Admins must perform step-up re-authentication (`POST /api/v1/admin/auth/elevate`) with
  explicit justification and least-privilege scopes to obtain a short-lived token signed
  with `ADMIN_JWT_SECRET` and bound to `aud=ai-reviewguard-admin`.
- Every denied elevation, rejected token, or missing scope writes an immutable AuditLog row.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any
from uuid import UUID, uuid4

import jwt
import structlog
from fastapi import Depends, Header, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import verify_password
from app.core.errors import AppError, AuthenticationError, AuthorizationError
from app.db.base import utcnow
from app.db.models import User, UserSession
from app.db.session import get_db_session, set_rls_tenant_context
from app.services.audit import record_audit_event


class AdminScope(StrEnum):
    OVERVIEW_READ = "admin:overview:read"
    USERS_MANAGE = "admin:users:manage"
    TENANTS_MANAGE = "admin:tenants:manage"
    BILLING_MANAGE = "admin:billing:manage"
    INTEGRATIONS_MANAGE = "admin:integrations:manage"
    PROMPTS_MANAGE = "admin:prompts:manage"
    POLICIES_MANAGE = "admin:policies:manage"
    SUPPORT_MANAGE = "admin:support:manage"
    MONITORING_READ = "admin:monitoring:read"
    AUDIT_READ = "admin:audit:read"
    EMERGENCY_ACT = "admin:emergency:act"


ALL_ADMIN_SCOPES: frozenset[AdminScope] = frozenset(AdminScope)


@dataclass(frozen=True)
class AdminPrincipal:
    user_id: UUID
    session_id: UUID
    email: str
    full_name: str | None
    scopes: frozenset[AdminScope]
    elevation_reason: str

    def has_scope(self, scope: AdminScope) -> bool:
        return scope in self.scopes


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=UTC)


async def elevate_admin_session(
    db: AsyncSession,
    *,
    settings: Settings,
    user_id: UUID,
    session_id: UUID,
    password: str,
    requested_scopes: list[str],
    reason: str,
    request: Request | None = None,
) -> dict[str, Any]:
    """Step-up re-authentication issuing a separate short-lived privileged admin JWT."""
    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if (
        user is None
        or user.deleted_at is not None
        or not user.is_active
        or not user.is_super_admin
    ):
        await record_audit_event(
            db,
            tenant_id=None,
            actor_user_id=user_id,
            action="admin.elevation_denied",
            resource_type="admin_session",
            resource_id=str(session_id),
            outcome="denied",
            request=request,
            details={"reason": "not_super_admin_or_inactive"},
        )
        raise AuthorizationError("Privileged admin elevation requires an active SUPER_ADMIN account.")

    if not user.password_hash or not verify_password(password, user.password_hash):
        await record_audit_event(
            db,
            tenant_id=None,
            actor_user_id=user.id,
            action="admin.elevation_denied",
            resource_type="admin_session",
            resource_id=str(session_id),
            outcome="denied",
            request=request,
            details={"reason": "invalid_step_up_password"},
        )
        raise AuthenticationError("Step-up password verification failed for admin elevation.")

    # Parse least-privilege scopes (never default to wildcard unless explicitly requested)
    if not requested_scopes:
        raise AppError(
            code="ADMIN_SCOPES_REQUIRED",
            message="At least one least-privilege admin scope must be explicitly requested.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    parsed_scopes: list[AdminScope] = []
    for raw in requested_scopes:
        try:
            parsed_scopes.append(AdminScope(raw))
        except ValueError as exc:
            raise AppError(
                code="INVALID_ADMIN_SCOPE",
                message=f"Unknown admin scope '{raw}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

    now = utcnow()
    ttl = timedelta(minutes=settings.admin_token_ttl_minutes)
    exp = now + ttl
    unique_scopes = sorted({s.value for s in parsed_scopes})
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "sid": str(session_id),
        "email": user.email,
        "token_kind": "privileged_admin",
        "admin_scopes": unique_scopes,
        "elevation_reason": reason.strip(),
        "jti": str(uuid4()),
        "iss": settings.auth_jwt_issuer,
        "aud": settings.admin_jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    admin_token = jwt.encode(
        payload,
        settings.admin_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )

    await record_audit_event(
        db,
        tenant_id=None,
        actor_user_id=user.id,
        action="admin.session_elevated",
        resource_type="admin_session",
        resource_id=str(session_id),
        outcome="success",
        request=request,
        details={
            "scopes": unique_scopes,
            "reason": reason.strip(),
            "expires_at": exp.isoformat(),
        },
    )

    return {
        "admin_access_token": admin_token,
        "token_type": "bearer",
        "audience": settings.admin_jwt_audience,
        "expires_in": int(ttl.total_seconds()),
        "expires_at": exp.isoformat(),
        "scopes": unique_scopes,
        "elevation_reason": reason.strip(),
    }


async def resolve_privileged_admin(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    x_admin_authorization: Annotated[str | None, Header(alias="X-Admin-Authorization")] = None,
    authorization: Annotated[str | None, Header()] = None,
) -> AdminPrincipal:
    """Strictly verify separate privileged admin JWT signed with ADMIN_JWT_SECRET."""
    raw_header = x_admin_authorization or authorization
    if not raw_header or not raw_header.startswith("Bearer "):
        raise AppError(
            code="ADMIN_ELEVATION_REQUIRED",
            message="Privileged admin bearer token is required. Call POST /api/v1/admin/auth/elevate first.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    raw_token = raw_header.removeprefix("Bearer ").strip()

    try:
        payload = jwt.decode(
            raw_token,
            settings.admin_jwt_secret,
            algorithms=[settings.auth_jwt_algorithm],
            audience=settings.admin_jwt_audience,
            issuer=settings.auth_jwt_issuer,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Privileged admin token has expired. Please re-elevate.") from exc
    except jwt.PyJWTError as exc:
        await record_audit_event(
            db,
            tenant_id=None,
            actor_user_id=None,
            action="admin.auth_rejected",
            resource_type="endpoint",
            resource_id=request.url.path,
            outcome="denied",
            request=request,
            details={"reason": "invalid_admin_token_or_standard_tenant_jwt_rejected"},
        )
        await db.commit()
        raise AppError(
            code="ADMIN_ELEVATION_REQUIRED",
            message=(
                "Standard tenant tokens cannot access privileged platform admin routes. "
                "Obtain a separate elevated admin token."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        ) from exc

    if payload.get("token_kind") != "privileged_admin":
        raise AppError(
            code="ADMIN_ELEVATION_REQUIRED",
            message="Token is not a valid privileged admin token.",
            status_code=status.HTTP_403_FORBIDDEN,
        )

    user_id = UUID(str(payload["sub"]))
    session_id = UUID(str(payload["sid"]))

    user_session = (
        await db.execute(
            select(UserSession).where(
                UserSession.id == session_id, UserSession.user_id == user_id
            )
        )
    ).scalar_one_or_none()
    if (
        user_session is None
        or user_session.revoked_at is not None
        or _as_utc(user_session.expires_at) <= utcnow()
    ):
        raise AuthenticationError("Underlying admin session has expired or been revoked.")

    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if (
        user is None
        or user.deleted_at is not None
        or not user.is_active
        or not user.is_super_admin
    ):
        raise AuthorizationError("Admin privileges have been revoked or account is inactive.")

    scopes = frozenset(
        AdminScope(s)
        for s in payload.get("admin_scopes", [])
        if s in AdminScope._value2member_map_
    )

    await set_rls_tenant_context(db, None, user_id=user.id, is_super_admin=True)
    structlog.contextvars.bind_contextvars(
        actor_user_id=str(user.id),
        actor_role="SUPER_ADMIN_ELEVATED",
        admin_scopes=sorted(s.value for s in scopes),
    )
    return AdminPrincipal(
        user_id=user.id,
        session_id=user_session.id,
        email=user.email,
        full_name=user.full_name,
        scopes=scopes,
        elevation_reason=str(payload.get("elevation_reason", "")),
    )


def require_admin_scope(*required: AdminScope):
    """Enforce least-privilege admin scopes on privileged endpoints with strict audit logging."""

    async def _guard(
        request: Request,
        admin: Annotated[AdminPrincipal, Depends(resolve_privileged_admin)],
        db: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> AdminPrincipal:
        missing = [scope for scope in required if not admin.has_scope(scope)]
        if missing:
            missing_vals = [s.value for s in missing]
            await record_audit_event(
                db,
                tenant_id=None,
                actor_user_id=admin.user_id,
                action="admin.scope_denied",
                resource_type="endpoint",
                resource_id=request.url.path,
                outcome="denied",
                request=request,
                details={
                    "missing_scopes": missing_vals,
                    "granted_scopes": sorted(s.value for s in admin.scopes),
                },
            )
            await db.commit()
            raise AppError(
                code="ADMIN_SCOPE_DENIED",
                message=f"Least-privilege admin token lacks required scope(s): {', '.join(missing_vals)}.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        return admin

    return _guard
