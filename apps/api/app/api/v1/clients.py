"""Versioned Tenant-Scoped Clients API with strict IDOR protection."""
from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.core.rbac import Permission, RoleName
from app.core.security import AuthPrincipal, require_permission
from app.db.models import Client
from app.db.session import get_db_session
from app.services import agency_service
from app.services.audit import record_audit_event
from app.services.auth_service import slugify

router = APIRouter(prefix="/clients", tags=["Clients"])


class CreateClientRequest(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    industry: str | None = Field(default=None, max_length=100)
    website_url: str | None = Field(default=None, max_length=255)
    contact_email: EmailStr | None = None
    status: str = Field(default="active", pattern="^(active|onboarding|inactive|archived)$")


class UpdateClientRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    industry: str | None = None
    website_url: str | None = None
    contact_email: EmailStr | None = None
    status: str | None = Field(default=None, pattern="^(active|onboarding|inactive|archived)$")


def _serialize_client(client: Client) -> dict[str, Any]:
    return {
        "id": str(client.id),
        "tenant_id": str(client.tenant_id),
        "name": client.name,
        "slug": client.slug,
        "industry": client.industry,
        "website_url": client.website_url,
        "contact_email": client.contact_email,
        "status": client.status,
        "created_at": client.created_at.isoformat(),
        "updated_at": client.updated_at.isoformat(),
    }


@router.get("", summary="List clients belonging to the active tenant")
async def list_clients(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(Client)
            .where(Client.tenant_id == principal.tenant_id)
            .order_by(Client.created_at.desc())
        )
    ).scalars().all()
    if principal.role == RoleName.AGENCY_MANAGER:
        scope = await agency_service.get_member_client_scope(db, principal=principal)
        if scope is not None:
            rows = [c for c in rows if str(c.id) in scope]
    return {"items": [_serialize_client(c) for c in rows]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a client inside the active tenant")
async def create_client(
    payload: CreateClientRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_CREATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    slug = slugify(payload.name)
    duplicate = (
        await db.execute(
            select(Client.id).where(
                Client.tenant_id == principal.tenant_id, Client.slug == slug
            )
        )
    ).scalar_one_or_none()
    if duplicate is not None:
        raise AppError(
            code="CLIENT_SLUG_CONFLICT",
            message=f"A client with slug '{slug}' already exists in this tenant.",
            status_code=status.HTTP_409_CONFLICT,
        )

    client = Client(
        tenant_id=principal.tenant_id,
        account_manager_user_id=principal.user_id,
        name=payload.name.strip(),
        slug=slug,
        industry=payload.industry,
        website_url=payload.website_url,
        contact_email=str(payload.contact_email) if payload.contact_email else None,
        status=payload.status,
    )
    db.add(client)
    await db.flush()
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="client.created",
        resource_type="client",
        resource_id=client.id,
        request=request,
        details={"slug": client.slug},
    )
    await db.commit()
    return _serialize_client(client)


@router.get("/{client_id}", summary="Get client by ID (tenant-isolated against IDOR)")
async def get_client(
    client_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    client = await agency_service.enforce_agency_client_access(
        db, principal=principal, client_id=client_id
    )
    return _serialize_client(client)


@router.patch("/{client_id}", summary="Update client belonging to active tenant")
async def update_client(
    client_id: UUID,
    payload: UpdateClientRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_UPDATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    client = await agency_service.enforce_agency_client_access(
        db, principal=principal, client_id=client_id
    )

    if payload.name is not None:
        client.name = payload.name.strip()
    if payload.industry is not None:
        client.industry = payload.industry
    if payload.website_url is not None:
        client.website_url = payload.website_url
    if payload.contact_email is not None:
        client.contact_email = str(payload.contact_email)
    if payload.status is not None:
        client.status = payload.status

    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="client.updated",
        resource_type="client",
        resource_id=client.id,
        request=request,
    )
    await db.commit()
    return _serialize_client(client)


@router.delete("/{client_id}", summary="Delete client belonging to active tenant")
async def delete_client(
    client_id: UUID,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_DELETE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    client = await agency_service.enforce_agency_client_access(
        db, principal=principal, client_id=client_id
    )

    await db.delete(client)
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="client.deleted",
        resource_type="client",
        resource_id=client_id,
        request=request,
    )
    await db.commit()
    return {"deleted": True, "client_id": str(client_id)}
