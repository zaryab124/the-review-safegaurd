"""Phase 8 Agency Management, Client Consent Grants, Usage Monitoring & White-Label Service."""
from __future__ import annotations

import hashlib
import re
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fastapi import Request, status
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.crypto import hash_password
from app.core.errors import AppError, AuthorizationError, ResourceNotFoundError
from app.core.rbac import RoleName, TenantType
from app.core.security import AuthPrincipal
from app.db.models import (
    AuditLog,
    Client,
    ClientAccessGrant,
    ClientInvitation,
    Integration,
    Location,
    Notification,
    Report,
    Review,
    Subscription,
    Tenant,
    TenantMember,
    User,
)
from app.services import auth_service, intelligence_service

ELIGIBLE_WHITE_LABEL_PLANS: frozenset[str] = frozenset(
    {"agency", "agency_pro", "enterprise"}
)

_HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
_HOSTNAME_RE = re.compile(
    r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)
_BLOCKED_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "0.0.0.0", "example.invalid"})


# ---------------------------------------------------------------------------
# White-Label Configuration Schemas & Validators
# ---------------------------------------------------------------------------


class WhiteLabelLoginBranding(BaseModel):
    headline: str = Field(
        default="Sign in to your Reputation Intelligence Portal",
        min_length=3,
        max_length=160,
    )
    subheadline: str = Field(
        default="Monitor reviews, verify policy evidence, and publish brand-safe replies.",
        min_length=3,
        max_length=280,
    )
    background_accent_hex: str = "#0F172A"
    hide_powered_by: bool = False

    @field_validator("background_accent_hex")
    @classmethod
    def validate_bg_hex(cls, v: str) -> str:
        if not _HEX_COLOR_RE.match(v.strip()):
            raise ValueError("background_accent_hex must be a 6-digit hex color like #0F172A.")
        return v.strip().upper()


class WhiteLabelReportBranding(BaseModel):
    header_title: str = Field(
        default="Executive Reputation Intelligence Report", min_length=3, max_length=160
    )
    footer_text: str = Field(
        default="Prepared by your reputation management team.", min_length=3, max_length=280
    )
    show_agency_logo: bool = True
    hide_reviewguard_attribution: bool = False


class WhiteLabelEmailBranding(BaseModel):
    sender_name: str = Field(default="Reputation Team", min_length=2, max_length=120)
    reply_to_email: EmailStr = "support@agency.example"
    header_bg_hex: str = "#1D4ED8"
    footer_signature: str = Field(
        default="Confidential client reputation digest.", min_length=3, max_length=280
    )

    @field_validator("header_bg_hex")
    @classmethod
    def validate_header_hex(cls, v: str) -> str:
        if not _HEX_COLOR_RE.match(v.strip()):
            raise ValueError("header_bg_hex must be a 6-digit hex color like #1D4ED8.")
        return v.strip().upper()


