"""Production authentication, session lifecycle, token management, and OAuth services.

Enforces strict separation between:
1. Google Sign-In OAuth (`purpose="google_signin"`, scopes: `openid email profile`)
2. Google Business Profile Integration OAuth (`purpose="google_business_profile"`,
   scopes: `https://www.googleapis.com/auth/business.manage`)
"""
from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

import httpx
import jwt
from fastapi import Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import (
    CredentialEncryptor,
    generate_opaque_token,
    hash_password,
    hash_token,
    verify_password,
)
from app.core.errors import AppError, AuthenticationError, AuthorizationError
from app.core.rbac import RoleName, TenantType
from app.db.base import utcnow
from app.db.models import (
    AuthToken,
    Integration,
    Subscription,
    Tenant,
    TenantMember,
    User,
    UserSession,
)
from app.db.session import set_rls_tenant_context
from app.services.audit import record_audit_event

GOOGLE_SIGNIN_SCOPES = ["openid", "email", "profile"]
GOOGLE_GBP_SCOPES = ["https://www.googleapis.com/auth/business.manage"]


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^a-z0-9]+", "-", value.strip().lower()).strip("-")
    return cleaned[:48] or f"workspace-{uuid4().hex[:6]}"


def issue_access_token(
    *,
    settings: Settings,
    user: User,
    session_obj: UserSession,
    tenant_id: UUID | None,
    role: RoleName,
    expires_delta: timedelta | None = None,
) -> tuple[str, int]:
    ttl = expires_delta or timedelta(minutes=settings.access_token_ttl_minutes)
    now = utcnow()
    exp = now + ttl
    payload: dict[str, Any] = {
        "sub": str(user.id),
        "sid": str(session_obj.id),
        "tid": str(tenant_id) if tenant_id else None,
        "tenant_id": str(tenant_id) if tenant_id else None,
        "email": user.email,
        "role": role.value,
        "is_super_admin": bool(user.is_super_admin),
        "jti": str(uuid4()),
        "iss": settings.auth_jwt_issuer,
        "aud": settings.auth_jwt_audience,
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
    }
    token = jwt.encode(
        payload,
        settings.auth_jwt_secret,
        algorithm=settings.auth_jwt_algorithm,
    )
    return token, max(0, int(ttl.total_seconds()))


async def create_user_session(
    db: AsyncSession,
    *,
    settings: Settings,
    user: User,
    active_tenant_id: UUID | None,
    role: RoleName,
    auth_method: str,
    request: Request | None = None,
    session_ttl: timedelta | None = None,
) -> dict[str, Any]:
    raw_refresh = generate_opaque_token(40)
    expires_at = utcnow() + (session_ttl or timedelta(days=settings.refresh_token_ttl_days))
    user_session = UserSession(
        user_id=user.id,
        active_tenant_id=active_tenant_id,
        refresh_token_hash=hash_token(raw_refresh),
        auth_method=auth_method,
        ip_address=request.client.host if (request and request.client) else None,
        user_agent=request.headers.get("user-agent") if request else None,
        expires_at=expires_at,
        last_seen_at=utcnow(),
    )
    db.add(user_session)
    await db.flush()

    access_token, expires_in = issue_access_token(
        settings=settings,
        user=user,
        session_obj=user_session,
        tenant_id=active_tenant_id,
        role=role,
    )
    return {
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "expires_in": expires_in,
        "session_id": str(user_session.id),
        "active_tenant_id": str(active_tenant_id) if active_tenant_id else None,
        "role": role.value,
    }


async def _issue_one_time_token(
    db: AsyncSession,
    *,
    user_id: UUID | None,
    purpose: str,
    ttl: timedelta,
    payload: dict[str, Any] | None = None,
) -> str:
    raw_token = generate_opaque_token(32)
    record = AuthToken(
        user_id=user_id,
        token_purpose=purpose,
        token_hash=hash_token(raw_token),
        payload=payload or {},
        expires_at=utcnow() + ttl,
    )
    db.add(record)
    await db.flush()
    return raw_token


