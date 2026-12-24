"""Versioned Phase 8 Agency Management, Client Sovereignty & White-Label APIs."""
from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import AppError, ResourceNotFoundError
from app.core.rbac import Permission
from app.core.security import (
    AuthPrincipal,
    require_permission,
    resolve_authenticated_principal,
)
from app.db.models import ClientAccessGrant
from app.db.session import get_db_session
from app.services import agency_service
from app.services.agency_service import WhiteLabelConfigPayload

router = APIRouter(prefix="/agency", tags=["Agency Management & White-Label"])


class AgencyRegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=10, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    agency_name: str = Field(min_length=2, max_length=140)
    plan_tier: Literal["starter", "agency", "agency_pro", "enterprise"] = "agency"


class AgencyCreateClientRequest(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    industry: str | None = Field(default=None, max_length=100)
    website_url: str | None = Field(default=None, max_length=255)
    contact_email: EmailStr | None = None


class AgencyCreateClientLocationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    city: str | None = Field(default=None, max_length=100)
    region: str | None = Field(default=None, max_length=100)
    country_code: str | None = Field(default="US", min_length=2, max_length=2)
    google_location_id: str | None = Field(default=None, max_length=255)


class AgencyInviteClientRequest(BaseModel):
    invited_email: EmailStr
    invited_role: Literal["BUSINESS_OWNER", "BUSINESS_MANAGER", "ANALYST"] = "BUSINESS_OWNER"
    requested_google_scopes: list[
        Literal[
            "read_reviews",
            "ai_analysis",
            "draft_responses",
            "publish_google_replies",
            "manage_google_integrations",
            "export_reports",
        ]
    ] = Field(default_factory=lambda: ["read_reviews", "ai_analysis", "draft_responses"])


class AcceptClientInvitationRequest(BaseModel):
    invite_token: str = Field(min_length=16, max_length=256)
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=10, max_length=128)
    allow_read_reviews: bool = True
    allow_ai_analysis: bool = True
    allow_draft_responses: bool = True
    allow_publish_google_replies: bool = False
    allow_manage_google_integrations: bool = False
    allow_export_reports: bool = True


class UpdateClientAccessGrantRequest(BaseModel):
    allow_read_reviews: bool | None = None
    allow_ai_analysis: bool | None = None
    allow_draft_responses: bool | None = None
    allow_publish_google_replies: bool | None = None
    allow_manage_google_integrations: bool | None = None
    allow_export_reports: bool | None = None
    is_revoked: bool | None = None


class AgencyGoogleAccessCheckRequest(BaseModel):
    required_capability: Literal[
        "read_reviews",
        "ai_analysis",
        "draft_responses",
        "publish_google_replies",
        "manage_google_integrations",
        "export_reports",
    ]


class AssignMemberClientsRequest(BaseModel):
    client_scope_ids: list[UUID] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Public Agency Registration & Login White-Label Branding Resolver
