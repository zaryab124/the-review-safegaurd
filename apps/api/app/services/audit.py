"""Immutable security & compliance audit logging service."""
from __future__ import annotations

from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.db.models import AuditLog

logger = get_logger(__name__)


async def record_audit_event(
    session: AsyncSession,
    *,
    action: str,
    resource_type: str,
    resource_id: str | UUID | None = None,
    tenant_id: UUID | None = None,
    actor_user_id: UUID | None = None,
    outcome: str = "success",
    request: Request | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an audit trail record into `audit_logs` within the active transaction."""
    request_id = getattr(request.state, "request_id", None) if request else None
    ip_address = request.client.host if (request and request.client) else None
    user_agent = request.headers.get("user-agent") if request else None

    entry = AuditLog(
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        outcome=outcome,
        request_id=request_id,
        ip_address=ip_address,
        user_agent=user_agent,
        details=details or {},
    )
    session.add(entry)
    logger.info(
        "audit_event_recorded",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        tenant_id=str(tenant_id) if tenant_id else None,
        outcome=outcome,
    )
    return entry
