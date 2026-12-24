"""Granular permission-based RBAC system for AI ReviewGuard.

Roles act as convenient permission bundles, while every authorization check
evaluates granular `Permission` grants (base role grants + member overrides).
"""
from __future__ import annotations

from collections.abc import Iterable
from enum import StrEnum


class RoleName(StrEnum):
    SUPER_ADMIN = "SUPER_ADMIN"
    AGENCY_OWNER = "AGENCY_OWNER"
    AGENCY_MANAGER = "AGENCY_MANAGER"
    BUSINESS_OWNER = "BUSINESS_OWNER"
    BUSINESS_MANAGER = "BUSINESS_MANAGER"
    ANALYST = "ANALYST"
    SUPPORT_AGENT = "SUPPORT_AGENT"


class TenantType(StrEnum):
    INDIVIDUAL_BUSINESS = "individual_business"
    MULTI_LOCATION_BUSINESS = "multi_location_business"
    MARKETING_AGENCY = "marketing_agency"
    AGENCY_CLIENT = "agency_client"
    PLATFORM_ADMIN = "platform_admin"


class Permission(StrEnum):
    # Platform administration
    PLATFORM_ADMIN = "platform:admin"
    PLATFORM_TENANTS_READ = "platform:tenants:read"
    PLATFORM_TENANTS_MANAGE = "platform:tenants:manage"
    PLATFORM_AUDIT_READ = "platform:audit:read"

    # Tenant management
    TENANTS_READ = "tenants:read"
    TENANTS_CREATE = "tenants:create"
    TENANTS_UPDATE = "tenants:update"
    TENANTS_DELETE = "tenants:delete"

    # Member & role management
    MEMBERS_READ = "members:read"
    MEMBERS_INVITE = "members:invite"
    MEMBERS_UPDATE_ROLE = "members:update_role"
    MEMBERS_REMOVE = "members:remove"
    ROLES_READ = "roles:read"
    PERMISSIONS_READ = "permissions:read"
    PERMISSIONS_MANAGE = "permissions:manage"

    # Agency clients & locations
    CLIENTS_READ = "clients:read"
    CLIENTS_CREATE = "clients:create"
    CLIENTS_UPDATE = "clients:update"
    CLIENTS_DELETE = "clients:delete"

    LOCATIONS_READ = "locations:read"
    LOCATIONS_CREATE = "locations:create"
    LOCATIONS_UPDATE = "locations:update"
    LOCATIONS_DELETE = "locations:delete"

    # Integrations (OAuth & credentials)
    INTEGRATIONS_READ = "integrations:read"
    INTEGRATIONS_MANAGE = "integrations:manage"

    # Core ReviewGuard domain operations
    REVIEWS_READ = "reviews:read"
    REVIEWS_TRIAGE = "reviews:triage"
    REVIEWS_ANALYZE = "reviews:analyze"
    EVIDENCE_READ = "evidence:read"
    EVIDENCE_MANAGE = "evidence:manage"
    POLICY_RULES_READ = "policy_rules:read"
    POLICY_RULES_MANAGE = "policy_rules:manage"
    REPORTS_READ = "reports:read"
    REPORTS_DRAFT = "reports:draft"
    REPORTS_APPROVE = "reports:approve"
    REPORTS_SUBMIT = "reports:submit"
    RESPONSES_READ = "responses:read"
    RESPONSES_DRAFT = "responses:draft"
    RESPONSES_APPROVE = "responses:approve"

    # Billing, usage, audit, notifications
    BILLING_READ = "billing:read"
    BILLING_MANAGE = "billing:manage"
    AUDIT_LOGS_READ = "audit_logs:read"
    NOTIFICATIONS_READ = "notifications:read"

    # Self-service account management
    ACCOUNT_READ = "account:read"
    ACCOUNT_UPDATE = "account:update"
    ACCOUNT_DELETE = "account:delete"


ALL_PERMISSIONS: frozenset[Permission] = frozenset(Permission)

