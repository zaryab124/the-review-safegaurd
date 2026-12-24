from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings, get_settings
from app.core.security import RequestAuthContext, resolve_auth_context
from app.schemas.platform import (
    PlatformModuleCapability,
    PlatformModulesResponse,
    TenantContextResponse,
)

router = APIRouter(prefix="/platform", tags=["Platform"])


@router.get(
    "/modules",
    response_model=PlatformModulesResponse,
    summary="List AI ReviewGuard modular service architecture and active adapter modes",
)
async def list_platform_modules(
    settings: Annotated[Settings, Depends(get_settings)],
) -> PlatformModulesResponse:
    return PlatformModulesResponse(
        organization=settings.organization_name,
        product="AI ReviewGuard",
        api_version="v1",
        multi_tenancy_model="shared-database + tenant_id + PostgreSQL Row-Level Security (FORCE RLS)",
        modules=[
            PlatformModuleCapability(
                id="review-ingestion",
                name="Review Ingestion",
                service_path="/services/review-ingestion",
                adapter_mode=settings.ingestion_adapter_mode,
                description="Normalizes incoming customer reviews across locations and review platforms.",
                phase_status="foundation_ready",
            ),
            PlatformModuleCapability(
                id="ai-intelligence",
                name="AI Policy & Suspicion Intelligence",
                service_path="/services/ai-intelligence",
                adapter_mode=settings.ai_provider_mode,
                description="Gemini-backed detection of suspicious patterns and potential platform policy violations.",
                phase_status="foundation_ready",
            ),
            PlatformModuleCapability(
                id="reporting",
                name="Evidence & Legitimate Reporting",
                service_path="/services/reporting",
                adapter_mode="production",
                description="Collects verifiable evidence items and drafts policy-grounded review reports.",
                phase_status="foundation_ready",
            ),
            PlatformModuleCapability(
                id="notifications",
                name="Tenant Alerts & Notifications",
                service_path="/services/notifications",
                adapter_mode=settings.notification_adapter_mode,
                description="Delivers tenant-isolated alerts for high-risk reviews and report milestones.",
                phase_status="foundation_ready",
            ),
        ],
    )


@router.get(
    "/context",
    response_model=TenantContextResponse,
    summary="Inspect resolved tenant & RBAC authentication context",
)
async def inspect_tenant_context(
    auth: Annotated[RequestAuthContext, Depends(resolve_auth_context)],
) -> TenantContextResponse:
    return TenantContextResponse(
        tenant_id=auth.tenant_id,
        actor_user_id=auth.actor_user_id,
        actor_email=auth.actor_email,
        role=auth.role,
        auth_mode=auth.auth_mode,
        rls_enforced=True,
    )
