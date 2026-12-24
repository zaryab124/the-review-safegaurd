"""Versioned Roles & Granular Permissions inspection endpoints."""
from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from app.core.rbac import (
    ROLE_DEFAULT_PERMISSIONS,
    ROLE_DESCRIPTIONS,
    ROLE_RANK,
    Permission,
    RoleName,
)
from app.core.security import AuthPrincipal, require_permission

router = APIRouter(tags=["Roles & Permissions"])


@router.get("/roles", summary="List platform roles, hierarchy rank, and default granular permissions")
async def list_roles(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.ROLES_READ))],
) -> dict[str, Any]:
    return {
        "current_role": principal.role.value,
        "items": [
            {
                "role": role.value,
                "rank": ROLE_RANK[role],
                "description": ROLE_DESCRIPTIONS[role],
                "default_permissions": sorted(p.value for p in ROLE_DEFAULT_PERMISSIONS[role]),
            }
            for role in RoleName
        ],
    }


@router.get("/permissions", summary="List granular permission catalog and caller's effective grants")
async def list_permissions(
    principal: Annotated[AuthPrincipal, Depends(require_permission(Permission.PERMISSIONS_READ))],
) -> dict[str, Any]:
    return {
        "actor_role": principal.role.value,
        "is_super_admin": principal.is_super_admin,
        "effective_permissions": sorted(p.value for p in principal.permissions),
        "catalog": sorted(p.value for p in Permission),
    }