class WhiteLabelCustomDomain(BaseModel):
    hostname: str | None = Field(default=None, max_length=253)
    verification_status: Literal["unconfigured", "pending_dns", "verified"] = "unconfigured"
    dns_txt_record: str | None = None
    ssl_status: Literal["unconfigured", "pending_tls", "active"] = "unconfigured"
    deployment_note: str = (
        "Point a CNAME to your Vercel/reverse-proxy custom-domain endpoint and add the TXT record below."
    )

    @field_validator("hostname")
    @classmethod
    def validate_hostname(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        host = v.strip().lower()
        if "://" in host or "/" in host or ":" in host or host in _BLOCKED_HOSTNAMES:
            raise ValueError("Custom domain must be a valid public FQDN without protocol or port.")
        if not _HOSTNAME_RE.match(host):
            raise ValueError(f"Invalid custom domain hostname '{host}'.")
        return host


class WhiteLabelConfigPayload(BaseModel):
    brand_name: str = Field(min_length=2, max_length=120)
    logo_url: str | None = Field(default=None, max_length=500)
    primary_color_hex: str = "#1D4ED8"
    secondary_color_hex: str = "#0F172A"
    login_branding: WhiteLabelLoginBranding = Field(default_factory=WhiteLabelLoginBranding)
    report_branding: WhiteLabelReportBranding = Field(default_factory=WhiteLabelReportBranding)
    email_branding: WhiteLabelEmailBranding = Field(default_factory=WhiteLabelEmailBranding)
    custom_domain: WhiteLabelCustomDomain = Field(default_factory=WhiteLabelCustomDomain)

    @field_validator("primary_color_hex", "secondary_color_hex")
    @classmethod
    def validate_hex(cls, v: str) -> str:
        if not _HEX_COLOR_RE.match(v.strip()):
            raise ValueError("Colors must be valid 6-digit hex codes (e.g., #1D4ED8).")
        return v.strip().upper()

    @field_validator("logo_url")
    @classmethod
    def validate_logo_url(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        cleaned = v.strip()
        if not cleaned.startswith(("https://", "/")):
            raise ValueError("logo_url must be a safe HTTPS URL or relative path starting with '/'.")
        return cleaned


def default_white_label_config(agency_name: str) -> dict[str, Any]:
    return WhiteLabelConfigPayload(
        brand_name=agency_name,
        logo_url=None,
        primary_color_hex="#1D4ED8",
        secondary_color_hex="#0F172A",
        login_branding=WhiteLabelLoginBranding(
            headline=f"Sign in to {agency_name}",
            subheadline="Multi-location review intelligence and reputation reporting.",
        ),
        report_branding=WhiteLabelReportBranding(
            header_title=f"{agency_name} — Executive Reputation Report",
            footer_text=f"Prepared by {agency_name}.",
        ),
        email_branding=WhiteLabelEmailBranding(
            sender_name=agency_name,
            reply_to_email="support@agency.example",
            footer_signature=f"Sent on behalf of {agency_name}.",
        ),
    ).model_dump(mode="json")


def _compute_dns_txt(tenant_id: UUID, hostname: str) -> str:
    digest = hashlib.sha256(f"{tenant_id}:{hostname}:reviewguard-domain".encode()).hexdigest()[:20]
    return f"reviewguard-verify={digest}"


# ---------------------------------------------------------------------------
# Plan Eligibility & Agency Role / Client-Scope Enforcement
# ---------------------------------------------------------------------------


async def is_white_label_eligible(
    session: AsyncSession, *, tenant_id: UUID
) -> tuple[bool, str]:
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one_or_none()
    plan_tier = (sub.plan_tier if sub else (tenant.plan_tier if tenant else "starter")).lower()
    eligible = bool(
        (sub is not None and sub.white_label_enabled)
        or plan_tier in ELIGIBLE_WHITE_LABEL_PLANS
    )
    return eligible, plan_tier


async def get_member_client_scope(
    session: AsyncSession, *, principal: AuthPrincipal
) -> set[str] | None:
    """Return allowed client_id set for scoped roles, or None for full agency-owner access."""
    if principal.is_super_admin or principal.role == RoleName.AGENCY_OWNER:
        return None
    if principal.role == RoleName.BUSINESS_OWNER:
        return None
    member = (
        await session.execute(
            select(TenantMember).where(
                TenantMember.tenant_id == principal.tenant_id,
                TenantMember.user_id == principal.user_id,
            )
        )
    ).scalar_one_or_none()
    if member is None:
        return set()
    return {str(cid) for cid in (member.client_scope_ids or [])}


async def enforce_agency_client_access(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    client_id: UUID,
) -> Client:
    """Enforce BOTH cross-agency tenant isolation (404) AND manager client assignment (403)."""
    client = (
        await session.execute(
            select(Client).where(
                Client.id == client_id,
                Client.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if client is None:
        raise ResourceNotFoundError("Client", str(client_id))

    scope = await get_member_client_scope(session, principal=principal)
    if scope is not None and str(client_id) not in scope:
        raise AuthorizationError(
            "You are not assigned to manage this client account. Request client scope assignment from your Agency Owner."
        )
    return client


# ---------------------------------------------------------------------------
# Agency Registration & Workspace Overview
# ---------------------------------------------------------------------------


async def register_agency(
    session: AsyncSession,
    *,
    email: str,
    password: str,
    full_name: str,
    agency_name: str,
    plan_tier: Literal["starter", "agency", "agency_pro", "enterprise"] = "agency",
    settings: Settings,
    request: Request | None = None,
) -> dict[str, Any]:
    """Register a dedicated marketing_agency tenant with AGENCY_OWNER and eligible subscription."""
    registered = await auth_service.register_email_user(
        session,
        email=email,
        password=password,
        full_name=full_name,
        organization_name=agency_name,
        tenant_type=TenantType.MARKETING_AGENCY,
        settings=settings,
        request=request,
    )
    tenant_id = UUID(registered["tenant"]["id"])
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one()
    tenant.plan_tier = plan_tier
    tenant.white_label_settings = default_white_label_config(agency_name)

    plan_limits: dict[str, tuple[bool, int, int, int, Decimal, int]] = {
        "starter": (False, 1, 2, 3, Decimal("25.00"), 500_000),
        "agency": (True, 30, 100, 50, Decimal("600.00"), 30_000_000),
        "agency_pro": (True, 30, 100, 50, Decimal("600.00"), 30_000_000),
        "enterprise": (True, 100, 500, 200, Decimal("2500.00"), 200_000_000),
    }
    wl_enabled, cli_lim, loc_lim, seat_lim, ai_cost_lim, ai_tok_lim = plan_limits[plan_tier]

    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if sub is None:
        sub = Subscription(
            tenant_id=tenant_id,
            plan_tier=plan_tier,
            status="active",
            white_label_enabled=wl_enabled,
            client_limit=cli_lim,
            location_limit=loc_lim,
            seat_limit=seat_lim,
            ai_analysis_limit=5000 if wl_enabled else 500,
            monthly_ai_cost_limit_usd=ai_cost_lim,
            monthly_ai_token_limit=ai_tok_lim,
        )
        session.add(sub)
    else:
        sub.plan_tier = plan_tier
        sub.status = "active"
        sub.white_label_enabled = wl_enabled
        sub.client_limit = cli_lim
        sub.location_limit = loc_lim
        sub.seat_limit = seat_lim
        sub.monthly_ai_cost_limit_usd = ai_cost_lim
        sub.monthly_ai_token_limit = ai_tok_lim

    await session.flush()
    registered["subscription"] = {
        "plan_tier": plan_tier,
        "white_label_enabled": wl_enabled,
        "client_limit": cli_lim,
        "location_limit": loc_lim,
        "seat_limit": seat_lim,
    }
    return registered


# ---------------------------------------------------------------------------
# Client Invitations & Sovereign Client-Owner Google/Data Access Grants
# ---------------------------------------------------------------------------


def serialize_grant(grant: ClientAccessGrant) -> dict[str, Any]:
    return {
        "id": str(grant.id),
        "agency_tenant_id": str(grant.tenant_id),
        "client_id": str(grant.client_id),
        "client_tenant_id": str(grant.client_tenant_id),
        "granted_by_user_id": str(grant.granted_by_user_id) if grant.granted_by_user_id else None,
        "allow_read_reviews": grant.allow_read_reviews,
        "allow_ai_analysis": grant.allow_ai_analysis,
        "allow_draft_responses": grant.allow_draft_responses,
        "allow_publish_google_replies": grant.allow_publish_google_replies,
        "allow_manage_google_integrations": grant.allow_manage_google_integrations,
        "allow_export_reports": grant.allow_export_reports,
        "is_revoked": grant.is_revoked,
        "revoked_at": grant.revoked_at.isoformat() if grant.revoked_at else None,
        "updated_at": grant.updated_at.isoformat(),
    }


def _serialize_invitation(inv: ClientInvitation) -> dict[str, Any]:
    return {
        "id": str(inv.id),
        "agency_tenant_id": str(inv.tenant_id),
        "client_id": str(inv.client_id),
        "invited_email": inv.invited_email,
        "invited_role": inv.invited_role,
        "requested_google_scopes": list(inv.requested_google_scopes or []),
        "status": inv.status,
        "expires_at": inv.expires_at.isoformat(),
        "accepted_at": inv.accepted_at.isoformat() if inv.accepted_at else None,
        "created_at": inv.created_at.isoformat(),
    }


async def create_agency_client(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    name: str,
    industry: str | None = None,
    website_url: str | None = None,
    contact_email: str | None = None,
) -> dict[str, Any]:
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is not None:
        current_count = int(
            (
                await session.execute(
                    select(func.count(Client.id)).where(
                        Client.tenant_id == principal.tenant_id
                    )
                )
            ).scalar_one()
        )
        if current_count >= sub.client_limit:
            raise AppError(
                code="CLIENT_LIMIT_REACHED",
                message=f"Agency subscription client limit ({sub.client_limit}) reached.",
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
            )

    slug = auth_service.slugify(name)
    dup = (
        await session.execute(
            select(Client.id).where(
                Client.tenant_id == principal.tenant_id, Client.slug == slug
            )
        )
    ).scalar_one_or_none()
    if dup is not None:
        raise AppError(
            code="CLIENT_SLUG_CONFLICT",
            message=f"Client with slug '{slug}' already exists in this agency.",
            status_code=status.HTTP_409_CONFLICT,
        )

    client = Client(
        tenant_id=principal.tenant_id,
        account_manager_user_id=principal.user_id,
        name=name.strip(),
        slug=slug,
        industry=industry,
        website_url=website_url,
        contact_email=contact_email,
        status="onboarding",
    )
    session.add(client)
    await session.flush()

    # If created by an AGENCY_MANAGER, automatically add to their assigned client_scope_ids
    if principal.role == RoleName.AGENCY_MANAGER:
        member = (
            await session.execute(
                select(TenantMember).where(
                    TenantMember.tenant_id == principal.tenant_id,
                    TenantMember.user_id == principal.user_id,
                )
            )
        ).scalar_one_or_none()
        if member is not None:
            existing_scope = list(member.client_scope_ids or [])
            if str(client.id) not in existing_scope:
                member.client_scope_ids = [*existing_scope, str(client.id)]

    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="agency.client_created",
            resource_type="client",
            resource_id=str(client.id),
            outcome="success",
            details={"name": client.name, "slug": client.slug},
        )
    )
    await session.flush()
    return await serialize_agency_client(session, tenant_id=principal.tenant_id, client=client)


async def serialize_agency_client(
    session: AsyncSession, *, tenant_id: UUID, client: Client
) -> dict[str, Any]:
    loc_rows = (
        await session.execute(
            select(Location).where(
                Location.tenant_id == tenant_id, Location.client_id == client.id
            )
        )
    ).scalars().all()
    rev_count = int(
        (
            await session.execute(
                select(func.count(Review.id)).where(
                    Review.tenant_id == tenant_id, Review.client_id == client.id
                )
            )
        ).scalar_one()
    )
    grant = (
        await session.execute(
            select(ClientAccessGrant).where(
                ClientAccessGrant.tenant_id == tenant_id,
                ClientAccessGrant.client_id == client.id,
            )
        )
    ).scalar_one_or_none()
    invs = (
        await session.execute(
            select(ClientInvitation)
            .where(
                ClientInvitation.tenant_id == tenant_id,
                ClientInvitation.client_id == client.id,
            )
            .order_by(ClientInvitation.created_at.desc())
        )
    ).scalars().all()

    return {
        "id": str(client.id),
        "agency_tenant_id": str(client.tenant_id),
        "linked_tenant_id": str(client.linked_tenant_id) if client.linked_tenant_id else None,
        "account_manager_user_id": str(client.account_manager_user_id)
        if client.account_manager_user_id
        else None,
        "name": client.name,
        "slug": client.slug,
        "industry": client.industry,
        "website_url": client.website_url,
        "contact_email": client.contact_email,
        "status": client.status,
        "locations_count": len(loc_rows),
        "locations": [
            {
                "id": str(lo.id),
                "name": lo.name,
                "city": lo.city,
                "country_code": lo.country_code,
                "google_location_id": lo.google_location_id,
                "is_verified": lo.is_verified,
            }
            for lo in loc_rows
        ],
        "reviews_count": rev_count,
        "access_grant": serialize_grant(grant) if grant else None,
        "invitations": [_serialize_invitation(i) for i in invs],
        "created_at": client.created_at.isoformat(),
    }


async def list_agency_clients(
    session: AsyncSession, *, principal: AuthPrincipal
) -> list[dict[str, Any]]:
    scope = await get_member_client_scope(session, principal=principal)
    stmt = (
        select(Client)
        .where(Client.tenant_id == principal.tenant_id)
        .order_by(Client.created_at.desc())
    )
    rows = (await session.execute(stmt)).scalars().all()
    if scope is not None:
        rows = [c for c in rows if str(c.id) in scope]
    return [
        await serialize_agency_client(session, tenant_id=principal.tenant_id, client=c)
        for c in rows
    ]


async def create_client_location(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    client_id: UUID,
    name: str,
    city: str | None = None,
    region: str | None = None,
    country_code: str | None = "US",
    google_location_id: str | None = None,
) -> dict[str, Any]:
    client = await enforce_agency_client_access(
        session, principal=principal, client_id=client_id
    )
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == principal.tenant_id)
        )
    ).scalar_one_or_none()
    if sub is not None:
        loc_cnt = int(
            (
                await session.execute(
                    select(func.count(Location.id)).where(
                        Location.tenant_id == principal.tenant_id
                    )
                )
            ).scalar_one()
        )
        if loc_cnt >= sub.location_limit:
            raise AppError(
                code="LOCATION_LIMIT_REACHED",
                message=f"Agency subscription location limit ({sub.location_limit}) reached.",
                status_code=status.HTTP_402_PAYMENT_REQUIRED,
            )

    loc = Location(
        tenant_id=principal.tenant_id,
        client_id=client.id,
        name=name.strip(),
        city=city,
        region=region,
        country_code=country_code,
        google_location_id=google_location_id,
        data_origin="manual",
    )
    session.add(loc)
    await session.flush()
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="agency.client_location_created",
            resource_type="location",
            resource_id=str(loc.id),
            outcome="success",
            details={"client_id": str(client.id), "name": loc.name},
        )
    )
    await session.flush()
    return {
        "id": str(loc.id),
        "tenant_id": str(loc.tenant_id),
        "client_id": str(loc.client_id),
        "name": loc.name,
        "city": loc.city,
        "region": loc.region,
        "country_code": loc.country_code,
        "google_location_id": loc.google_location_id,
        "created_at": loc.created_at.isoformat(),
    }


