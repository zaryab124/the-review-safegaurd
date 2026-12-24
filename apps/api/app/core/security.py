"""Authentication & granular permission authorization dependencies.

Security invariants:
- NEVER trusts a tenant_id passed in an unverified frontend header or body.
- Verifies Bearer JWT signature, issuer, audience, and expiry.
- Verifies server-side `UserSession` is neither revoked nor expired.
- Verifies `User` is active and not soft-deleted.
- Verifies active `TenantMember` record in DB for `session.active_tenant_id`.
- Evaluates granular `Permission` grants (base role + custom grants - revocations).
- Binds PostgreSQL transaction-scoped `SET LOCAL app.current_tenant_id` via RLS.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

import jwt
import structlog
from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AuthenticationError, AuthorizationError, TenantContextError
from app.core.rbac import (
    ALL_PERMISSIONS,
    Permission,
    RoleName,
    parse_role,
    resolve_effective_permissions,
)
from app.db.base import utcnow
from app.db.models import Tenant, TenantMember, User, UserSession
from app.db.session import get_db_session, set_rls_tenant_context
from app.services.audit import record_audit_event


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@dataclass(frozen=True)
class RequestAuthContext:
    """Lightweight context used by Phase 0 health/context inspection endpoints."""

    tenant_id: UUID
    actor_user_id: UUID | None
    actor_email: str | None
    role: str
    auth_mode: Literal["jwt", "dev_adapter"]


@dataclass(frozen=True)
class AuthPrincipal:
    """Database-verified authenticated user, session, tenant, and granular permissions."""

    user_id: UUID
    session_id: UUID
    tenant_id: UUID | None
    email: str
    full_name: str | None
    role: RoleName
    permissions: frozenset[Permission]
    is_super_admin: bool
    email_verified: bool
    client_scope_ids: tuple[str, ...] = ()
    location_scope_ids: tuple[str, ...] = ()

    def has_permission(self, permission: Permission) -> bool:
        return self.is_super_admin or permission in self.permissions


def _parse_uuid(raw_value: str | None, field_name: str) -> UUID:
    if not raw_value:
        raise TenantContextError(f"Missing required {field_name}.")
    try:
        return UUID(raw_value)
    except ValueError as exc:
        raise TenantContextError(f"Invalid UUID provided for {field_name}.") from exc


def resolve_auth_context(
    settings: Annotated[Settings, Depends(get_settings)],
    authorization: Annotated[str | None, Header()] = None,
    x_dev_tenant_id: Annotated[str | None, Header(alias="X-Dev-Tenant-ID")] = None,
    x_dev_user_id: Annotated[str | None, Header(alias="X-Dev-User-ID")] = None,
    x_dev_user_email: Annotated[str | None, Header(alias="X-Dev-User-Email")] = None,
    x_dev_role: Annotated[str | None, Header(alias="X-Dev-Role")] = None,
) -> RequestAuthContext:
    """Phase 0 lightweight token/dev-header inspector for `/api/v1/platform/context`."""
    if authorization and authorization.startswith("Bearer "):
        token = authorization.removeprefix("Bearer ").strip()
        try:
            payload = jwt.decode(
                token,
                settings.auth_jwt_secret,
                algorithms=[settings.auth_jwt_algorithm],
                audience=settings.auth_jwt_audience,
                issuer=settings.auth_jwt_issuer,
            )
        except jwt.PyJWTError as exc:
            raise AuthenticationError(f"Invalid bearer token: {exc}") from exc

        tenant_id = _parse_uuid(
            payload.get("tenant_id") or payload.get("tid"), "JWT claim 'tenant_id'"
        )
        sub_raw = payload.get("sub")
        actor_user_id = _parse_uuid(sub_raw, "JWT claim 'sub'") if sub_raw else None
        raw_role = str(payload.get("role", "SUPPORT_AGENT"))
        try:
            parse_role(raw_role)
        except ValueError as exc:
            raise AuthorizationError(str(exc)) from exc

        context = RequestAuthContext(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_email=payload.get("email"),
            role=raw_role,
            auth_mode="jwt",
        )
        structlog.contextvars.bind_contextvars(
            tenant_id=str(context.tenant_id),
            actor_role=context.role,
            auth_mode=context.auth_mode,
        )
        return context

    if settings.auth_mode == "dev_adapter" and not settings.is_production:
        tenant_id = _parse_uuid(x_dev_tenant_id, "X-Dev-Tenant-ID header")
        actor_user_id = (
            _parse_uuid(x_dev_user_id, "X-Dev-User-ID header") if x_dev_user_id else None
        )
        raw_role = x_dev_role or "owner"
        try:
            parse_role(raw_role)
        except ValueError as exc:
            raise AuthorizationError(str(exc)) from exc

        context = RequestAuthContext(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_email=x_dev_user_email or "dev-operator@impact-enterprise.local",
            role=raw_role,
            auth_mode="dev_adapter",
        )
        structlog.contextvars.bind_contextvars(
            tenant_id=str(context.tenant_id),
            actor_role=context.role,
            auth_mode=context.auth_mode,
        )
        return context

    raise AuthenticationError(
        "Bearer JWT is required. Configure Auth.js integration or use AUTH_MODE=dev_adapter locally."
    )


async def resolve_authenticated_principal(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    authorization: Annotated[str | None, Header()] = None,
) -> AuthPrincipal:
    """Strictly verify Bearer JWT + server-side session + DB tenant membership + RLS context.

    NEVER trusts unverified frontend headers like `X-Tenant-ID`.
    """
    if not authorization or not authorization.startswith("Bearer "):
        raise AuthenticationError("Missing Bearer access token.")

    raw_token = authorization.removeprefix("Bearer ").strip()
    try:
        payload = jwt.decode(
            raw_token,
            settings.auth_jwt_secret,
            algorithms=[settings.auth_jwt_algorithm],
            audience=settings.auth_jwt_audience,
            issuer=settings.auth_jwt_issuer,
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Access token has expired.") from exc
    except jwt.PyJWTError as exc:
        raise AuthenticationError(f"Invalid access token: {exc}") from exc

    user_id = _parse_uuid(payload.get("sub"), "JWT claim 'sub'")
    session_id = _parse_uuid(payload.get("sid"), "JWT claim 'sid'")

    user_session = (
        await db.execute(
            select(UserSession).where(
                UserSession.id == session_id,
                UserSession.user_id == user_id,
            )
        )
    ).scalar_one_or_none()

    if user_session is None or user_session.revoked_at is not None:
        raise AuthenticationError("Session has been revoked or does not exist.")
    if _as_utc(user_session.expires_at) <= utcnow():
        raise AuthenticationError("Session has expired. Please sign in again.")

    user = (
        await db.execute(select(User).where(User.id == user_id))
    ).scalar_one_or_none()
    if user is None or user.deleted_at is not None or not user.is_active:
        raise AuthenticationError("User account is inactive or has been deleted.")

    # Reject any mismatched/forged tenant claim vs server-side session state
    token_tid = payload.get("tid") or payload.get("tenant_id")
    session_tid = str(user_session.active_tenant_id) if user_session.active_tenant_id else None
    if token_tid != session_tid:
        raise AuthenticationError("Token tenant binding no longer matches active session.")

    # Bind PostgreSQL RLS context for the remainder of the transaction
    await set_rls_tenant_context(
        db,
        user_session.active_tenant_id,
        user_id=user.id,
        is_super_admin=bool(user.is_super_admin),
    )

    client_scope_ids: tuple[str, ...] = ()
    location_scope_ids: tuple[str, ...] = ()

    if user.is_super_admin:
        role = RoleName.SUPER_ADMIN
        permissions = ALL_PERMISSIONS
    else:
        if user_session.active_tenant_id is None:
            raise AuthorizationError("No active tenant is bound to this session.")
        tenant_status = (
            await db.execute(
                select(Tenant.status).where(Tenant.id == user_session.active_tenant_id)
            )
        ).scalar_one_or_none()
        if tenant_status == "suspended":
            raise AuthorizationError(
                "This workspace has been suspended by Platform Administration."
            )
        membership = (
            await db.execute(
                select(TenantMember).where(
                    TenantMember.tenant_id == user_session.active_tenant_id,
                    TenantMember.user_id == user.id,
                    TenantMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        if membership is None:
            await record_audit_event(
                db,
                tenant_id=user_session.active_tenant_id,
                actor_user_id=user.id,
                action="auth.tenant_membership_denied",
                resource_type="tenant",
                resource_id=user_session.active_tenant_id,
                outcome="denied",
                request=request,
            )
            await db.commit()
            raise AuthorizationError("Active membership in the requested tenant is required.")

        role = parse_role(membership.role)
        permissions = resolve_effective_permissions(
            role=role,
            granted_permissions=membership.granted_permissions or (),
            revoked_permissions=membership.revoked_permissions or (),
            is_super_admin=False,
        )
        client_scope_ids = tuple(membership.client_scope_ids or ())
        location_scope_ids = tuple(membership.location_scope_ids or ())

    user_session.last_seen_at = utcnow()
    principal = AuthPrincipal(
        user_id=user.id,
        session_id=user_session.id,
        tenant_id=user_session.active_tenant_id,
        email=user.email,
        full_name=user.full_name,
        role=role,
        permissions=permissions,
        is_super_admin=bool(user.is_super_admin),
        email_verified=bool(user.email_verified),
        client_scope_ids=client_scope_ids,
        location_scope_ids=location_scope_ids,
    )
    structlog.contextvars.bind_contextvars(
        tenant_id=str(principal.tenant_id) if principal.tenant_id else None,
        actor_user_id=str(principal.user_id),
        actor_role=principal.role.value,
        is_super_admin=principal.is_super_admin,
    )
    return principal


def require_permission(*required: Permission):
    """Granular permission guard — enforces explicit permissions, not bare role strings."""

    async def _guard(
        request: Request,
        principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
        db: Annotated[AsyncSession, Depends(get_db_session)],
    ) -> AuthPrincipal:
        missing = [perm for perm in required if not principal.has_permission(perm)]
        if missing:
            missing_names = [p.value for p in missing]
            await record_audit_event(
                db,
                tenant_id=principal.tenant_id,
                actor_user_id=principal.user_id,
                action="rbac.permission_denied",
                resource_type="endpoint",
                resource_id=request.url.path,
                outcome="denied",
                request=request,
                details={
                    "role": principal.role.value,
                    "missing_permissions": missing_names,
                },
            )
            await db.commit()
            raise AuthorizationError(
                f"Missing required permission(s): {', '.join(missing_names)}."
            )
        return principal

    return _guard


def require_tenant_scope(
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
) -> UUID:
    if principal.tenant_id is None:
        raise TenantContextError("An active tenant context is required for this endpoint.")
    return principal.tenant_id