async def _consume_one_time_token(
    db: AsyncSession,
    *,
    raw_token: str,
    expected_purpose: str,
) -> AuthToken:
    token_hash = hash_token(raw_token)
    stmt = select(AuthToken).where(
        AuthToken.token_hash == token_hash,
        AuthToken.token_purpose == expected_purpose,
    )
    record = (await db.execute(stmt)).scalar_one_or_none()
    if record is None or record.consumed_at is not None:
        raise AppError(
            code="TOKEN_INVALID",
            message="Verification or reset token is invalid or has already been used.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if _as_utc(record.expires_at) <= utcnow():
        raise AppError(
            code="TOKEN_EXPIRED",
            message="Token has expired. Please request a new one.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    record.consumed_at = utcnow()
    await db.flush()
    return record


async def _unique_tenant_slug(db: AsyncSession, desired: str) -> str:
    base = slugify(desired)
    candidate = base
    for idx in range(1, 20):
        existing = (
            await db.execute(select(Tenant.id).where(Tenant.slug == candidate))
        ).scalar_one_or_none()
        if existing is None:
            return candidate
        candidate = f"{base}-{idx}-{uuid4().hex[:4]}"
    return f"{base}-{uuid4().hex[:8]}"


async def register_email_user(
    db: AsyncSession,
    *,
    settings: Settings,
    email: str,
    password: str,
    full_name: str,
    organization_name: str,
    tenant_type: TenantType,
    request: Request | None = None,
) -> dict[str, Any]:
    normalized_email = email.strip().lower()
    existing = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()
    if existing is not None:
        raise AppError(
            code="EMAIL_ALREADY_REGISTERED",
            message="An account with this email address already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )

    if tenant_type == TenantType.PLATFORM_ADMIN:
        raise AuthorizationError("Platform admin tenants cannot be self-registered.")

    user = User(
        email=normalized_email,
        full_name=full_name.strip(),
        password_hash=hash_password(password),
        email_verified=False,
        auth_provider="email",
        is_active=True,
        last_login_at=utcnow(),
    )
    db.add(user)
    await db.flush()
    await set_rls_tenant_context(db, None, user_id=user.id)

    slug = await _unique_tenant_slug(db, organization_name)
    tenant = Tenant(
        name=organization_name.strip(),
        slug=slug,
        tenant_type=tenant_type.value,
        status="active",
        plan_tier="agency" if tenant_type == TenantType.MARKETING_AGENCY else "starter",
    )
    db.add(tenant)
    await db.flush()
    await set_rls_tenant_context(db, tenant.id, user_id=user.id)

    owner_role = (
        RoleName.AGENCY_OWNER
        if tenant_type == TenantType.MARKETING_AGENCY
        else RoleName.BUSINESS_OWNER
    )
    membership = TenantMember(
        tenant_id=tenant.id,
        user_id=user.id,
        role=owner_role.value,
        status="active",
        joined_at=utcnow(),
    )
    db.add(membership)

    now_ts = utcnow()
    is_agency = tenant_type == TenantType.MARKETING_AGENCY
    is_multi = tenant_type == TenantType.MULTI_LOCATION_BUSINESS
    subscription = Subscription(
        tenant_id=tenant.id,
        plan_tier="agency" if is_agency else ("growth" if is_multi else "starter"),
        billing_cycle="monthly",
        status="trialing",
        payment_status="trialing",
        monthly_price_cents=69900 if is_agency else (14900 if is_multi else 4900),
        annual_price_cents=671000 if is_agency else (143000 if is_multi else 47000),
        business_limit=30 if is_agency else (3 if is_multi else 1),
        location_limit=100 if is_agency else (10 if is_multi else 2),
        client_limit=30 if is_agency else (3 if is_multi else 1),
        seat_limit=50 if is_agency else (10 if is_multi else 3),
        review_sync_limit=200_000 if is_agency else (10_000 if is_multi else 1000),
        ai_analysis_limit=15_000 if is_agency else (1500 if is_multi else 250),
        evidence_storage_limit_mb=51_200 if is_agency else (2048 if is_multi else 250),
        report_generation_limit=2500 if is_agency else (150 if is_multi else 20),
        white_label_enabled=is_agency,
        trial_starts_at=now_ts,
        trial_ends_at=now_ts + timedelta(days=14),
        current_period_start=now_ts,
        current_period_end=now_ts + timedelta(days=14),
    )
    db.add(subscription)

    verify_token = await _issue_one_time_token(
        db,
        user_id=user.id,
        purpose="email_verification",
        ttl=timedelta(hours=settings.email_verification_ttl_hours),
        payload={"email": user.email},
    )

    session_bundle = await create_user_session(
        db,
        settings=settings,
        user=user,
        active_tenant_id=tenant.id,
        role=owner_role,
        auth_method="password",
        request=request,
    )

    await record_audit_event(
        db,
        tenant_id=tenant.id,
        actor_user_id=user.id,
        action="auth.register",
        resource_type="user",
        resource_id=user.id,
        request=request,
        details={"tenant_type": tenant_type.value, "role": owner_role.value},
    )

    result: dict[str, Any] = {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "email_verified": user.email_verified,
            "is_super_admin": user.is_super_admin,
        },
        "tenant": {
            "id": str(tenant.id),
            "name": tenant.name,
            "slug": tenant.slug,
            "tenant_type": tenant.tenant_type,
        },
        "session": session_bundle,
        "verification_dispatched": True,
    }
    if not settings.is_production:
        # Expose token ONLY in non-production dev/test mode so verification flows can be tested
        result["dev_verification_token"] = verify_token
    return result


async def login_email_user(
    db: AsyncSession,
    *,
    settings: Settings,
    email: str,
    password: str,
    request: Request | None = None,
) -> dict[str, Any]:
    normalized_email = email.strip().lower()
    user = (
        await db.execute(select(User).where(User.email == normalized_email))
    ).scalar_one_or_none()

    if (
        user is None
        or user.deleted_at is not None
        or not user.is_active
        or not user.password_hash
        or not verify_password(password, user.password_hash)
    ):
        await record_audit_event(
            db,
            tenant_id=None,
            actor_user_id=user.id if user else None,
            action="auth.login",
            resource_type="user",
            resource_id=user.id if user else normalized_email,
            outcome="denied",
            request=request,
            details={"reason": "invalid_credentials_or_inactive"},
        )
        raise AuthenticationError("Invalid email or password.")

    await set_rls_tenant_context(
        db, None, user_id=user.id, is_super_admin=bool(user.is_super_admin)
    )
    membership = (
        await db.execute(
            select(TenantMember)
            .where(
                TenantMember.user_id == user.id,
                TenantMember.status == "active",
            )
            .order_by(TenantMember.created_at.asc())
        )
    ).scalars().first()

    if membership is None and not user.is_super_admin:
        raise AuthorizationError("Account has no active tenant membership.")

    active_tenant_id = membership.tenant_id if membership else None
    active_role = (
        RoleName.SUPER_ADMIN
        if user.is_super_admin
        else RoleName(membership.role)  # type: ignore[union-attr]
    )

    user.last_login_at = utcnow()
    session_bundle = await create_user_session(
        db,
        settings=settings,
        user=user,
        active_tenant_id=active_tenant_id,
        role=active_role,
        auth_method="password",
        request=request,
    )

    await record_audit_event(
        db,
        tenant_id=active_tenant_id,
        actor_user_id=user.id,
        action="auth.login",
        resource_type="session",
        resource_id=session_bundle["session_id"],
        request=request,
        details={"auth_method": "password", "role": active_role.value},
    )

    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "email_verified": user.email_verified,
            "is_super_admin": user.is_super_admin,
        },
        "session": session_bundle,
    }