async def invite_client_owner(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    client_id: UUID,
    invited_email: str,
    invited_role: Literal["BUSINESS_OWNER", "BUSINESS_MANAGER", "ANALYST"] = "BUSINESS_OWNER",
    requested_google_scopes: list[str] | None = None,
) -> dict[str, Any]:
    client = await enforce_agency_client_access(
        session, principal=principal, client_id=client_id
    )
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = datetime.now(UTC)

    inv = ClientInvitation(
        tenant_id=principal.tenant_id,
        client_id=client.id,
        invited_by_user_id=principal.user_id,
        invited_email=invited_email.strip().lower(),
        invited_role=invited_role,
        token_hash=token_hash,
        requested_google_scopes=list(
            requested_google_scopes or ["read_reviews", "ai_analysis", "draft_responses"]
        ),
        status="pending",
        expires_at=now + timedelta(days=7),
    )
    session.add(inv)
    await session.flush()

    # Apply agency white-label email branding when eligible
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one()
    wl_eligible, _ = await is_white_label_eligible(session, tenant_id=principal.tenant_id)
    wl = tenant.white_label_settings or {}
    email_brand = wl.get("email_branding", {}) if wl_eligible else {}
    sender_name = email_brand.get("sender_name") or (
        wl.get("brand_name") if wl_eligible else "AI ReviewGuard"
    )
    footer_sig = email_brand.get("footer_signature") or "Powered by AI ReviewGuard — IMPACT Enterprise"

    session.add(
        Notification(
            tenant_id=principal.tenant_id,
            user_id=principal.user_id,
            channel="email",
            recipient=inv.invited_email,
            subject=f"[{sender_name}] Invitation to manage {client.name}",
            body=(
                f"You have been invited as {invited_role} for {client.name}. "
                f"Accept your invitation to control your own Google Business Profile connection "
                f"and explicitly choose which permissions {tenant.name} receives.\n\n{footer_sig}"
            ),
            status="queued",
            adapter_mode="dev_adapter",
            metadata_json={
                "invitation_id": str(inv.id),
                "client_id": str(client.id),
                "sender_name": sender_name,
            },
        )
    )
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="agency.client_invited",
            resource_type="client_invitation",
            resource_id=str(inv.id),
            outcome="success",
            details={"client_id": str(client.id), "invited_email": inv.invited_email},
        )
    )
    await session.flush()
    return {
        **_serialize_invitation(inv),
        "dev_invite_token": raw_token,
    }


