from typing import Literal
from uuid import UUID

from pydantic import BaseModel


class PlatformModuleCapability(BaseModel):
    id: str
    name: str
    service_path: str
    adapter_mode: Literal["production", "dev_adapter"]
    description: str
    phase_status: Literal["foundation_ready", "active"]


class PlatformModulesResponse(BaseModel):
    organization: str
    product: str
    api_version: str
    multi_tenancy_model: str
    modules: list[PlatformModuleCapability]


class TenantContextResponse(BaseModel):
    tenant_id: UUID
    actor_user_id: UUID | None
    actor_email: str | None
    role: str
    auth_mode: Literal["jwt", "dev_adapter"]
    rls_enforced: bool