async def refresh_user_session(
    db: AsyncSession,
    *,
    settings: Settings,
    raw_refresh_token: str,
    request: Request | None = None,
) -> dict[str, Any]:
    token_digest = hash_token(raw_refresh_token)
    session_obj = (
        await db.execute(
            select(UserSession).where(UserSession.refresh_token_hash == token_digest)
        )
    ).scalar_one_or_none()

    if session_obj is None or session_obj.revoked_at is not None:
        raise AuthenticationError("Refresh token is invalid or session has been revoked.")
    if _as_utc(session_obj.expires_at) <= utcnow():
        raise AuthenticationError("Session has expired. Please sign in again.")

    user = (
        await db.execute(select(User).where(User.id == session_obj.user_id))
    ).scalar_one_or_none()
    if user is None or user.deleted_at is not None or not user.is_active:
        session_obj.revoked_at = utcnow()
        raise AuthenticationError("User account is no longer active.")

    role = RoleName.SUPER_ADMIN if user.is_super_admin else None
    if session_obj.active_tenant_id is not None:
        membership = (
            await db.execute(
                select(TenantMember).where(
                    TenantMember.tenant_id == session_obj.active_tenant_id,
                    TenantMember.user_id == user.id,
                    TenantMember.status == "active",
                )
            )
        ).scalar_one_or_none()
        if membership is not None:
            role = RoleName(membership.role)
        elif not user.is_super_admin:
            session_obj.revoked_at = utcnow()
            raise AuthorizationError("Tenant membership is no longer active.")

    if role is None:
        raise AuthorizationError("Unable to resolve role for active session.")

    # Rotate refresh token hash
    new_refresh = generate_opaque_token(40)
    session_obj.refresh_token_hash = hash_token(new_refresh)
    session_obj.last_seen_at = utcnow()
    await db.flush()

    access_token, expires_in = issue_access_token(
        settings=settings,
        user=user,
        session_obj=session_obj,
        tenant_id=session_obj.active_tenant_id,
        role=role,
    )

    await record_audit_event(
        db,
        tenant_id=session_obj.active_tenant_id,
        actor_user_id=user.id,
        action="auth.session_refreshed",
        resource_type="session",
        resource_id=session_obj.id,
        request=request,
    )

    return {
        "access_token": access_token,
        "refresh_token": new_refresh,
        "token_type": "bearer",
        "expires_in": expires_in,
        "session_id": str(session_obj.id),
        "active_tenant_id": str(session_obj.active_tenant_id)
        if session_obj.active_tenant_id
        else None,
        "role": role.value,
    }