ROLE_RANK: dict[RoleName, int] = {
    RoleName.SUPER_ADMIN: 100,
    RoleName.AGENCY_OWNER: 80,
    RoleName.BUSINESS_OWNER: 75,
    RoleName.AGENCY_MANAGER: 60,
    RoleName.BUSINESS_MANAGER: 55,
    RoleName.ANALYST: 35,
    RoleName.SUPPORT_AGENT: 25,
}

ROLE_DESCRIPTIONS: dict[RoleName, str] = {
    RoleName.SUPER_ADMIN: "IMPACT Enterprise platform administrator with cross-tenant oversight.",
    RoleName.AGENCY_OWNER: "Full control of an agency tenant, managed clients, billing, and white-labeling.",
    RoleName.AGENCY_MANAGER: "Manages assigned agency clients, locations, reports, and analysts.",
    RoleName.BUSINESS_OWNER: "Full control of a business tenant, locations, members, billing, and approvals.",
    RoleName.BUSINESS_MANAGER: "Operational manager for business locations, reports, responses, and analysts.",
    RoleName.ANALYST: "Investigates suspicious reviews, collects evidence, and drafts reports/responses.",
    RoleName.SUPPORT_AGENT: "Handles customer feedback monitoring, response drafting, and basic inquiries.",
}

_ACCOUNT_BASE = frozenset({
    Permission.ACCOUNT_READ,
    Permission.ACCOUNT_UPDATE,
    Permission.ACCOUNT_DELETE,
    Permission.ROLES_READ,
    Permission.PERMISSIONS_READ,
    Permission.NOTIFICATIONS_READ,
})

_SUPPORT_AGENT_PERMS = _ACCOUNT_BASE | frozenset({
    Permission.TENANTS_READ,
    Permission.LOCATIONS_READ,
    Permission.REVIEWS_READ,
    Permission.RESPONSES_READ,
    Permission.RESPONSES_DRAFT,
    Permission.POLICY_RULES_READ,
})

_ANALYST_PERMS = _SUPPORT_AGENT_PERMS | frozenset({
    Permission.CLIENTS_READ,
    Permission.REVIEWS_TRIAGE,
    Permission.REVIEWS_ANALYZE,
    Permission.EVIDENCE_READ,
    Permission.EVIDENCE_MANAGE,
    Permission.REPORTS_READ,
    Permission.REPORTS_DRAFT,
})

_BUSINESS_MANAGER_PERMS = _ANALYST_PERMS | frozenset({
    Permission.MEMBERS_READ,
    Permission.MEMBERS_INVITE,
    Permission.LOCATIONS_CREATE,
    Permission.LOCATIONS_UPDATE,
    Permission.INTEGRATIONS_READ,
    Permission.INTEGRATIONS_MANAGE,
    Permission.REPORTS_APPROVE,
    Permission.REPORTS_SUBMIT,
    Permission.RESPONSES_APPROVE,
    Permission.AUDIT_LOGS_READ,
})

_BUSINESS_OWNER_PERMS = _BUSINESS_MANAGER_PERMS | frozenset({
    Permission.TENANTS_CREATE,
    Permission.TENANTS_UPDATE,
    Permission.TENANTS_DELETE,
    Permission.MEMBERS_UPDATE_ROLE,
    Permission.MEMBERS_REMOVE,
    Permission.PERMISSIONS_MANAGE,
    Permission.LOCATIONS_DELETE,
    Permission.POLICY_RULES_MANAGE,
    Permission.BILLING_READ,
    Permission.BILLING_MANAGE,
})

_AGENCY_MANAGER_PERMS = _BUSINESS_MANAGER_PERMS | frozenset({
    Permission.CLIENTS_CREATE,
    Permission.CLIENTS_UPDATE,
})

_AGENCY_OWNER_PERMS = _BUSINESS_OWNER_PERMS | frozenset({
    Permission.CLIENTS_CREATE,
    Permission.CLIENTS_UPDATE,
    Permission.CLIENTS_DELETE,
})

