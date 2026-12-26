from fastapi import APIRouter

from app.api.v1 import (
    account,
    admin,
    agency,
    analytics,
    auth,
    billing,
    bulk_automation,
    clients,
    dashboard,
    evidence,
    gbp,
    health,
    integrations,
    intelligence,
    locations,
    members,
    platform,
    quick_check,
    rbac,
    reports,
    responses,
    tenants,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(platform.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(tenants.router)
api_v1_router.include_router(members.router)
api_v1_router.include_router(clients.router)
api_v1_router.include_router(locations.router)
api_v1_router.include_router(integrations.router)
api_v1_router.include_router(gbp.router)
api_v1_router.include_router(intelligence.router)
api_v1_router.include_router(evidence.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(quick_check.router)
api_v1_router.include_router(bulk_automation.router)
api_v1_router.include_router(responses.router)
api_v1_router.include_router(analytics.router)
api_v1_router.include_router(agency.router)
api_v1_router.include_router(billing.router)
api_v1_router.include_router(admin.router)
api_v1_router.include_router(rbac.router)
api_v1_router.include_router(account.router)
api_v1_router.include_router(dashboard.router)
