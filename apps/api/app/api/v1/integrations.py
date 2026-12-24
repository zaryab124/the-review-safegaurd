"""Versioned Integrations API with encrypted credentials & separate GBP OAuth flow."""
from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import CredentialEncryptor
from app.core.errors import AuthorizationError
from app.core.rbac import Permission
from app.core.security import AuthPrincipal, require_permission
from app.db.models import Integration
from app.db.session import get_db_session
from app.services import auth_service
from app.services.audit import record_audit_event

router = APIRouter(prefix="/integrations", tags=["Integrations"])


class CreateIntegrationRequest(BaseModel):
    provider: str = Field(min_length=2, max_length=60)
    oauth_purpose: Literal[
        "google_business_profile",
        "yelp",
        "trustpilot",
        "facebook",
        "slack",
        "webhook",
        "gemini_ai",
    ]
    external_account_id: str | None = None
    scopes: list[str] = Field(default_factory=list)
    credentials: dict[str, Any] = Field(default_factory=dict)


class GoogleGbpCallbackRequest(BaseModel):
    state: str = Field(min_length=16, max_length=256)
    code: str | None = None
    external_account_id: str | None = None


def _serialize_integration(item: Integration) -> dict[str, Any]:
    # NEVER expose credentials_encrypted or decrypted secrets in API responses
    return {
        "id": str(item.id),
        "tenant_id": str(item.tenant_id),
        "provider": item.provider,
        "oauth_purpose": item.oauth_purpose,
        "status": item.status,
        "external_account_id": item.external_account_id,
        "scopes": item.scopes,
        "credentials_stored": bool(item.credentials_encrypted),
        "credentials_key_version": item.credentials_key_version,
        "last_synced_at": item.last_synced_at.isoformat() if item.last_synced_at else None,
        "created_at": item.created_at.isoformat(),
    }


@router.get("", summary="List tenant integrations (credentials masked)")
async def list_integrations(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_READ))],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(Integration)
            .where(Integration.tenant_id == principal.tenant_id)
            .order_by(Integration.created_at.desc())
        )
    ).scalars().all()
    return {"items": [_serialize_integration(item) for item in rows]}


@router.post("", status_code=status.HTTP_201_CREATED, summary="Create integration with encrypted credentials")
async def create_integration(
    payload: CreateIntegrationRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("An active tenant is required.")

    encrypted: str | None = None
    if payload.credentials:
        encryptor = CredentialEncryptor(
            settings.credentials_encryption_key, settings.credentials_key_version
        )
        encrypted = encryptor.encrypt_dict(payload.credentials)

    integration = Integration(
        tenant_id=principal.tenant_id,
        provider=payload.provider,
        oauth_purpose=payload.oauth_purpose,
        status="connected" if encrypted else "dev_adapter",
        external_account_id=payload.external_account_id,
        scopes=payload.scopes,
        credentials_encrypted=encrypted,
        credentials_key_version=settings.credentials_key_version,
    )
    db.add(integration)
    await db.flush()
    await record_audit_event(
        db,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        action="integration.created",
        resource_type="integration",
        resource_id=integration.id,
        request=request,
        details={"provider": integration.provider, "oauth_purpose": integration.oauth_purpose},
    )
    await db.commit()
    return _serialize_integration(integration)


@router.get(
    "/google-business-profile/oauth/start",
    summary="Start separate Google Business Profile OAuth flow (business.manage scope)",
)
async def start_google_gbp_oauth(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
    client_id: UUID | None = None,
    location_id: UUID | None = None,
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("An active tenant is required.")
    res = await auth_service.start_google_gbp_integration_oauth(
        db,
        settings=settings,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        client_id=client_id,
        location_id=location_id,
    )
    await db.commit()
    return res


@router.post(
    "/google-business-profile/oauth/callback",
    summary="Complete Google Business Profile OAuth callback and store encrypted tokens",
)
async def complete_google_gbp_oauth(
    payload: GoogleGbpCallbackRequest,
    request: Request,
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.INTEGRATIONS_MANAGE))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[AsyncSession, Depends(get_db_session)],
) -> dict[str, Any]:
    if principal.tenant_id is None:
        raise AuthorizationError("An active tenant is required.")
    integration = await auth_service.complete_google_gbp_integration_oauth(
        db,
        settings=settings,
        tenant_id=principal.tenant_id,
        actor_user_id=principal.user_id,
        state=payload.state,
        code=payload.code,
        external_account_id=payload.external_account_id,
        request=request,
    )
    await db.commit()
    return _serialize_integration(integration)