async def accept_client_invitation(
    session: AsyncSession,
    *,
    invite_token: str,
    full_name: str,
    password: str,
    allow_read_reviews: bool = True,
    allow_ai_analysis: bool = True,
    allow_draft_responses: bool = True,
    allow_publish_google_replies: bool = False,
    allow_manage_google_integrations: bool = False,
    allow_export_reports: bool = True,
    settings: Settings,
    request: Request | None = None,
) -> dict[str, Any]:
    """Client owner accepts invitation, creates sovereign client tenant & sets explicit agency grants."""
    token_hash = hashlib.sha256(invite_token.strip().encode("utf-8")).hexdigest()
    inv = (
        await session.execute(
            select(ClientInvitation).where(ClientInvitation.token_hash == token_hash)
        )
    ).scalar_one_or_none()
    if inv is None:
        raise AppError(
            code="INVITATION_INVALID",
            message="Client invitation token is invalid.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    now = datetime.now(UTC)
    exp = inv.expires_at if inv.expires_at.tzinfo else inv.expires_at.replace(tzinfo=UTC)
    if inv.status != "pending" or exp < now:
        raise AppError(
            code="INVITATION_EXPIRED",
            message="Client invitation is no longer pending or has expired.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    client = (
        await session.execute(
            select(Client).where(
                Client.id == inv.client_id, Client.tenant_id == inv.tenant_id
            )
        )
    ).scalar_one()

    # Create or load sovereign client tenant (`agency_client`) owned by the client owner
    if client.linked_tenant_id is not None:
        client_tenant = (
            await session.execute(
                select(Tenant).where(Tenant.id == client.linked_tenant_id)
            )
        ).scalar_one()
    else:
        slug_base = auth_service.slugify(f"{client.slug}-client-{secrets.token_hex(3)}")
        client_tenant = Tenant(
            slug=slug_base,
            name=client.name,
            tenant_type=TenantType.AGENCY_CLIENT.value,
            parent_tenant_id=inv.tenant_id,
            status="active",
            plan_tier="starter",
        )
        session.add(client_tenant)
        await session.flush()
        client.linked_tenant_id = client_tenant.id
        client.status = "active"

    # Create or attach invited user as BUSINESS_OWNER (or invited_role) on their sovereign tenant
    user = (
        await session.execute(select(User).where(User.email == inv.invited_email))
    ).scalar_one_or_none()
    if user is None:
        user = User(
            email=inv.invited_email,
            full_name=full_name.strip(),
            password_hash=hash_password(password),
            email_verified=True,
            email_verified_at=now,
            auth_provider="email",
            is_active=True,
        )
        session.add(user)
        await session.flush()

    existing_mem = (
        await session.execute(
            select(TenantMember).where(
                TenantMember.tenant_id == client_tenant.id,
                TenantMember.user_id == user.id,
            )
        )
    ).scalar_one_or_none()
    if existing_mem is None:
        existing_mem = TenantMember(
            tenant_id=client_tenant.id,
            user_id=user.id,
            role=inv.invited_role,
            status="active",
            joined_at=now,
        )
        session.add(existing_mem)
        await session.flush()

    # Create or update explicit client-owner controlled ClientAccessGrant
    grant = (
        await session.execute(
            select(ClientAccessGrant).where(
                ClientAccessGrant.tenant_id == inv.tenant_id,
                ClientAccessGrant.client_id == client.id,
            )
        )
    ).scalar_one_or_none()
    if grant is None:
        grant = ClientAccessGrant(
            tenant_id=inv.tenant_id,
            client_id=client.id,
            client_tenant_id=client_tenant.id,
            granted_by_user_id=user.id,
            allow_read_reviews=allow_read_reviews,
            allow_ai_analysis=allow_ai_analysis,
            allow_draft_responses=allow_draft_responses,
            allow_publish_google_replies=allow_publish_google_replies,
            allow_manage_google_integrations=allow_manage_google_integrations,
            allow_export_reports=allow_export_reports,
            is_revoked=False,
        )
        session.add(grant)
    else:
        grant.allow_read_reviews = allow_read_reviews
        grant.allow_ai_analysis = allow_ai_analysis
        grant.allow_draft_responses = allow_draft_responses
        grant.allow_publish_google_replies = allow_publish_google_replies
        grant.allow_manage_google_integrations = allow_manage_google_integrations
        grant.allow_export_reports = allow_export_reports
        grant.is_revoked = False
        grant.revoked_at = None
        grant.granted_by_user_id = user.id

    inv.status = "accepted"
    inv.accepted_at = now
    await session.flush()

    session_tokens = await auth_service.create_user_session(
        session,
        settings=settings,
        user=user,
        active_tenant_id=client_tenant.id,
        role=RoleName(existing_mem.role),
        auth_method="invitation",
        request=request,
    )
    session.add(
        AuditLog(
            tenant_id=client_tenant.id,
            actor_user_id=user.id,
            action="client.invitation_accepted",
            resource_type="client_access_grant",
            resource_id=str(grant.id),
            outcome="success",
            details={
                "agency_tenant_id": str(inv.tenant_id),
                "allow_publish_google_replies": grant.allow_publish_google_replies,
                "allow_manage_google_integrations": grant.allow_manage_google_integrations,
            },
        )
    )
    await session.flush()
    return {
        "client_tenant": {"id": str(client_tenant.id), "name": client_tenant.name},
        "access_grant": serialize_grant(grant),
        "session": session_tokens,
    }


async def update_client_access_grant(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    grant_id: UUID,
    updates: dict[str, Any],
) -> dict[str, Any]:
    """Strictly enforces ONLY the sovereign Client Owner (or SUPER_ADMIN) can alter agency grants."""
    grant = (
        await session.execute(
            select(ClientAccessGrant).where(ClientAccessGrant.id == grant_id)
        )
    ).scalar_one_or_none()
    if grant is None:
        raise ResourceNotFoundError("ClientAccessGrant", str(grant_id))

    if (
        not principal.is_super_admin
        and principal.tenant_id not in {grant.tenant_id, grant.client_tenant_id}
    ):
        raise ResourceNotFoundError("ClientAccessGrant", str(grant_id))

    is_sovereign_client_owner = (
        principal.tenant_id == grant.client_tenant_id
        and principal.role == RoleName.BUSINESS_OWNER
    )
    if not (principal.is_super_admin or is_sovereign_client_owner):
        session.add(
            AuditLog(
                tenant_id=principal.tenant_id,
                actor_user_id=principal.user_id,
                action="client.access_grant_tamper_blocked",
                resource_type="client_access_grant",
                resource_id=str(grant.id),
                outcome="denied",
                details={"actor_role": principal.role.value},
            )
        )
        await session.flush()
        raise AppError(
            code="CLIENT_OWNER_CONSENT_REQUIRED",
            message=(
                "Only the sovereign Client Owner can grant, modify, or revoke an agency's "
                "access to client Google integrations and data."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )

    for field_name in (
        "allow_read_reviews",
        "allow_ai_analysis",
        "allow_draft_responses",
        "allow_publish_google_replies",
        "allow_manage_google_integrations",
        "allow_export_reports",
        "is_revoked",
    ):
        if field_name in updates and updates[field_name] is not None:
            setattr(grant, field_name, bool(updates[field_name]))

    if grant.is_revoked:
        grant.revoked_at = datetime.now(UTC)
        grant.allow_publish_google_replies = False
        grant.allow_manage_google_integrations = False
    else:
        grant.revoked_at = None

    grant.granted_by_user_id = principal.user_id
    session.add(
        AuditLog(
            tenant_id=grant.client_tenant_id,
            actor_user_id=principal.user_id,
            action="client.access_grant_updated",
            resource_type="client_access_grant",
            resource_id=str(grant.id),
            outcome="success",
            details=serialize_grant(grant),
        )
    )
    await session.flush()
    return serialize_grant(grant)


async def assert_agency_client_google_access(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    client_id: UUID,
    required_capability: Literal[
        "read_reviews",
        "ai_analysis",
        "draft_responses",
        "publish_google_replies",
        "manage_google_integrations",
        "export_reports",
    ],
) -> dict[str, Any]:
    """Never allow an agency to access a client's Google account beyond explicitly granted permissions."""
    client = await enforce_agency_client_access(
        session, principal=principal, client_id=client_id
    )
    grant = (
        await session.execute(
            select(ClientAccessGrant).where(
                ClientAccessGrant.tenant_id == principal.tenant_id,
                ClientAccessGrant.client_id == client.id,
            )
        )
    ).scalar_one_or_none()

    if grant is None or grant.is_revoked:
        session.add(
            AuditLog(
                tenant_id=principal.tenant_id,
                actor_user_id=principal.user_id,
                action="agency.client_google_access_denied",
                resource_type="client",
                resource_id=str(client.id),
                outcome="denied",
                details={"required_capability": required_capability, "reason": "no_active_grant"},
            )
        )
        await session.flush()
        raise AppError(
            code="CLIENT_GOOGLE_ACCESS_DENIED",
            message=(
                f"Agency lacks active client-owner consent for '{required_capability}' "
                "on this client's connected Google account."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )

    flag_attr = f"allow_{required_capability}"
    if not bool(getattr(grant, flag_attr, False)):
        session.add(
            AuditLog(
                tenant_id=principal.tenant_id,
                actor_user_id=principal.user_id,
                action="agency.client_google_access_denied",
                resource_type="client",
                resource_id=str(client.id),
                outcome="denied",
                details={
                    "required_capability": required_capability,
                    "reason": "capability_not_granted_by_client_owner",
                },
            )
        )
        await session.flush()
        raise AppError(
            code="CLIENT_GOOGLE_ACCESS_DENIED",
            message=(
                f"Client Owner has NOT granted '{required_capability}' permission to this agency."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )

    return {
        "authorized": True,
        "client_id": str(client.id),
        "capability": required_capability,
        "grant": serialize_grant(grant),
    }


# ---------------------------------------------------------------------------
# Agency Team Client-Level Assignments & Agency Usage Monitoring
# ---------------------------------------------------------------------------


async def assign_team_member_clients(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    member_id: UUID,
    client_scope_ids: list[UUID],
) -> dict[str, Any]:
    member = (
        await session.execute(
            select(TenantMember).where(
                TenantMember.id == member_id,
                TenantMember.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if member is None:
        raise ResourceNotFoundError("TenantMember", str(member_id))

    # Validate every client_id belongs to THIS agency tenant
    if client_scope_ids:
        owned_ids = set(
            (
                await session.execute(
                    select(Client.id).where(
                        Client.tenant_id == principal.tenant_id,
                        Client.id.in_(client_scope_ids),
                    )
                )
            )
            .scalars()
            .all()
        )
        missing = [str(cid) for cid in client_scope_ids if cid not in owned_ids]
        if missing:
            raise ResourceNotFoundError("Client", ", ".join(missing))

    member.client_scope_ids = [str(cid) for cid in client_scope_ids]
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="agency.member_client_scope_updated",
            resource_type="tenant_member",
            resource_id=str(member.id),
            outcome="success",
            details={"client_scope_ids": member.client_scope_ids},
        )
    )
    await session.flush()
    return {
        "member_id": str(member.id),
        "user_id": str(member.user_id),
        "role": member.role,
        "client_scope_ids": member.client_scope_ids,
    }


async def get_agency_usage_monitoring(
    session: AsyncSession, *, tenant_id: UUID
) -> dict[str, Any]:
    sub = (
        await session.execute(
            select(Subscription).where(Subscription.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    ai_budget = await intelligence_service.get_tenant_ai_budget(
        session, tenant_id=tenant_id
    )
    clients = (
        await session.execute(select(Client).where(Client.tenant_id == tenant_id))
    ).scalars().all()
    locations_count = int(
        (
            await session.execute(
                select(func.count(Location.id)).where(Location.tenant_id == tenant_id)
            )
        ).scalar_one()
    )
    seats_count = int(
        (
            await session.execute(
                select(func.count(TenantMember.id)).where(
                    TenantMember.tenant_id == tenant_id
                )
            )
        ).scalar_one()
    )
    integrations_count = int(
        (
            await session.execute(
                select(func.count(Integration.id)).where(
                    Integration.tenant_id == tenant_id
                )
            )
        ).scalar_one()
    )

    per_client_usage = []
    for cli in clients:
        c_locs = int(
            (
                await session.execute(
                    select(func.count(Location.id)).where(
                        Location.tenant_id == tenant_id, Location.client_id == cli.id
                    )
                )
            ).scalar_one()
        )
        c_revs = int(
            (
                await session.execute(
                    select(func.count(Review.id)).where(
                        Review.tenant_id == tenant_id, Review.client_id == cli.id
                    )
                )
            ).scalar_one()
        )
        c_reps = int(
            (
                await session.execute(
                    select(func.count(Report.id)).where(
                        Report.tenant_id == tenant_id, Report.client_id == cli.id
                    )
                )
            ).scalar_one()
        )
        per_client_usage.append(
            {
                "client_id": str(cli.id),
                "client_name": cli.name,
                "locations_used": c_locs,
                "reviews_stored": c_revs,
                "reports_prepared": c_reps,
            }
        )

    wl_eligible, plan_tier = await is_white_label_eligible(session, tenant_id=tenant_id)
    return {
        "tenant_id": str(tenant_id),
        "plan_tier": plan_tier,
        "white_label_enabled": wl_eligible,
        "clients_used": len(clients),
        "client_limit": sub.client_limit if sub else 1,
        "locations_used": locations_count,
        "location_limit": sub.location_limit if sub else 3,
        "seats_used": seats_count,
        "seat_limit": sub.seat_limit if sub else 5,
        "connected_integrations": integrations_count,
        "ai_budget": ai_budget,
        "per_client_usage": per_client_usage,
    }


# ---------------------------------------------------------------------------
# White-Label Settings & Public Login Branding Resolver
# ---------------------------------------------------------------------------


async def get_white_label_settings(
    session: AsyncSession, *, tenant_id: UUID
) -> dict[str, Any]:
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == tenant_id))
    ).scalar_one()
    eligible, plan_tier = await is_white_label_eligible(session, tenant_id=tenant_id)
    raw = tenant.white_label_settings or default_white_label_config(tenant.name)
    merged = {**default_white_label_config(tenant.name), **raw}
    return {
        "tenant_id": str(tenant_id),
        "agency_slug": tenant.slug,
        "plan_tier": plan_tier,
        "white_label_eligible": eligible,
        "settings": merged,
    }


async def update_white_label_settings(
    session: AsyncSession,
    *,
    principal: AuthPrincipal,
    payload: WhiteLabelConfigPayload,
) -> dict[str, Any]:
    eligible, plan_tier = await is_white_label_eligible(
        session, tenant_id=principal.tenant_id
    )
    if not eligible:
        raise AppError(
            code="WHITE_LABEL_PLAN_REQUIRED",
            message=(
                f"White-label branding requires an eligible Agency or Enterprise subscription "
                f"(current plan: '{plan_tier}')."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )

    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one()

    dumped = payload.model_dump(mode="json")
    hostname = dumped["custom_domain"].get("hostname")
    if hostname:
        # Ensure hostname is not already claimed by another tenant
        other_tenants = (
            await session.execute(
                select(Tenant).where(Tenant.id != principal.tenant_id)
            )
        ).scalars().all()
        for other in other_tenants:
            other_host = (other.white_label_settings or {}).get("custom_domain", {}).get("hostname")
            if other_host and other_host.lower() == hostname.lower():
                raise AppError(
                    code="CUSTOM_DOMAIN_IN_USE",
                    message=f"Custom domain '{hostname}' is already configured by another workspace.",
                    status_code=status.HTTP_409_CONFLICT,
                )
        dumped["custom_domain"]["dns_txt_record"] = _compute_dns_txt(
            principal.tenant_id, hostname
        )
        if dumped["custom_domain"]["verification_status"] == "unconfigured":
            dumped["custom_domain"]["verification_status"] = "pending_dns"
            dumped["custom_domain"]["ssl_status"] = "pending_tls"
    else:
        dumped["custom_domain"]["verification_status"] = "unconfigured"
        dumped["custom_domain"]["dns_txt_record"] = None
        dumped["custom_domain"]["ssl_status"] = "unconfigured"

    tenant.white_label_settings = dumped
    session.add(
        AuditLog(
            tenant_id=principal.tenant_id,
            actor_user_id=principal.user_id,
            action="agency.white_label_updated",
            resource_type="tenant",
            resource_id=str(tenant.id),
            outcome="success",
            details={
                "brand_name": dumped["brand_name"],
                "custom_domain": hostname,
            },
        )
    )
    await session.flush()
    return await get_white_label_settings(session, tenant_id=principal.tenant_id)


async def resolve_public_branding(
    session: AsyncSession,
    *,
    agency_slug: str | None = None,
    custom_domain: str | None = None,
) -> dict[str, Any]:
    """Public login-screen white-label resolver (returns only safe public branding fields)."""
    target_tenant: Tenant | None = None
    if agency_slug:
        target_tenant = (
            await session.execute(
                select(Tenant).where(Tenant.slug == agency_slug.strip().lower())
            )
        ).scalar_one_or_none()
    elif custom_domain:
        host = custom_domain.strip().lower()
        candidates = (
            await session.execute(
                select(Tenant).where(Tenant.tenant_type == TenantType.MARKETING_AGENCY.value)
            )
        ).scalars().all()
        for t in candidates:
            cd = (t.white_label_settings or {}).get("custom_domain", {})
            if (cd.get("hostname") or "").lower() == host:
                target_tenant = t
                break

    if target_tenant is None:
        return {
            "white_labeled": False,
            "brand_name": "AI ReviewGuard",
            "logo_url": None,
            "primary_color_hex": "#1D4ED8",
            "secondary_color_hex": "#0F172A",
            "login_branding": {
                "headline": "Sign in to AI ReviewGuard",
                "subheadline": "AI-powered reputation intelligence by IMPACT Enterprise.",
                "background_accent_hex": "#0F172A",
                "hide_powered_by": False,
            },
        }

    eligible, _ = await is_white_label_eligible(session, tenant_id=target_tenant.id)
    if not eligible or not target_tenant.white_label_settings:
        return {
            "white_labeled": False,
            "brand_name": "AI ReviewGuard",
            "logo_url": None,
            "primary_color_hex": "#1D4ED8",
            "secondary_color_hex": "#0F172A",
            "login_branding": {
                "headline": "Sign in to AI ReviewGuard",
                "subheadline": "AI-powered reputation intelligence by IMPACT Enterprise.",
                "background_accent_hex": "#0F172A",
                "hide_powered_by": False,
            },
        }

    wl = target_tenant.white_label_settings
    return {
        "white_labeled": True,
        "agency_slug": target_tenant.slug,
        "brand_name": wl.get("brand_name") or target_tenant.name,
        "logo_url": wl.get("logo_url"),
        "primary_color_hex": wl.get("primary_color_hex", "#1D4ED8"),
        "secondary_color_hex": wl.get("secondary_color_hex", "#0F172A"),
        "login_branding": wl.get("login_branding", {}),
    }


async def get_agency_workspace_overview(
    session: AsyncSession, *, principal: AuthPrincipal
) -> dict[str, Any]:
    """Return agency workspace summary: tenant, usage, scoped clients, team & white-label status."""
    tenant = (
        await session.execute(select(Tenant).where(Tenant.id == principal.tenant_id))
    ).scalar_one()
    usage = await get_agency_usage_monitoring(session, tenant_id=principal.tenant_id)
    clients = await list_agency_clients(session, principal=principal)
    wl = await get_white_label_settings(session, tenant_id=principal.tenant_id)

    member_rows = (
        await session.execute(
            select(TenantMember, User)
            .join(User, User.id == TenantMember.user_id)
            .where(TenantMember.tenant_id == principal.tenant_id)
            .order_by(TenantMember.created_at.asc())
        )
    ).all()
    team = [
        {
            "member_id": str(m.id),
            "user_id": str(u.id),
            "full_name": u.full_name,
            "email": u.email,
            "role": m.role,
            "status": m.status,
            "client_scope_ids": list(m.client_scope_ids or []),
        }
        for m, u in member_rows
    ]

    return {
        "agency": {
            "id": str(tenant.id),
            "name": tenant.name,
            "slug": tenant.slug,
            "tenant_type": tenant.tenant_type,
            "plan_tier": usage["plan_tier"],
            "white_label_enabled": usage["white_label_enabled"],
        },
        "usage": usage,
        "clients": clients,
        "team": team,
        "white_label": wl,
    }
