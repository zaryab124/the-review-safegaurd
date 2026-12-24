"""Versioned Phase 7 Review Analytics, Agency BI, CSV/PDF Exports & Schedules APIs."""
from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.rbac import Permission, RoleName
from app.core.security import AuthPrincipal, require_permission
from app.db.session import get_db_session
from app.services import agency_service, analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics & Business Intelligence"])


class CreateScheduleRequest(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    cadence: Literal["daily", "weekly", "monthly"] = "weekly"
    export_format: Literal["pdf", "csv", "both"] = "pdf"
    recipients: list[EmailStr] = Field(min_length=1, max_length=25)
    client_id: UUID | None = None
    location_id: UUID | None = None


class UpdateScheduleRequest(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=160)
    cadence: Literal["daily", "weekly", "monthly"] | None = None
    export_format: Literal["pdf", "csv", "both"] | None = None
    recipients: list[EmailStr] | None = Field(default=None, min_length=1, max_length=25)
    is_active: bool | None = None


@router.get(
    "/dashboard",
    summary="Tenant-isolated business dashboard, advanced analytics & grounded AI insights",
)
async def business_dashboard_analytics(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REVIEWS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    location_id: Annotated[UUID | None, Query()] = None,
    client_id: Annotated[UUID | None, Query()] = None,
) -> dict[str, Any]:
    allowed_clients: set[str] | None = None
    if principal.role == RoleName.AGENCY_MANAGER:
        allowed_clients = await agency_service.get_member_client_scope(
            session, principal=principal
        )
        if client_id is not None:
            await agency_service.enforce_agency_client_access(
                session, principal=principal, client_id=client_id
            )
    return await analytics_service.get_tenant_analytics_report(
        session,
        tenant_id=principal.tenant_id,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
        client_id=client_id,
        allowed_client_ids=allowed_clients,
    )


@router.get(
    "/agency",
    summary="Agency multi-client & multi-location comparative analytics",
)
async def agency_comparative_analytics(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    client_id: Annotated[UUID | None, Query()] = None,
    location_id: Annotated[UUID | None, Query()] = None,
) -> dict[str, Any]:
    allowed_clients: set[str] | None = None
    if principal.role == RoleName.AGENCY_MANAGER:
        allowed_clients = await agency_service.get_member_client_scope(
            session, principal=principal
        )
        if client_id is not None:
            await agency_service.enforce_agency_client_access(
                session, principal=principal, client_id=client_id
            )
    return await analytics_service.get_tenant_analytics_report(
        session,
        tenant_id=principal.tenant_id,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
        client_id=client_id,
        allowed_client_ids=allowed_clients,
    )


@router.get(
    "/agency/clients/{client_id}",
    summary="Generate client-specific agency analytics report",
)
async def agency_client_analytics_report(
    client_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.CLIENTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    location_id: Annotated[UUID | None, Query()] = None,
) -> dict[str, Any]:
    await agency_service.enforce_agency_client_access(
        session, principal=principal, client_id=client_id
    )
    return await analytics_service.get_tenant_analytics_report(
        session,
        tenant_id=principal.tenant_id,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
        client_id=client_id,
    )


@router.get(
    "/export",
    summary="Export tenant-isolated analytics report as real CSV or native PDF",
)
async def export_analytics_report(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
    export_format: Annotated[Literal["csv", "pdf"], Query(alias="format")] = "csv",
    start_date: Annotated[datetime | None, Query()] = None,
    end_date: Annotated[datetime | None, Query()] = None,
    location_id: Annotated[UUID | None, Query()] = None,
    client_id: Annotated[UUID | None, Query()] = None,
) -> Response:
    allowed_clients: set[str] | None = None
    if principal.role == RoleName.AGENCY_MANAGER:
        allowed_clients = await agency_service.get_member_client_scope(
            session, principal=principal
        )
        if client_id is not None:
            await agency_service.enforce_agency_client_access(
                session, principal=principal, client_id=client_id
            )
    payload_bytes, media_type, filename = await analytics_service.export_tenant_analytics(
        session,
        tenant_id=principal.tenant_id,
        export_format=export_format,
        start_date=start_date,
        end_date=end_date,
        location_id=location_id,
        client_id=client_id,
        allowed_client_ids=allowed_clients,
    )
    return Response(
        content=payload_bytes,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.get(
    "/schedules",
    summary="List scheduled analytics reporting summaries for the active tenant",
)
async def list_analytics_schedules(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_READ))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    items = await analytics_service.list_schedules(session, tenant_id=principal.tenant_id)
    return {"count": len(items), "items": items}


@router.post(
    "/schedules",
    status_code=status.HTTP_201_CREATED,
    summary="Create a scheduled analytics reporting summary",
)
async def create_analytics_schedule(
    payload: CreateScheduleRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    created = await analytics_service.create_schedule(
        session,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        name=payload.name,
        cadence=payload.cadence,
        export_format=payload.export_format,
        recipients=[str(r) for r in payload.recipients],
        client_id=payload.client_id,
        location_id=payload.location_id,
    )
    await session.commit()
    return created


@router.patch(
    "/schedules/{schedule_id}",
    summary="Update a scheduled analytics reporting summary",
)
async def update_analytics_schedule(
    schedule_id: UUID,
    payload: UpdateScheduleRequest,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    raw_updates = payload.model_dump(exclude_none=True)
    if "recipients" in raw_updates:
        raw_updates["recipients"] = [str(r) for r in raw_updates["recipients"]]
    updated = await analytics_service.update_schedule(
        session,
        tenant_id=principal.tenant_id,
        schedule_id=schedule_id,
        actor_user_id=principal.user_id,
        updates=raw_updates,
    )
    await session.commit()
    return updated


@router.delete(
    "/schedules/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a scheduled analytics reporting summary",
)
async def delete_analytics_schedule(
    schedule_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> Response:
    await analytics_service.delete_schedule(
        session,
        tenant_id=principal.tenant_id,
        schedule_id=schedule_id,
        actor_user_id=principal.user_id,
    )
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/schedules/{schedule_id}/run-now",
    summary="Immediately execute and queue notifications for a scheduled reporting summary",
)
async def run_analytics_schedule_now(
    schedule_id: UUID,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.REPORTS_DRAFT))],
    session: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    result = await analytics_service.dispatch_scheduled_summary_now(
        session,
        tenant_id=principal.tenant_id,
        schedule_id=schedule_id,
        actor_user_id=principal.user_id,
    )
    await session.commit()
    return result