async def revoke_session(
    db: AsyncSession,
    *,
    session_id: UUID,
    actor_user_id: UUID,
    tenant_id: UUID | None,
    request: Request | None = None,
) -> None:
    session_obj = (
        await db.execute(
            select(UserSession).where(
                UserSession.id == session_id,
                UserSession.user_id == actor_user_id,
            )
        )
    ).scalar_one_or_none()
    if session_obj and session_obj.revoked_at is None:
        session_obj.revoked_at = utcnow()
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="auth.logout",
        resource_type="session",
        resource_id=session_id,
        request=request,
    )


async def revoke_all_user_sessions(
    db: AsyncSession,
    *,
    user_id: UUID,
    tenant_id: UUID | None = None,
    action: str = "auth.logout_all",
    request: Request | None = None,
) -> int:
    sessions = (
        await db.execute(
            select(UserSession).where(
                UserSession.user_id == user_id,
                UserSession.revoked_at.is_(None),
            )
        )
    ).scalars().all()
    now = utcnow()
    for sess in sessions:
        sess.revoked_at = now
    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action=action,
        resource_type="user",
        resource_id=user_id,
        request=request,
        details={"revoked_sessions": len(sessions)},
    )
    return len(sessions)


async def request_email_verification(
    db: AsyncSession,
    *,
    settings: Settings,
    user: User,
    request: Request | None = None,
) -> dict[str, Any]:
    raw_token = await _issue_one_time_token(
        db,
        user_id=user.id,
        purpose="email_verification",
        ttl=timedelta(hours=settings.email_verification_ttl_hours),
        payload={"email": user.email},
    )
    await record_audit_event(
        db,
        actor_user_id=user.id,
        action="auth.email_verification_requested",
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    res: dict[str, Any] = {"dispatched": True}
    if not settings.is_production:
        res["dev_verification_token"] = raw_token
    return res


async def confirm_email_verification(
    db: AsyncSession,
    *,
    raw_token: str,
    request: Request | None = None,
) -> dict[str, Any]:
    record = await _consume_one_time_token(
        db, raw_token=raw_token, expected_purpose="email_verification"
    )
    user = (
        await db.execute(select(User).where(User.id == record.user_id))
    ).scalar_one_or_none()
    if user is None or user.deleted_at is not None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="Associated user account does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    user.email_verified = True
    user.email_verified_at = utcnow()
    await record_audit_event(
        db,
        actor_user_id=user.id,
        action="auth.email_verified",
        resource_type="user",
        resource_id=user.id,
        request=request,
    )
    return {"email_verified": True, "email": user.email}


async def request_password_reset(
    db: AsyncSession,
    *,
    settings: Settings,
    email: str,
    request: Request | None = None,
) -> dict[str, Any]:
    normalized = email.strip().lower()
    user = (
        await db.execute(select(User).where(User.email == normalized))
    ).scalar_one_or_none()
    dev_token: str | None = None
    if user is not None and user.deleted_at is None and user.is_active:
        dev_token = await _issue_one_time_token(
            db,
            user_id=user.id,
            purpose="password_reset",
            ttl=timedelta(minutes=settings.password_reset_ttl_minutes),
            payload={"email": user.email},
        )
        await record_audit_event(
            db,
            actor_user_id=user.id,
            action="auth.password_reset_requested",
            resource_type="user",
            resource_id=user.id,
            request=request,
        )
    # Never leak whether an email exists in production responses
    response: dict[str, Any] = {
        "message": "If an account exists for that email, password reset instructions were issued."
    }
    if not settings.is_production and dev_token is not None:
        response["dev_reset_token"] = dev_token
    return response


async def confirm_password_reset(
    db: AsyncSession,
    *,
    raw_token: str,
    new_password: str,
    request: Request | None = None,
) -> dict[str, Any]:
    record = await _consume_one_time_token(
        db, raw_token=raw_token, expected_purpose="password_reset"
    )
    user = (
        await db.execute(select(User).where(User.id == record.user_id))
    ).scalar_one_or_none()
    if user is None or user.deleted_at is not None:
        raise AppError(
            code="USER_NOT_FOUND",
            message="Associated user account does not exist.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    user.password_hash = hash_password(new_password)
    revoked_count = await revoke_all_user_sessions(
        db,
        user_id=user.id,
        action="auth.password_reset_completed",
        request=request,
    )
    return {"password_reset": True, "revoked_sessions": revoked_count}


# ---------------------------------------------------------------------------
# Separate OAuth Flow 1: Google Sign-In (Identity / Authentication ONLY)
# ---------------------------------------------------------------------------


async def start_google_signin_oauth(
    db: AsyncSession,
    *,
    settings: Settings,
) -> dict[str, Any]:
    state = await _issue_one_time_token(
        db,
        user_id=None,
        purpose="oauth_state",
        ttl=timedelta(minutes=10),
        payload={
            "oauth_purpose": "google_signin",
            "scopes": GOOGLE_SIGNIN_SCOPES,
            "redirect_uri": settings.google_signin_redirect_uri,
        },
    )

    if settings.google_signin_mode == "production":
        if not settings.google_signin_configured:
            raise AppError(
                code="OAUTH_NOT_CONFIGURED",
                message="Google Sign-In OAuth credentials are not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        query = urlencode(
            {
                "client_id": settings.google_signin_client_id,
                "redirect_uri": settings.google_signin_redirect_uri,
                "response_type": "code",
                "scope": " ".join(GOOGLE_SIGNIN_SCOPES),
                "state": state,
                "prompt": "select_account",
            }
        )
        auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{query}"
    else:
        auth_url = (
            f"{settings.google_signin_redirect_uri}"
            f"?state={state}&adapter=dev_google_signin"
        )

    return {
        "oauth_purpose": "google_signin",
        "adapter_mode": settings.google_signin_mode,
        "scopes": GOOGLE_SIGNIN_SCOPES,
        "state": state,
        "authorization_url": auth_url,
        "notice": (
            "Identity authentication only (openid email profile). "
            "Google Business Profile scopes are strictly separated into the integrations flow."
        ),
    }


async def complete_google_signin_oauth(
    db: AsyncSession,
    *,
    settings: Settings,
    state: str,
    code: str | None = None,
    dev_email: str | None = None,
    dev_full_name: str | None = None,
    dev_google_sub: str | None = None,
    request: Request | None = None,
) -> dict[str, Any]:
    record = await _consume_one_time_token(
        db, raw_token=state, expected_purpose="oauth_state"
    )
    if record.payload.get("oauth_purpose") != "google_signin":
        raise AppError(
            code="OAUTH_PURPOSE_MISMATCH",
            message=(
                "OAuth state token was not issued for Google Sign-In. "
                "Google Business Profile tokens cannot be used for authentication."
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    if settings.google_signin_mode == "production":
        if not settings.google_signin_configured or not code:
            raise AppError(
                code="OAUTH_CODE_EXCHANGE_FAILED",
                message="Valid authorization code and Google Sign-In credentials are required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        async with httpx.AsyncClient(timeout=10.0) as client:
            token_resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_signin_client_id,
                    "client_secret": settings.google_signin_client_secret,
                    "redirect_uri": settings.google_signin_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if token_resp.status_code != 200:
                raise AuthenticationError("Google Sign-In token exchange failed.")
            access = token_resp.json().get("access_token")
            userinfo_resp = await client.get(
                "https://openidconnect.googleapis.com/v1/userinfo",
                headers={"Authorization": f"Bearer {access}"},
            )
            if userinfo_resp.status_code != 200:
                raise AuthenticationError("Failed to fetch Google Sign-In identity profile.")
            profile = userinfo_resp.json()
            google_sub = str(profile["sub"])
            email = str(profile["email"]).lower()
            full_name = str(profile.get("name") or email.split("@")[0])
    else:
        if settings.is_production:
            raise AuthenticationError("Development Google Sign-In adapter is disabled in production.")
        if not dev_email:
            raise AppError(
                code="DEV_OAUTH_INPUT_REQUIRED",
                message="dev_email is required when GOOGLE_SIGNIN_MODE=dev_adapter.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        email = dev_email.strip().lower()
        google_sub = dev_google_sub or f"dev-google-sub-{hash_token(email)[:16]}"
        full_name = dev_full_name or email.split("@")[0].replace(".", " ").title()

    user = (
        await db.execute(
            select(User).where(
                (User.google_signin_sub == google_sub) | (User.email == email)
            )
        )
    ).scalar_one_or_none()

    if user is not None and (user.deleted_at is not None or not user.is_active):
        raise AuthenticationError("This account has been deactivated or deleted.")

    if user is None:
        user = User(
            email=email,
            full_name=full_name,
            email_verified=True,
            email_verified_at=utcnow(),
            auth_provider="google_signin",
            auth_subject=google_sub,
            google_signin_sub=google_sub,
            is_active=True,
            last_login_at=utcnow(),
        )
        db.add(user)
        await db.flush()

        tenant_name = f"{full_name} Workspace"
        tenant = Tenant(
            name=tenant_name,
            slug=await _unique_tenant_slug(db, tenant_name),
            tenant_type=TenantType.INDIVIDUAL_BUSINESS.value,
            status="active",
            plan_tier="starter",
        )
        db.add(tenant)
        await db.flush()

        membership = TenantMember(
            tenant_id=tenant.id,
            user_id=user.id,
            role=RoleName.BUSINESS_OWNER.value,
            status="active",
            joined_at=utcnow(),
        )
        db.add(membership)
        active_tenant_id = tenant.id
        active_role = RoleName.BUSINESS_OWNER
    else:
        user.google_signin_sub = user.google_signin_sub or google_sub
        user.email_verified = True
        user.email_verified_at = user.email_verified_at or utcnow()
        user.last_login_at = utcnow()
        membership = (
            await db.execute(
                select(TenantMember)
                .where(TenantMember.user_id == user.id, TenantMember.status == "active")
                .order_by(TenantMember.created_at.asc())
            )
        ).scalars().first()
        active_tenant_id = membership.tenant_id if membership else None
        active_role = (
            RoleName.SUPER_ADMIN
            if user.is_super_admin
            else RoleName(membership.role)  # type: ignore[union-attr]
        )

    session_bundle = await create_user_session(
        db,
        settings=settings,
        user=user,
        active_tenant_id=active_tenant_id,
        role=active_role,
        auth_method="google_signin",
        request=request,
    )

    await record_audit_event(
        db,
        tenant_id=active_tenant_id,
        actor_user_id=user.id,
        action="auth.google_signin",
        resource_type="session",
        resource_id=session_bundle["session_id"],
        request=request,
        details={"oauth_purpose": "google_signin", "adapter_mode": settings.google_signin_mode},
    )

    return {
        "oauth_purpose": "google_signin",
        "adapter_mode": settings.google_signin_mode,
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "email_verified": user.email_verified,
        },
        "session": session_bundle,
    }


# ---------------------------------------------------------------------------
# Separate OAuth Flow 2: Google Business Profile Integration (Review Ingestion)
# ---------------------------------------------------------------------------


async def start_google_gbp_integration_oauth(
    db: AsyncSession,
    *,
    settings: Settings,
    tenant_id: UUID,
    actor_user_id: UUID,
    client_id: UUID | None = None,
    location_id: UUID | None = None,
) -> dict[str, Any]:
    state = await _issue_one_time_token(
        db,
        user_id=actor_user_id,
        purpose="oauth_state",
        ttl=timedelta(minutes=10),
        payload={
            "oauth_purpose": "google_business_profile",
            "tenant_id": str(tenant_id),
            "client_id": str(client_id) if client_id else None,
            "location_id": str(location_id) if location_id else None,
            "scopes": GOOGLE_GBP_SCOPES,
            "redirect_uri": settings.google_gbp_redirect_uri,
        },
    )

    if settings.google_gbp_mode == "production":
        if not settings.google_gbp_configured:
            raise AppError(
                code="GBP_OAUTH_NOT_CONFIGURED",
                message="Google Business Profile OAuth credentials are not configured.",
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )
        query = urlencode(
            {
                "client_id": settings.google_gbp_client_id,
                "redirect_uri": settings.google_gbp_redirect_uri,
                "response_type": "code",
                "scope": " ".join(GOOGLE_GBP_SCOPES),
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
            }
        )
        auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{query}"
    else:
        auth_url = (
            f"{settings.google_gbp_redirect_uri}"
            f"?state={state}&adapter=dev_google_gbp"
        )

    return {
        "oauth_purpose": "google_business_profile",
        "adapter_mode": settings.google_gbp_mode,
        "scopes": GOOGLE_GBP_SCOPES,
        "state": state,
        "authorization_url": auth_url,
        "notice": (
            "Separate OAuth consent flow strictly for Google Business Profile review access. "
            "Tokens are encrypted at rest and never reused for user sign-in."
        ),
    }


async def complete_google_gbp_integration_oauth(
    db: AsyncSession,
    *,
    settings: Settings,
    tenant_id: UUID,
    actor_user_id: UUID,
    state: str,
    code: str | None = None,
    external_account_id: str | None = None,
    request: Request | None = None,
) -> Integration:
    record = await _consume_one_time_token(
        db, raw_token=state, expected_purpose="oauth_state"
    )
    if record.payload.get("oauth_purpose") != "google_business_profile":
        raise AppError(
            code="OAUTH_PURPOSE_MISMATCH",
            message="OAuth state was not minted for Google Business Profile integration.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    if record.payload.get("tenant_id") != str(tenant_id):
        raise AuthorizationError("OAuth state tenant binding mismatch.")

    if settings.google_gbp_mode == "production":
        if not settings.google_gbp_configured or not code:
            raise AppError(
                code="GBP_OAUTH_EXCHANGE_FAILED",
                message="Google Business Profile authorization code and credentials are required.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        async with httpx.AsyncClient(timeout=10.0) as client:
            resp = await client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "code": code,
                    "client_id": settings.google_gbp_client_id,
                    "client_secret": settings.google_gbp_client_secret,
                    "redirect_uri": settings.google_gbp_redirect_uri,
                    "grant_type": "authorization_code",
                },
            )
            if resp.status_code != 200:
                raise AppError(
                    code="GBP_OAUTH_EXCHANGE_FAILED",
                    message="Failed to exchange Google Business Profile OAuth code.",
                    status_code=status.HTTP_502_BAD_GATEWAY,
                )
            token_payload = resp.json()
            status_label = "connected"
    else:
        token_payload = {
            "adapter_mode": "dev_adapter",
            "access_token": f"dev-gbp-access-{uuid4().hex}",
            "refresh_token": f"dev-gbp-refresh-{uuid4().hex}",
            "scope": " ".join(GOOGLE_GBP_SCOPES),
        }
        status_label = "dev_adapter"

    encryptor = CredentialEncryptor(
        settings.credentials_encryption_key, settings.credentials_key_version
    )
    encrypted = encryptor.encrypt_dict(token_payload)

    client_id_raw = record.payload.get("client_id")
    location_id_raw = record.payload.get("location_id")
    data_origin = "google_gbp" if settings.google_gbp_mode == "production" else "mock_provider"

    existing = (
        await db.execute(
            select(Integration)
            .where(
                Integration.tenant_id == tenant_id,
                Integration.oauth_purpose == "google_business_profile",
            )
            .order_by(Integration.created_at.desc())
        )
    ).scalars().first()

    if existing is not None and existing.status in ("reauth_required", "revoked", "disconnected"):
        existing.status = status_label
        existing.data_origin = data_origin
        existing.external_account_id = (
            external_account_id or existing.external_account_id or f"gbp-acct-{uuid4().hex[:8]}"
        )
        existing.scopes = GOOGLE_GBP_SCOPES
        existing.credentials_encrypted = encrypted
        existing.credentials_key_version = settings.credentials_key_version
        existing.token_expires_at = utcnow() + timedelta(hours=1)
        existing.last_error = None
        existing.last_synced_at = utcnow()
        integration = existing
    else:
        integration = Integration(
            tenant_id=tenant_id,
            client_id=UUID(client_id_raw) if client_id_raw else None,
            location_id=UUID(location_id_raw) if location_id_raw else None,
            provider="google_business_profile",
            oauth_purpose="google_business_profile",
            status=status_label,
            data_origin=data_origin,
            external_account_id=external_account_id or f"gbp-acct-{uuid4().hex[:8]}",
            scopes=GOOGLE_GBP_SCOPES,
            credentials_encrypted=encrypted,
            credentials_key_version=settings.credentials_key_version,
            token_expires_at=utcnow() + timedelta(hours=1),
            last_synced_at=utcnow(),
        )
        db.add(integration)
    await db.flush()

    await record_audit_event(
        db,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="integration.google_gbp_connected",
        resource_type="integration",
        resource_id=integration.id,
        request=request,
        details={
            "oauth_purpose": "google_business_profile",
            "status": status_label,
            "data_origin": data_origin,
        },
    )
    return integration