# ---------------------------------------------------------------------------


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    summary="Register a marketing_agency workspace with AGENCY_OWNER and subscription tier",
)
async def register_agency_account(
    payload: AgencyRegisterRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await agency_service.register_agency(
        session,
        email=str(payload.email),
        password=payload.password,
        full_name=payload.full_name,
        agency_name=payload.agency_name,
        plan_tier=payload.plan_tier,
        settings=settings,
        request=request,
    )
    await session.commit()
    return result


@router.get(
    "/branding/public",
    summary="Resolve public white-label login branding by agency slug or custom domain",
)
async def get_public_agency_branding(
    session: Annotated[AsyncSession, Depends(get_db_session)],
    agency_slug: Annotated[str | None, Query()] = None,
    domain: Annotated[str | None, Query()] = None,
) -> dict[str, Any]:
    return await agency_service.resolve_public_branding(
        session, agency_slug=agency_slug, custom_domain=domain
    )


# ---------------------------------------------------------------------------
# Agency Workspace Overview & Usage Monitoring
# ---------------------------------------------------------------------------


@router.get(
    "/workspace",
    summary="Agency workspace overview: usage, scoped clients, team & white-label status",
)
async def get_agency_workspace(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await agency_service.get_agency_workspace_overview(
        session, principal=principal
    )


@router.get(
    "/usage",
    summary="Agency usage monitoring (clients, locations, seats, integrations & AI budget)",
)
async def get_agency_usage(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await agency_service.get_agency_usage_monitoring(
        session, tenant_id=principal.tenant_id
    )


# ---------------------------------------------------------------------------
# Agency Clients, Multi-Locations & Client-Level Permissions
# ---------------------------------------------------------------------------


@router.get(
    "/clients",
    summary="List agency clients (strictly scoped to assigned clients for AGENCY_MANAGER)",
)
async def list_agency_clients(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    items = await agency_service.list_agency_clients(session, principal=principal)
    return {"count": len(items), "items": items}


@router.post(
    "/clients",
    status_code=status.HTTP_201_CREATED,
    summary="Create a managed agency client within subscription client limits",
)
async def create_agency_client(
    payload: AgencyCreateClientRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_CREATE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await agency_service.create_agency_client(
        session,
        principal=principal,
        name=payload.name,
        industry=payload.industry,
        website_url=payload.website_url,
        contact_email=str(payload.contact_email) if payload.contact_email else None,
    )
    await session.commit()
    return created


@router.get(
    "/clients/{client_id}",
    summary="Get agency client details (enforces cross-agency isolation & manager scope)",
)
async def get_agency_client(
    client_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    client = await agency_service.enforce_agency_client_access(
        session, principal=principal, client_id=client_id
    )
    return await agency_service.serialize_agency_client(
        session, tenant_id=principal.tenant_id, client=client
    )


@router.post(
    "/clients/{client_id}/locations",
    status_code=status.HTTP_201_CREATED,
    summary="Add one of multiple locations under a managed agency client",
)
async def add_client_location(
    client_id: UUID,
    payload: AgencyCreateClientLocationRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_CREATE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await agency_service.create_client_location(
        session,
        principal=principal,
        client_id=client_id,
        name=payload.name,
        city=payload.city,
        region=payload.region,
        country_code=payload.country_code,
        google_location_id=payload.google_location_id,
    )
    await session.commit()
    return created


# ---------------------------------------------------------------------------
# Client Invitations & Sovereign Client-Owner Google Access Grants
# ---------------------------------------------------------------------------


@router.post(
    "/clients/{client_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    summary="Invite a client owner/manager to take sovereign control over integrations & grants",
)
async def create_client_invitation(
    client_id: UUID,
    payload: AgencyInviteClientRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_UPDATE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await agency_service.invite_client_owner(
        session,
        principal=principal,
        client_id=client_id,
        invited_email=str(payload.invited_email),
        invited_role=payload.invited_role,
        requested_google_scopes=list(payload.requested_google_scopes),
    )
    await session.commit()
    return created


@router.post(
    "/invitations/accept",
    status_code=status.HTTP_201_CREATED,
    summary="Accept a client invitation, create sovereign client tenant & set agency access grants",
)
async def accept_client_invitation(
    payload: AcceptClientInvitationRequest,
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await agency_service.accept_client_invitation(
        session,
        invite_token=payload.invite_token,
        full_name=payload.full_name,
        password=payload.password,
        allow_read_reviews=payload.allow_read_reviews,
        allow_ai_analysis=payload.allow_ai_analysis,
        allow_draft_responses=payload.allow_draft_responses,
        allow_publish_google_replies=payload.allow_publish_google_replies,
        allow_manage_google_integrations=payload.allow_manage_google_integrations,
        allow_export_reports=payload.allow_export_reports,
        settings=settings,
        request=request,
    )
    await session.commit()
    return result


@router.get(
    "/clients/{client_id}/access-grant",
    summary="Inspect current client-owner consent grant for a managed client",
)
async def get_client_access_grant(
    client_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    client = await agency_service.enforce_agency_client_access(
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
    if grant is None:
        raise ResourceNotFoundError("ClientAccessGrant", str(client_id))
    return agency_service.serialize_grant(grant)


@router.put(
    "/client-access/{grant_id}",
    summary="Client Owner ONLY: grant, narrow, or revoke agency access to client Google/data",
)
async def update_client_access_grant(
    grant_id: UUID,
    payload: UpdateClientAccessGrantRequest,
    principal: Annotated[AuthPrincipal, Depends(resolve_authenticated_principal)],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    try:
        updated = await agency_service.update_client_access_grant(
            session,
            principal=principal,
            grant_id=grant_id,
            updates=payload.model_dump(exclude_none=True),
        )
    except AppError:
        await session.commit()
        raise
    await session.commit()
    return updated


@router.post(
    "/clients/{client_id}/google-access-check",
    summary="Verify agency authorization against sovereign Client Owner Google access grant",
)
async def check_agency_client_google_access(
    client_id: UUID,
    payload: AgencyGoogleAccessCheckRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    try:
        result = await agency_service.assert_agency_client_google_access(
            session,
            principal=principal,
            client_id=client_id,
            required_capability=payload.required_capability,
        )
    except AppError:
        await session.commit()
        raise
    return result


# ---------------------------------------------------------------------------
# Team Client-Level Scope Assignments
# ---------------------------------------------------------------------------


@router.patch(
    "/team/{member_id}/assignments",
    summary="Assign specific managed clients to an agency team member (client-level permissions)",
)
async def assign_agency_member_clients(
    member_id: UUID,
    payload: AssignMemberClientsRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.MEMBERS_UPDATE_ROLE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await agency_service.assign_team_member_clients(
        session,
        principal=principal,
        member_id=member_id,
        client_scope_ids=payload.client_scope_ids,
    )
    await session.commit()
    return updated


# ---------------------------------------------------------------------------
# White-Label Configuration (Subscription-Eligible Agencies Only)
# ---------------------------------------------------------------------------


@router.get(
    "/white-label",
    summary="Get agency white-label settings and subscription eligibility",
)
async def get_agency_white_label(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.TENANTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    return await agency_service.get_white_label_settings(
        session, tenant_id=principal.tenant_id
    )


@router.put(
    "/white-label",
    summary="Update logo, colors, login/report/email branding & custom domain (eligible plans)",
)
async def update_agency_white_label(
    payload: WhiteLabelConfigPayload,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.TENANTS_UPDATE))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    updated = await agency_service.update_white_label_settings(
        session, principal=principal, payload=payload
    )
    await session.commit()
    return updated