ROLE_DEFAULT_PERMISSIONS: dict[RoleName, frozenset[Permission]] = {
    RoleName.SUPER_ADMIN: ALL_PERMISSIONS,
    RoleName.AGENCY_OWNER: _AGENCY_OWNER_PERMS,
    RoleName.AGENCY_MANAGER: _AGENCY_MANAGER_PERMS,
    RoleName.BUSINESS_OWNER: _BUSINESS_OWNER_PERMS,
    RoleName.BUSINESS_MANAGER: _BUSINESS_MANAGER_PERMS,
    RoleName.ANALYST: _ANALYST_PERMS,
    RoleName.SUPPORT_AGENT: _SUPPORT_AGENT_PERMS,
}

# Backwards-compatible mapping from Phase 0 dev-adapter legacy role names
LEGACY_ROLE_ALIAS: dict[str, RoleName] = {
    "owner": RoleName.BUSINESS_OWNER,
    "admin": RoleName.BUSINESS_MANAGER,
    "agency_manager": RoleName.AGENCY_MANAGER,
    "analyst": RoleName.ANALYST,
    "reviewer": RoleName.ANALYST,
    "viewer": RoleName.SUPPORT_AGENT,
}


def parse_role(raw_role: str) -> RoleName:
    normalized = raw_role.strip()
    if normalized in RoleName._value2member_map_:
        return RoleName(normalized)
    upper = normalized.upper()
    if upper in RoleName._value2member_map_:
        return RoleName(upper)
    lower = normalized.lower()
    if lower in LEGACY_ROLE_ALIAS:
        return LEGACY_ROLE_ALIAS[lower]
    raise ValueError(f"Unsupported role '{raw_role}'.")


def parse_permissions(raw_permissions: Iterable[str]) -> frozenset[Permission]:
    resolved: set[Permission] = set()
    for item in raw_permissions:
        try:
            resolved.add(Permission(item))
        except ValueError as exc:
            raise ValueError(f"Unknown permission '{item}'.") from exc
    return frozenset(resolved)


def resolve_effective_permissions(
    *,
    role: RoleName,
    granted_permissions: Iterable[str] = (),
    revoked_permissions: Iterable[str] = (),
    is_super_admin: bool = False,
) -> frozenset[Permission]:
    """Compute effective granular permissions for a tenant membership."""
    if is_super_admin or role == RoleName.SUPER_ADMIN:
        return ALL_PERMISSIONS
    base = set(ROLE_DEFAULT_PERMISSIONS[role])
    base.update(parse_permissions(granted_permissions))
    base.difference_update(parse_permissions(revoked_permissions))
    return frozenset(base)


def can_assign_role_and_permissions(
    *,
    actor_role: RoleName,
    actor_permissions: frozenset[Permission],
    actor_is_super_admin: bool,
    target_role: RoleName,
    target_granted_permissions: frozenset[Permission],
    target_existing_role: RoleName | None = None,
    is_self: bool = False,
) -> tuple[bool, str | None]:
    """Strictly prevent privilege escalation and unauthorized role elevation."""
    if is_self and not actor_is_super_admin:
        return False, "Users cannot modify their own role or permission grants."

    if target_role == RoleName.SUPER_ADMIN and not actor_is_super_admin:
        return False, "Only a SUPER_ADMIN can assign the SUPER_ADMIN role."

    if not actor_is_super_admin:
        actor_rank = ROLE_RANK[actor_role]
        if ROLE_RANK[target_role] >= actor_rank:
            return (
                False,
                f"Role '{actor_role.value}' cannot assign equal or higher role '{target_role.value}'.",
            )
        if target_existing_role is not None and ROLE_RANK[target_existing_role] >= actor_rank:
            return (
                False,
                f"Role '{actor_role.value}' cannot modify a member with role '{target_existing_role.value}'.",
            )
        unauthorized_grants = target_granted_permissions - actor_permissions
        if unauthorized_grants:
            names = ", ".join(sorted(p.value for p in unauthorized_grants))
            return (
                False,
                f"Cannot grant permissions you do not possess: {names}.",
            )
    return True, None
