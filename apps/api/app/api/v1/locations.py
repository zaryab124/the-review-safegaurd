"""Versioned Tenant-Scoped Locations API with cross-tenant FK & IDOR validation."""
from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AuthorizationError, ResourceNotFoundError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.models import Client, Location
from app.db.session import get_db_session
from app.services import billing_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/locations", tags=["Locations"])


class CreateLocationRequest(BaseModel):
    name: str = Field(min_length=2, max_length=140)
    client_id: UUID | None = None
    external_place_id: str | None = None
    address_line1: str | None = None
    city: str | None = None
    region: str | None = None
    postal_code: str | None = None
    country_code: str | None = None
    timezone: str = "UTC"


class UpdateLocationRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=140)
    city: str | None = None
    region: str | None = None
    timezone: str | None = None
    is_active: bool | None = None


def _serialize_location(loc: Location) -> dict[str, Any]:
    return {
        "id": str(loc.id),
        "tenant_id": str(loc.tenant_id),
        "client_id": str(loc.client_id) if loc.client_id else None,
        "name": loc.name,
        "external_place_id": loc.external_place_id,
        "address_line1": loc.address_line1,
        "city": loc.city,
        "region": loc.region,
        "postal_code": loc.postal_code,
        "country_code": loc.country_code,
        "timezone": loc.timezone,
        "is_active": loc.is_active,
        "created_at": loc.created_at.isoformat(),
        "updated_at": loc.updated_at.isoformat(),
    }


@router.get("", summary="List locations in the active tenant")
async def list_locations(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(Location)
            .where(Location.tenant_id == principal.tenant_id)
            .order_by(Location.created_at.desc())
        )
    ).scalars().all()
    return {"items": [_serialize_location(loc) for loc in rows]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create a location in the active tenant")
async def create_location(
    payload: CreateLocationRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_CREATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    # Prevent cross-tenant FK linking by validating client ownership inside same tenant
    if payload.client_id is not None:
        client = (
            await db.execute(
                select(Client.id).where(
                    Client.id == payload.client_id,
                    Client.tenant_id == principal.tenant_id,
                )
            )
        ).scalar_one_or_none()
        if client is None:
            raise AuthorizationError("Referenced client_id does not belong to the active tenant.")

    # Enforce Phase 9 connected_locations subscription quota
    await billing_service.enforce_usage_quota(
        db,
        tenant_id=principal.tenant_id,
        metric_name="connected_locations",
        increment=1,
    )

    location = Location(
        tenant_id=principal.tenant_id,
        client_id=payload.client_id,
        name=payload.name.strip(),
        external_place_id=payload.external_place_id,
        address_line1=payload.address_line1,
        city=payload.city,
        region=payload.region,
        postal_code=payload.postal_code,
        country_code=payload.country_code,
        timezone=payload.timezone,
        is_active=True,
    )
    db.add(location)
    await db.flush()
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="location.created",
        resource_type="location",
        resource_id=location.id,
        request=request,
        details={"name": location.name},
    )
    await db.commit()
    return _serialize_location(location)


@router.get("/{location_id}", summary="Get location by ID (tenant-isolated against IDOR)")
async def get_location(
    location_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    loc = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if loc is None:
        raise ResourceNotFoundError("Location", str(location_id))
    return _serialize_location(loc)


@router.patch("/{location_id}", summary="Update location in active tenant")
async def update_location(
    location_id: UUID,
    payload: UpdateLocationRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_UPDATE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    loc = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if loc is None:
        raise ResourceNotFoundError("Location", str(location_id))

    if payload.name is not None:
        loc.name = payload.name.strip()
    if payload.city is not None:
        loc.city = payload.city
    if payload.region is not None:
        loc.region = payload.region
    if payload.timezone is not None:
        loc.timezone = payload.timezone
    if payload.is_active is not None:
        loc.is_active = payload.is_active

    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="location.updated",
        resource_type="location",
        resource_id=loc.id,
        request=request,
    )
    await db.commit()
    return _serialize_location(loc)


@router.delete("/{location_id}", summary="Delete location in active tenant")
async def delete_location(
    location_id: UUID,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.LOCATIONS_DELETE))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    loc = (
        await db.execute(
            select(Location).where(
                Location.id == location_id,
                Location.tenant_id == principal.tenant_id,
            )
        )
    ).scalar_one_or_none()
    if loc is None:
        raise ResourceNotFoundError("Location", str(location_id))

    await db.delete(loc)
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="location.deleted",
        resource_type="location",
        resource_id=location_id,
        request=request,
    )
    await db.commit()
    return {"deleted": True, "location_id": str(location_id)}
