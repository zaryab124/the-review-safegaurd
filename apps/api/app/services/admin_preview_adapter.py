"""Interactive Phase 10 Platform Admin & Operational Monitoring Preview Store (Demo Data).

Powers `/admin`, `/admin/tenants`, `/admin/integrations`, `/admin/monitoring`,
`/admin/governance`, `/admin/support`, and `/admin/audit-logs` with live state mutations,
zero OAuth token leakage, and real-time audit log recording.
"""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal
from uuid import uuid4

from app.core.errors import ResourceNotFoundError


class AdminInteractivePreviewStore:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        self._overview = {
            "total_registered_users": 1482,
            "active_users": 1419,
            "total_tenants": 246,
            "active_tenants": 238,
            "suspended_tenants": 3,
            "agency_tenants": 42,
            "active_subscriptions": 214,
            "trialing_subscriptions": 24,
            "past_due_subscriptions": 5,
            "connected_google_accounts": 318,
            "total_connected_locations": 1940,
            "reviews_processed": 418_920,
            "ai_analyses_completed": 194_610,
            "reporting_cases": 12_845,
            "platform_revenue_mrr_usd": 68_420.0,
            "platform_revenue_collected_usd": 742_150.0,
            "api_consumption_24h": 1_284_300,
            "ai_tokens_30d": 64_820_000,
            "ai_costs_30d_usd": 312.85,
        }

        self._tenants: list[dict[str, Any]] = [
            {
                "id": "ten-meridian-01",
                "name": "Meridian Health Group",
                "slug": "meridian-health",
                "tenant_type": "multi_location_business",
                "status": "active",
                "plan_tier": "professional",
                "white_label_enabled": False,
                "users_count": 14,
                "locations_count": 18,
                "clients_count": 1,
                "monthly_mrr_usd": 349.0,
                "ai_tokens_30d": 4_120_000,
                "rls_verified": True,
                "location_limit_override": None,
            },
            {
                "id": "ten-apex-ag-02",
                "name": "Apex Reputation Partners",
                "slug": "apex-reputation-partners",
                "tenant_type": "marketing_agency",
                "status": "active",
                "plan_tier": "agency",
                "white_label_enabled": True,
                "users_count": 19,
                "locations_count": 64,
                "clients_count": 21,
                "monthly_mrr_usd": 699.0,
                "ai_tokens_30d": 12_450_000,
                "rls_verified": True,
                "location_limit_override": None,
            },
            {
                "id": "ten-vanguard-ag-03",
                "name": "Vanguard Local Agency",
                "slug": "vanguard-local",
                "tenant_type": "marketing_agency",
                "status": "active",
                "plan_tier": "enterprise",
                "white_label_enabled": True,
                "users_count": 32,
                "locations_count": 185,
                "clients_count": 48,
                "monthly_mrr_usd": 2400.0,
                "ai_tokens_30d": 28_300_000,
                "rls_verified": True,
                "location_limit_override": 250,
            },
            {
                "id": "ten-harbor-04",
                "name": "Harbor Express Retail",
                "slug": "harbor-express",
                "tenant_type": "individual_business",
                "status": "active",
                "plan_tier": "starter",
                "white_label_enabled": False,
                "users_count": 3,
                "locations_count": 2,
                "clients_count": 1,
                "monthly_mrr_usd": 49.0,
                "ai_tokens_30d": 380_000,
                "rls_verified": True,
                "location_limit_override": None,
            },
        ]

        self._users: list[dict[str, Any]] = [
            {
                "id": "usr-claire-01",
                "full_name": "Claire Donovan",
                "email": "claire.donovan@meridian.example",
                "tenant_name": "Meridian Health Group",
                "role": "BUSINESS_OWNER",
                "is_active": True,
                "email_verified": True,
                "last_login_at": (now - timedelta(hours=2)).isoformat(),
            },
            {
                "id": "usr-elena-02",
                "full_name": "Elena Vance",
                "email": "elena@apex-partners.example",
                "tenant_name": "Apex Reputation Partners",
                "role": "AGENCY_OWNER",
                "is_active": True,
                "email_verified": True,
                "last_login_at": (now - timedelta(hours=5)).isoformat(),
            },
            {
                "id": "usr-tariq-03",
                "full_name": "Tariq Haddad",
                "email": "tariq@apex-partners.example",
                "tenant_name": "Apex Reputation Partners",
                "role": "AGENCY_MANAGER",
                "is_active": True,
                "email_verified": True,
                "last_login_at": (now - timedelta(days=1)).isoformat(),
            },
            {
                "id": "usr-maya-04",
                "full_name": "Maya Chen",
                "email": "maya@harbor-express.example",
                "tenant_name": "Harbor Express Retail",
                "role": "BUSINESS_OWNER",
                "is_active": True,
                "email_verified": True,
                "last_login_at": (now - timedelta(days=2)).isoformat(),
            },
        ]

        # Strictly redacted integration metadata — ZERO OAuth tokens ever included!
        self._integrations: list[dict[str, Any]] = [
            {
                "id": "int-gbp-101",
                "tenant_id": "ten-meridian-01",
                "tenant_name": "Meridian Health Group",
                "provider": "google_business_profile",
                "oauth_purpose": "google_business_profile",
                "status": "connected",
                "external_account_id": "accounts/1084729104",
                "last_synced_at": (now - timedelta(minutes=18)).isoformat(),
                "last_error": None,
                "failed_sync_count": 0,
                "credentials_redacted": True,
            },
            {
                "id": "int-gbp-102",
                "tenant_id": "ten-apex-ag-02",
                "tenant_name": "Apex Reputation Partners",
                "provider": "google_business_profile",
                "oauth_purpose": "google_business_profile",
                "status": "connected",
                "external_account_id": "accounts/2091847712",
                "last_synced_at": (now - timedelta(minutes=42)).isoformat(),
                "last_error": None,
                "failed_sync_count": 1,
                "credentials_redacted": True,
            },
            {
                "id": "int-gbp-103",
                "tenant_id": "ten-harbor-04",
                "tenant_name": "Harbor Express Retail",
                "provider": "google_business_profile",
                "oauth_purpose": "google_business_profile",
                "status": "reauth_required",
                "external_account_id": "accounts/3019283746",
                "last_synced_at": (now - timedelta(hours=19)).isoformat(),
                "last_error": "Google OAuth refresh token expired; customer re-consent required.",
                "failed_sync_count": 3,
                "credentials_redacted": True,
            },
        ]

        self._prompts: list[dict[str, Any]] = [
            {
                "id": "prm-intel-110",
                "prompt_key": "review_intelligence",
                "version": "rg-intel-v1.1.0",
                "model_name": "gemini-2.5-flash",
                "system_prompt": "Classify reviews across 10 categories with strict non-fabrication guardrails and independent scores.",
                "change_notes": "Phase 4 calibrated baseline (Precision 1.0, Recall 1.0, ECE 0.1146).",
                "status": "active",
                "is_default": True,
                "activated_at": (now - timedelta(days=12)).isoformat(),
            },
            {
                "id": "prm-resp-100",
                "prompt_key": "response_studio",
                "version": "rg-resp-v1.0.0",
                "model_name": "gemini-2.5-flash",
                "system_prompt": "Generate short, medium, and detailed multilingual replies honoring Brand Voice and privacy scanners.",
                "change_notes": "Phase 6 Response Studio baseline.",
                "status": "active",
                "is_default": True,
                "activated_at": (now - timedelta(days=8)).isoformat(),
            },
        ]

        self._policies: list[dict[str, Any]] = [
            {
                "id": "pol-gbp-001",
                "catalog_version": "google-gbp-policy-2026.1",
                "platform": "google_business_profile",
                "rule_code": "GBP_FAKE_ENGAGEMENT",
                "category": "POTENTIAL_FAKE_ENGAGEMENT",
                "title": "Fake Engagement & Deceptive Content",
                "description": "Content must reflect a genuine customer experience without incentivization or fabrication.",
                "policy_excerpt": "Contributions must be based on real experiences and information.",
                "official_url": "https://support.google.com/contributionpolicy/answer/7400114",
                "status": "published",
                "published_at": (now - timedelta(days=14)).isoformat(),
            },
            {
                "id": "pol-gbp-002",
                "catalog_version": "google-gbp-policy-2026.1",
                "platform": "google_business_profile",
                "rule_code": "GBP_HARASSMENT",
                "category": "HARASSMENT_OR_THREATS",
                "title": "Harassment & Threats",
                "description": "Targeted harassment, threats of physical harm, or doxxing violate Google policy.",
                "policy_excerpt": "Do not harass, bully, or threaten individuals or businesses.",
                "official_url": "https://support.google.com/contributionpolicy/answer/7400114",
                "status": "published",
                "published_at": (now - timedelta(days=14)).isoformat(),
            },
        ]

        self._tickets: list[dict[str, Any]] = [
            {
                "id": "tkt-2026-001",
                "ticket_number": "SUP-202612-8A12F",
                "tenant_id": "ten-harbor-04",
                "tenant_name": "Harbor Express Retail",
                "subject": "Google Business Profile reauthorization prompt after password reset",
                "category": "integration",
                "priority": "high",
                "status": "in_progress",
                "summary": "Customer reset Google Workspace credentials; guided owner to reconnect via OAuth consent flow.",
                "internal_notes": "Confirmed zero admin access to OAuth tokens; sent self-service reconnect URL.",
                "resolution_summary": None,
                "created_at": (now - timedelta(hours=6)).isoformat(),
            },
            {
                "id": "tkt-2026-002",
                "ticket_number": "SUP-202612-4D90C",
                "tenant_id": "ten-vanguard-ag-03",
                "tenant_name": "Vanguard Local Agency",
                "subject": "Enterprise location quota bump from 200 to 250",
                "category": "billing",
                "priority": "medium",
                "status": "resolved",
                "summary": "Approved Enterprise addendum for 50 extra locations.",
                "internal_notes": "Applied custom_limits_override via Platform Admin.",
                "resolution_summary": "Location override raised to 250 and synced.",
                "created_at": (now - timedelta(days=2)).isoformat(),
            },
        ]

        self._alerts: list[dict[str, Any]] = [
            {
                "id": "alrt-sync-01",
                "alert_code": "GOOGLE_INTEGRATION_REAUTH",
                "category": "google_api",
                "severity": "warning",
                "status": "open",
                "title": "Google Business Profile Integration Requires Reauth",
                "message": "1 connected Google account (Harbor Express Retail) hit expired OAuth refresh token.",
                "metric_value": 1,
                "threshold_value": 0,
                "created_at": (now - timedelta(hours=3)).isoformat(),
                "acknowledged_at": None,
                "resolved_at": None,
            },
            {
                "id": "alrt-lat-02",
                "alert_code": "AI_LATENCY_SPIKE_RESOLVED",
                "category": "ai_latency",
                "severity": "info",
                "status": "acknowledged",
                "title": "Gemini Batch Latency Brief Elevation",
                "message": "P95 AI latency briefly reached 1,420 ms during scheduled sync window (threshold 4,000 ms).",
                "metric_value": 1420,
                "threshold_value": 4000,
                "created_at": (now - timedelta(hours=9)).isoformat(),
                "acknowledged_at": (now - timedelta(hours=8)).isoformat(),
                "resolved_at": None,
            },
        ]

        self._audit_logs: list[dict[str, Any]] = [
            {
                "id": "aud-1001",
                "timestamp": (now - timedelta(minutes=25)).isoformat(),
                "tenant_name": "IMPACT Enterprise Platform",
                "actor_email": "ops-superadmin@impact.example",
                "action": "admin.session_elevated",
                "resource_type": "admin_session",
                "resource_id": "sess-admin-01",
                "request_id": "req-adm-9001",
                "ip_address": "10.24.0.12",
                "outcome": "success",
                "details": {"scopes": ["admin:overview:read", "admin:monitoring:read"]},
            },
            {
                "id": "aud-1002",
                "timestamp": (now - timedelta(hours=2)).isoformat(),
                "tenant_name": "Vanguard Local Agency",
                "actor_email": "ops-superadmin@impact.example",
                "action": "admin.tenant_usage_limits_updated",
                "resource_type": "subscription",
                "resource_id": "ten-vanguard-ag-03",
                "request_id": "req-adm-8942",
                "ip_address": "10.24.0.12",
                "outcome": "success",
                "details": {"location_limit": 250},
            },
        ]

    def _append_audit(
        self,
        *,
        action: str,
        resource_type: str,
        resource_id: str,
        tenant_name: str,
        details: dict[str, Any],
        outcome: str = "success",
    ) -> None:
        self._audit_logs.insert(
            0,
            {
                "id": f"aud-{uuid4().hex[:8]}",
                "timestamp": datetime.now(UTC).isoformat(),
                "tenant_name": tenant_name,
                "actor_email": "ops-superadmin@impact.example",
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "request_id": f"req-adm-{uuid4().hex[:6]}",
                "ip_address": "10.24.0.12",
                "outcome": outcome,
                "details": details,
            },
        )

    def get_state(self) -> dict[str, Any]:
        active_t = sum(1 for t in self._tenants if t["status"] == "active")
        susp_t = sum(1 for t in self._tenants if t["status"] == "suspended")
        conn_g = sum(1 for i in self._integrations if i["status"] == "connected")
        open_al = sum(1 for a in self._alerts if a["status"] == "open")
        open_tk = sum(
            1 for tk in self._tickets if tk["status"] in {"open", "in_progress"}
        )

        return {
            "meta": {
                "is_demo_data": True,
                "data_source": "demo_adapter",
                "notice": (
                    "DEMO DATA — Interactive Phase 10 Super-Admin & Operational Monitoring Workspace "
                    "(production routes require separate ADMIN_JWT_SECRET step-up elevation & least-privilege scopes)."
                ),
                "generated_at": datetime.now(UTC).isoformat(),
            },
            "security_posture": {
                "separate_admin_jwt_audience": "ai-reviewguard-admin",
                "oauth_tokens_exposed": False,
                "customer_review_content_redacted": True,
                "least_privilege_scopes_enforced": True,
            },
            "overview": {
                **self._overview,
                "active_tenants": self._overview["active_tenants"] - susp_t + (active_t - 4),
                "suspended_tenants": self._overview["suspended_tenants"] + susp_t,
                "connected_google_accounts": self._overview["connected_google_accounts"] - (2 - conn_g),
                "open_operational_alerts": open_al,
                "open_support_tickets": open_tk,
            },
            "tenants": self._tenants,
            "agencies": [t for t in self._tenants if t["tenant_type"] == "marketing_agency"],
            "users": self._users,
            "integrations": self._integrations,
            "prompts": self._prompts,
            "policy_versions": self._policies,
            "support_tickets": self._tickets,
            "monitoring": {
                "background_job_status": {
                    "status": "healthy",
                    "running_jobs": 2,
                    "succeeded_24h": 418,
                    "failed_24h": 3,
                },
                "google_api_errors": {
                    "errors_24h": 3,
                    "errored_integrations": sum(
                        1 for i in self._integrations if i["status"] in {"reauth_required", "error"}
                    ),
                    "rate_limit_429_24h": 1,
                },
                "gemini_api_errors": {
                    "errors_24h": 1,
                    "model": "gemini-2.5-flash",
                    "fallback_rate_pct": 0.08,
                },
                "failed_synchronizations": {
                    "count_24h": 3,
                    "recent": [
                        {
                            "sync_run_id": "sync-fail-901",
                            "tenant_name": "Harbor Express Retail",
                            "status": "reauth_required",
                            "error_message": "OAuth refresh token expired — customer re-consent required.",
                            "started_at": (datetime.now(UTC) - timedelta(hours=3)).isoformat(),
                        },
                        {
                            "sync_run_id": "sync-fail-884",
                            "tenant_name": "Apex Reputation Partners",
                            "status": "rate_limited",
                            "error_message": "Google API 429 quota backoff; retried and succeeded on next window.",
                            "started_at": (datetime.now(UTC) - timedelta(hours=11)).isoformat(),
                        },
                    ],
                },
                "ai_processing_latency": {
                    "avg_ms": 485,
                    "p95_ms": 1180,
                    "threshold_ms": 4000,
                    "breached": False,
                },
                "queue_backlog": {
                    "pending_items": 7,
                    "queued_notifications": 5,
                    "running_syncs": 2,
                    "threshold": 50,
                    "breached": False,
                },
                "cost_monitoring": {
                    "ai_cost_24h_usd": 14.22,
                    "ai_cost_30d_usd": 312.85,
                    "threshold_30d_usd": 500.0,
                    "breached": False,
                },
            },
            "alerts": self._alerts,
            "audit_logs": self._audit_logs[:50],
        }

    def toggle_tenant_suspension(
        self, *, tenant_id: str, suspend: bool, reason: str
    ) -> dict[str, Any]:
        t = next((x for x in self._tenants if x["id"] == tenant_id), None)
        if t is None:
            raise ResourceNotFoundError("Tenant", tenant_id)
        t["status"] = "suspended" if suspend else "active"
        self._append_audit(
            action="admin.emergency_tenant_suspended" if suspend else "admin.tenant_reactivated",
            resource_type="tenant",
            resource_id=tenant_id,
            tenant_name=t["name"],
            details={"reason": reason},
        )
        return self.get_state()

    def toggle_user_suspension(
        self, *, user_id: str, suspend: bool, reason: str
    ) -> dict[str, Any]:
        u = next((x for x in self._users if x["id"] == user_id), None)
        if u is None:
            raise ResourceNotFoundError("User", user_id)
        u["is_active"] = not suspend
        self._append_audit(
            action="admin.emergency_user_suspended" if suspend else "admin.user_reactivated",
            resource_type="user",
            resource_id=user_id,
            tenant_name=u["tenant_name"],
            details={"email": u["email"], "reason": reason},
        )
        return self.get_state()

    def disconnect_integration(self, *, integration_id: str, reason: str) -> dict[str, Any]:
        integ = next((x for x in self._integrations if x["id"] == integration_id), None)
        if integ is None:
            raise ResourceNotFoundError("Integration", integration_id)
        integ["status"] = "revoked"
        integ["last_error"] = f"Emergency disconnection by Platform Admin: {reason}"
        self._append_audit(
            action="admin.emergency_integration_disconnected",
            resource_type="integration",
            resource_id=integration_id,
            tenant_name=integ["tenant_name"],
            details={"provider": integ["provider"], "credentials_wiped": True, "reason": reason},
        )
        return self.get_state()

    def create_prompt(
        self,
        *,
        prompt_key: str,
        version: str,
        model_name: str,
        system_prompt: str,
        change_notes: str,
    ) -> dict[str, Any]:
        pid = f"prm-{uuid4().hex[:8]}"
        self._prompts.insert(
            0,
            {
                "id": pid,
                "prompt_key": prompt_key,
                "version": version,
                "model_name": model_name,
                "system_prompt": system_prompt,
                "change_notes": change_notes,
                "status": "draft",
                "is_default": False,
                "activated_at": None,
            },
        )
        self._append_audit(
            action="admin.ai_prompt_created",
            resource_type="ai_prompt_version",
            resource_id=pid,
            tenant_name="IMPACT Enterprise Platform",
            details={"prompt_key": prompt_key, "version": version},
        )
        return self.get_state()

    def activate_prompt(self, *, prompt_id: str, reason: str) -> dict[str, Any]:
        target = next((p for p in self._prompts if p["id"] == prompt_id), None)
        if target is None:
            raise ResourceNotFoundError("AiPromptVersion", prompt_id)
        for p in self._prompts:
            if p["prompt_key"] == target["prompt_key"] and p["id"] != prompt_id and p["status"] == "active":
                p["status"] = "archived"
                p["is_default"] = False
        target["status"] = "active"
        target["is_default"] = True
        target["activated_at"] = datetime.now(UTC).isoformat()
        self._append_audit(
            action="admin.ai_prompt_activated",
            resource_type="ai_prompt_version",
            resource_id=prompt_id,
            tenant_name="IMPACT Enterprise Platform",
            details={"version": target["version"], "reason": reason},
        )
        return self.get_state()

    def create_policy_version(
        self,
        *,
        catalog_version: str,
        rule_code: str,
        category: str,
        title: str,
        description: str,
        policy_excerpt: str,
    ) -> dict[str, Any]:
        pol_id = f"pol-{uuid4().hex[:8]}"
        self._policies.insert(
            0,
            {
                "id": pol_id,
                "catalog_version": catalog_version,
                "platform": "google_business_profile",
                "rule_code": rule_code,
                "category": category,
                "title": title,
                "description": description,
                "policy_excerpt": policy_excerpt,
                "official_url": "https://support.google.com/contributionpolicy/answer/7400114",
                "status": "draft",
                "published_at": None,
            },
        )
        self._append_audit(
            action="admin.policy_rule_version_created",
            resource_type="policy_rule_version",
            resource_id=pol_id,
            tenant_name="IMPACT Enterprise Platform",
            details={"catalog_version": catalog_version, "rule_code": rule_code},
        )
        return self.get_state()

    def publish_policy_version(self, *, version_id: str, reason: str) -> dict[str, Any]:
        pol = next((p for p in self._policies if p["id"] == version_id), None)
        if pol is None:
            raise ResourceNotFoundError("PolicyRuleVersion", version_id)
        pol["status"] = "published"
        pol["published_at"] = datetime.now(UTC).isoformat()
        self._append_audit(
            action="admin.policy_rule_version_published",
            resource_type="policy_rule_version",
            resource_id=version_id,
            tenant_name="IMPACT Enterprise Platform",
            details={"catalog_version": pol["catalog_version"], "rule_code": pol["rule_code"], "reason": reason},
        )
        return self.get_state()

    def create_ticket(
        self,
        *,
        tenant_id: str,
        subject: str,
        category: str,
        priority: str,
        summary: str,
    ) -> dict[str, Any]:
        t = next((x for x in self._tenants if x["id"] == tenant_id), None)
        tname = t["name"] if t else "Unknown Tenant"
        tid = f"tkt-{uuid4().hex[:8]}"
        num = f"SUP-{datetime.now(UTC).strftime('%Y%m')}-{uuid4().hex[:5].upper()}"
        self._tickets.insert(
            0,
            {
                "id": tid,
                "ticket_number": num,
                "tenant_id": tenant_id,
                "tenant_name": tname,
                "subject": subject,
                "category": category,
                "priority": priority,
                "status": "open",
                "summary": summary,
                "internal_notes": None,
                "resolution_summary": None,
                "created_at": datetime.now(UTC).isoformat(),
            },
        )
        self._append_audit(
            action="admin.support_ticket_created",
            resource_type="support_ticket",
            resource_id=tid,
            tenant_name=tname,
            details={"ticket_number": num, "priority": priority},
        )
        return self.get_state()

    def update_ticket(
        self,
        *,
        ticket_id: str,
        status_val: str | None = None,
        internal_notes: str | None = None,
        resolution_summary: str | None = None,
    ) -> dict[str, Any]:
        tk = next((x for x in self._tickets if x["id"] == ticket_id), None)
        if tk is None:
            raise ResourceNotFoundError("SupportTicket", ticket_id)
        if status_val:
            tk["status"] = status_val
        if internal_notes is not None:
            tk["internal_notes"] = internal_notes
        if resolution_summary is not None:
            tk["resolution_summary"] = resolution_summary
        self._append_audit(
            action="admin.support_ticket_updated",
            resource_type="support_ticket",
            resource_id=ticket_id,
            tenant_name=tk["tenant_name"],
            details={"ticket_number": tk["ticket_number"], "status": tk["status"]},
        )
        return self.get_state()

    def update_alert(
        self,
        *,
        alert_id: str,
        target_status: Literal["acknowledged", "resolved"],
    ) -> dict[str, Any]:
        al = next((x for x in self._alerts if x["id"] == alert_id), None)
        if al is None:
            raise ResourceNotFoundError("OperationalAlert", alert_id)
        now_iso = datetime.now(UTC).isoformat()
        al["status"] = target_status
        if target_status == "acknowledged":
            al["acknowledged_at"] = now_iso
        else:
            al["resolved_at"] = now_iso
            if not al["acknowledged_at"]:
                al["acknowledged_at"] = now_iso
        self._append_audit(
            action=f"admin.operational_alert_{target_status}",
            resource_type="operational_alert",
            resource_id=alert_id,
            tenant_name="IMPACT Enterprise Platform",
            details={"alert_code": al["alert_code"]},
        )
        return self.get_state()


@lru_cache(maxsize=1)
def get_admin_preview_store() -> AdminInteractivePreviewStore:
    return AdminInteractivePreviewStore()
