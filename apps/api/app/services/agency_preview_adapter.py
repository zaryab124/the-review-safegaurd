"""Interactive Phase 8 Agency Management, Client Consent & White-Label Preview Store (Demo Data).

Uses the exact Phase 8 `WhiteLabelConfigPayload` validator and Phase 7 `render_analytics_pdf`
exporter so `/agency`, `/agency/clients`, `/agency/permissions`, `/agency/white-label`, and
`/login?agency=apex-reputation-partners` work end-to-end with live mutations and branded exports.
"""
from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal
from uuid import uuid4

from app.core.errors import ResourceNotFoundError
from app.services.agency_service import (
    WhiteLabelConfigPayload,
    WhiteLabelCustomDomain,
    WhiteLabelEmailBranding,
    WhiteLabelLoginBranding,
    WhiteLabelReportBranding,
)
from app.services.analytics_export import render_analytics_pdf
from app.services.analytics_preview_adapter import get_analytics_preview_store
from app.services.auth_service import slugify


class AgencyInteractivePreviewStore:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        self._agency = {
            "id": "ag-apex-demo-001",
            "name": "Apex Reputation Partners",
            "slug": "apex-reputation-partners",
            "tenant_type": "marketing_agency",
            "plan_tier": "agency_pro",
            "white_label_enabled": True,
        }
        self._limits = {
            "client_limit": 100,
            "location_limit": 500,
            "seat_limit": 50,
            "monthly_ai_cost_limit_usd": 500.0,
            "monthly_ai_token_limit": 20_000_000,
        }
        self._clients: list[dict[str, Any]] = [
            {
                "id": "cli-northstar",
                "name": "Northstar Dental Group",
                "slug": "northstar-dental-group",
                "industry": "Healthcare",
                "website_url": "https://northstardental.example",
                "contact_email": "director@northstar-demo.example",
                "status": "active",
                "account_manager": "Natalie Ross",
                "reviews_count": 412,
                "average_rating": 4.62,
                "reports_prepared": 9,
                "locations": [
                    {
                        "id": "loc-austin-dt",
                        "name": "Austin Downtown Clinic",
                        "city": "Austin",
                        "region": "TX",
                        "country_code": "US",
                        "google_location_id": "locations/910283741",
                        "is_verified": True,
                    },
                    {
                        "id": "loc-austin-n",
                        "name": "Austin North Specialty",
                        "city": "Austin",
                        "region": "TX",
                        "country_code": "US",
                        "google_location_id": "locations/910283742",
                        "is_verified": True,
                    },
                    {
                        "id": "loc-roundrock",
                        "name": "Round Rock Family Dental",
                        "city": "Round Rock",
                        "region": "TX",
                        "country_code": "US",
                        "google_location_id": "locations/910283743",
                        "is_verified": True,
                    },
                ],
                "access_grant": {
                    "id": "grant-northstar-001",
                    "client_tenant_id": "ten-client-northstar",
                    "granted_by_email": "dr.patel@northstar-demo.example",
                    "allow_read_reviews": True,
                    "allow_ai_analysis": True,
                    "allow_draft_responses": True,
                    "allow_publish_google_replies": True,
                    "allow_manage_google_integrations": False,
                    "allow_export_reports": True,
                    "is_revoked": False,
                    "updated_at": (now - timedelta(days=4)).isoformat(),
                },
                "invitations": [
                    {
                        "id": "inv-northstar-001",
                        "invited_email": "dr.patel@northstar-demo.example",
                        "invited_role": "BUSINESS_OWNER",
                        "requested_google_scopes": [
                            "read_reviews",
                            "ai_analysis",
                            "draft_responses",
                            "publish_google_replies",
                        ],
                        "status": "accepted",
                        "created_at": (now - timedelta(days=20)).isoformat(),
                    }
                ],
                "created_at": (now - timedelta(days=45)).isoformat(),
            },
            {
                "id": "cli-harbor",
                "name": "Harbor Express Retail",
                "slug": "harbor-express-retail",
                "industry": "Retail",
                "website_url": "https://harborexpress.example",
                "contact_email": "ops@harbor-demo.example",
                "status": "active",
                "account_manager": "Tariq Haddad",
                "reviews_count": 298,
                "average_rating": 4.18,
                "reports_prepared": 6,
                "locations": [
                    {
                        "id": "loc-harbor-wf",
                        "name": "Harbor Waterfront Flagship",
                        "city": "Seattle",
                        "region": "WA",
                        "country_code": "US",
                        "google_location_id": "locations/882311001",
                        "is_verified": True,
                    },
                    {
                        "id": "loc-harbor-w",
                        "name": "Harbor Westside Outlet",
                        "city": "Seattle",
                        "region": "WA",
                        "country_code": "US",
                        "google_location_id": "locations/882311002",
                        "is_verified": True,
                    },
                ],
                "access_grant": {
                    "id": "grant-harbor-001",
                    "client_tenant_id": "ten-client-harbor",
                    "granted_by_email": "maya.chen@harbor-demo.example",
                    "allow_read_reviews": True,
                    "allow_ai_analysis": True,
                    "allow_draft_responses": True,
                    "allow_publish_google_replies": False,
                    "allow_manage_google_integrations": False,
                    "allow_export_reports": True,
                    "is_revoked": False,
                    "updated_at": (now - timedelta(days=2)).isoformat(),
                },
                "invitations": [
                    {
                        "id": "inv-harbor-001",
                        "invited_email": "maya.chen@harbor-demo.example",
                        "invited_role": "BUSINESS_OWNER",
                        "requested_google_scopes": [
                            "read_reviews",
                            "ai_analysis",
                            "draft_responses",
                        ],
                        "status": "accepted",
                        "created_at": (now - timedelta(days=15)).isoformat(),
                    }
                ],
                "created_at": (now - timedelta(days=32)).isoformat(),
            },
            {
                "id": "cli-apex",
                "name": "Apex Bistro Group",
                "slug": "apex-bistro-group",
                "industry": "Hospitality",
                "website_url": "https://apexbistro.example",
                "contact_email": "gm@apexbistro-demo.example",
                "status": "onboarding",
                "account_manager": "Natalie Ross",
                "reviews_count": 164,
                "average_rating": 4.41,
                "reports_prepared": 2,
                "locations": [
                    {
                        "id": "loc-apex-mid",
                        "name": "Apex Midtown Dining",
                        "city": "Chicago",
                        "region": "IL",
                        "country_code": "US",
                        "google_location_id": "locations/771204111",
                        "is_verified": False,
                    }
                ],
                "access_grant": None,
                "invitations": [
                    {
                        "id": "inv-apex-001",
                        "invited_email": "owner@apexbistro-demo.example",
                        "invited_role": "BUSINESS_OWNER",
                        "requested_google_scopes": [
                            "read_reviews",
                            "ai_analysis",
                            "draft_responses",
                            "export_reports",
                        ],
                        "status": "pending",
                        "created_at": (now - timedelta(hours=18)).isoformat(),
                    }
                ],
                "created_at": (now - timedelta(days=6)).isoformat(),
            },
        ]

        self._team: list[dict[str, Any]] = [
            {
                "id": "mem-owner-01",
                "full_name": "Elena Vance",
                "email": "elena@apex-partners.example",
                "role": "AGENCY_OWNER",
                "status": "active",
                "all_clients_access": True,
                "client_scope_ids": [],
                "can_approve_reports": True,
                "can_manage_whitelabel": True,
                "can_invite_members": True,
            },
            {
                "id": "mem-mgr-01",
                "full_name": "Natalie Ross",
                "email": "natalie@apex-partners.example",
                "role": "AGENCY_MANAGER",
                "status": "active",
                "all_clients_access": False,
                "client_scope_ids": ["cli-northstar", "cli-apex"],
                "can_approve_reports": True,
                "can_manage_whitelabel": False,
                "can_invite_members": True,
            },
            {
                "id": "mem-mgr-02",
                "full_name": "Tariq Haddad",
                "email": "tariq@apex-partners.example",
                "role": "AGENCY_MANAGER",
                "status": "active",
                "all_clients_access": False,
                "client_scope_ids": ["cli-harbor"],
                "can_approve_reports": True,
                "can_manage_whitelabel": False,
                "can_invite_members": False,
            },
            {
                "id": "mem-analyst-01",
                "full_name": "Lauren Kim",
                "email": "lauren@apex-partners.example",
                "role": "ANALYST",
                "status": "active",
                "all_clients_access": False,
                "client_scope_ids": ["cli-northstar", "cli-harbor"],
                "can_approve_reports": False,
                "can_manage_whitelabel": False,
                "can_invite_members": False,
            },
        ]

        self._white_label: dict[str, Any] = WhiteLabelConfigPayload(
            brand_name="Apex Reputation Cloud",
            logo_url=None,
            primary_color_hex="#0F766E",
            secondary_color_hex="#0F172A",
            login_branding=WhiteLabelLoginBranding(
                headline="Sign in to Apex Reputation Cloud",
                subheadline="Multi-location Google review monitoring, AI evidence triage, and branded reporting.",
                background_accent_hex="#0F172A",
                hide_powered_by=False,
            ),
            report_branding=WhiteLabelReportBranding(
                header_title="Apex Reputation Partners — Executive Client Intelligence",
                footer_text="Prepared exclusively by Apex Reputation Partners for client leadership.",
                show_agency_logo=True,
                hide_reviewguard_attribution=False,
            ),
            email_branding=WhiteLabelEmailBranding(
                sender_name="Apex Reputation Alerts",
                reply_to_email="clientsuccess@apex-partners.example",
                header_bg_hex="#0F766E",
                footer_signature="Apex Reputation Partners • White-Labeled Reputation Operations",
            ),
            custom_domain=WhiteLabelCustomDomain(
                hostname="portal.apexreputation.example",
                verification_status="pending_dns",
                dns_txt_record="reviewguard-verify=a94f02c81d7e4b208f3a",
                ssl_status="pending_tls",
                deployment_note="Add a CNAME record to cname.vercel-dns.com and the TXT verification record below.",
            ),
        ).model_dump(mode="json")

    def _compute_usage(self) -> dict[str, Any]:
        total_locs = sum(len(c["locations"]) for c in self._clients)
        connected_integrations = sum(
            1
            for c in self._clients
            for loc in c["locations"]
            if loc.get("is_verified")
        )
        per_client = [
            {
                "client_id": c["id"],
                "client_name": c["name"],
                "locations_used": len(c["locations"]),
                "reviews_stored": c["reviews_count"],
                "reports_prepared": c["reports_prepared"],
                "google_access_status": (
                    "revoked"
                    if (c["access_grant"] and c["access_grant"]["is_revoked"])
                    else (
                        "client_consented"
                        if c["access_grant"]
                        else "awaiting_client_invite"
                    )
                ),
            }
            for c in self._clients
        ]
        return {
            "plan_tier": self._agency["plan_tier"],
            "white_label_enabled": self._agency["white_label_enabled"],
            "clients_used": len(self._clients),
            "client_limit": self._limits["client_limit"],
            "locations_used": total_locs,
            "location_limit": self._limits["location_limit"],
            "seats_used": len(self._team),
            "seat_limit": self._limits["seat_limit"],
            "connected_integrations": connected_integrations,
            "ai_cost_used_usd": 34.60,
            "ai_cost_limit_usd": self._limits["monthly_ai_cost_limit_usd"],
            "ai_tokens_used": 1_420_500,
            "ai_token_limit": self._limits["monthly_ai_token_limit"],
            "per_client_usage": per_client,
        }

    def get_workspace(self) -> dict[str, Any]:
        return {
            "meta": {
                "is_demo_data": True,
                "data_source": "demo_adapter",
                "notice": "DEMO DATA — Interactive Phase 8 Agency Management, Client Consent & White-Label Preview",
                "generated_at": datetime.now(UTC).isoformat(),
            },
            "agency": self._agency,
            "usage": self._compute_usage(),
            "clients": self._clients,
            "team": self._team,
            "white_label": {
                "agency_slug": self._agency["slug"],
                "plan_tier": self._agency["plan_tier"],
                "white_label_eligible": self._agency["white_label_enabled"],
                "settings": self._white_label,
            },
        }

    def create_client(
        self,
        *,
        name: str,
        industry: str,
        website_url: str | None = None,
        contact_email: str | None = None,
        account_manager: str = "Natalie Ross",
    ) -> dict[str, Any]:
        client_id = f"cli-{uuid4().hex[:8]}"
        new_cli = {
            "id": client_id,
            "name": name.strip(),
            "slug": slugify(name),
            "industry": industry.strip(),
            "website_url": website_url,
            "contact_email": contact_email,
            "status": "onboarding",
            "account_manager": account_manager,
            "reviews_count": 0,
            "average_rating": 0.0,
            "reports_prepared": 0,
            "locations": [],
            "access_grant": None,
            "invitations": [],
            "created_at": datetime.now(UTC).isoformat(),
        }
        self._clients.insert(0, new_cli)
        return new_cli

    def add_client_location(
        self,
        *,
        client_id: str,
        name: str,
        city: str | None = None,
        region: str | None = None,
        country_code: str = "US",
        google_location_id: str | None = None,
    ) -> dict[str, Any]:
        client = self._find_client(client_id)
        loc = {
            "id": f"loc-{uuid4().hex[:8]}",
            "name": name.strip(),
            "city": city,
            "region": region,
            "country_code": country_code,
            "google_location_id": google_location_id,
            "is_verified": bool(google_location_id),
        }
        client["locations"].append(loc)
        return loc

    def invite_client(
        self,
        *,
        client_id: str,
        invited_email: str,
        invited_role: Literal["BUSINESS_OWNER", "BUSINESS_MANAGER", "ANALYST"],
        requested_google_scopes: list[str],
    ) -> dict[str, Any]:
        client = self._find_client(client_id)
        inv = {
            "id": f"inv-{uuid4().hex[:8]}",
            "invited_email": invited_email.strip().lower(),
            "invited_role": invited_role,
            "requested_google_scopes": requested_google_scopes,
            "status": "pending",
            "created_at": datetime.now(UTC).isoformat(),
        }
        client["invitations"].insert(0, inv)
        return inv

    def simulate_client_owner_grant_update(
        self, *, client_id: str, updates: dict[str, Any]
    ) -> dict[str, Any]:
        client = self._find_client(client_id)
        now_iso = datetime.now(UTC).isoformat()
        grant = client.get("access_grant")
        if grant is None:
            grant = {
                "id": f"grant-{uuid4().hex[:8]}",
                "client_tenant_id": f"ten-client-{client['slug']}",
                "granted_by_email": client.get("contact_email") or "owner@client.example",
                "allow_read_reviews": True,
                "allow_ai_analysis": True,
                "allow_draft_responses": True,
                "allow_publish_google_replies": False,
                "allow_manage_google_integrations": False,
                "allow_export_reports": True,
                "is_revoked": False,
                "updated_at": now_iso,
            }
            client["access_grant"] = grant
            client["status"] = "active"
            for inv in client["invitations"]:
                if inv["status"] == "pending":
                    inv["status"] = "accepted"

        for k in (
            "allow_read_reviews",
            "allow_ai_analysis",
            "allow_draft_responses",
            "allow_publish_google_replies",
            "allow_manage_google_integrations",
            "allow_export_reports",
            "is_revoked",
        ):
            if k in updates and updates[k] is not None:
                grant[k] = bool(updates[k])

        if grant["is_revoked"]:
            grant["allow_publish_google_replies"] = False
            grant["allow_manage_google_integrations"] = False
        grant["updated_at"] = now_iso
        return grant

    def update_member_permissions(
        self,
        *,
        member_id: str,
        client_scope_ids: list[str] | None = None,
        can_approve_reports: bool | None = None,
        can_manage_whitelabel: bool | None = None,
        can_invite_members: bool | None = None,
    ) -> dict[str, Any]:
        member = next((m for m in self._team if m["id"] == member_id), None)
        if member is None:
            raise ResourceNotFoundError("TeamMember", member_id)
        if client_scope_ids is not None and not member["all_clients_access"]:
            valid_ids = {c["id"] for c in self._clients}
            member["client_scope_ids"] = [cid for cid in client_scope_ids if cid in valid_ids]
        if can_approve_reports is not None:
            member["can_approve_reports"] = can_approve_reports
        if can_manage_whitelabel is not None:
            member["can_manage_whitelabel"] = can_manage_whitelabel
        if can_invite_members is not None:
            member["can_invite_members"] = can_invite_members
        return member

    def update_white_label(self, payload: WhiteLabelConfigPayload) -> dict[str, Any]:
        dumped = payload.model_dump(mode="json")
        hostname = dumped["custom_domain"].get("hostname")
        if hostname:
            digest = hashlib.sha256(
                f"{self._agency['id']}:{hostname}:reviewguard-domain".encode()
            ).hexdigest()[:20]
            dumped["custom_domain"]["dns_txt_record"] = f"reviewguard-verify={digest}"
            if dumped["custom_domain"]["verification_status"] == "unconfigured":
                dumped["custom_domain"]["verification_status"] = "pending_dns"
                dumped["custom_domain"]["ssl_status"] = "pending_tls"
        else:
            dumped["custom_domain"]["verification_status"] = "unconfigured"
            dumped["custom_domain"]["dns_txt_record"] = None
            dumped["custom_domain"]["ssl_status"] = "unconfigured"
        self._white_label = dumped
        return {
            "agency_slug": self._agency["slug"],
            "plan_tier": self._agency["plan_tier"],
            "white_label_eligible": self._agency["white_label_enabled"],
            "settings": self._white_label,
        }

    def get_public_branding(self, slug: str | None) -> dict[str, Any]:
        if slug and slug.strip().lower() in {
            self._agency["slug"],
            "apex",
            "apex-partners",
        }:
            return {
                "white_labeled": True,
                "agency_slug": self._agency["slug"],
                "brand_name": self._white_label["brand_name"],
                "logo_url": self._white_label.get("logo_url"),
                "primary_color_hex": self._white_label["primary_color_hex"],
                "secondary_color_hex": self._white_label["secondary_color_hex"],
                "login_branding": self._white_label["login_branding"],
            }
        return {
            "white_labeled": False,
            "agency_slug": None,
            "brand_name": "AI ReviewGuard",
            "logo_url": None,
            "primary_color_hex": "#1D4ED8",
            "secondary_color_hex": "#0F172A",
            "login_branding": {
                "headline": "Sign in to your workspace",
                "subheadline": "Auth.js v5 session flow integrated with FastAPI tenant JWT verification.",
                "background_accent_hex": "#0F172A",
                "hide_powered_by": False,
            },
        }

    def export_branded_sample_pdf(self) -> tuple[bytes, str, str]:
        analytics_store = get_analytics_preview_store()
        report = analytics_store.get_analytics(range_days=30)
        wl = self._white_label
        rb = wl.get("report_branding", {})
        report["white_label_branding"] = {
            "enabled": True,
            "brand_name": wl["brand_name"],
            "logo_url": wl.get("logo_url"),
            "primary_color_hex": wl["primary_color_hex"],
            "secondary_color_hex": wl["secondary_color_hex"],
            "header_title": rb.get("header_title", f"{wl['brand_name']} — Executive Report"),
            "footer_text": rb.get("footer_text", f"Prepared by {wl['brand_name']}."),
            "hide_reviewguard_attribution": bool(
                rb.get("hide_reviewguard_attribution", False)
            ),
        }
        stamp = datetime.now(UTC).strftime("%Y%m%d")
        filename = f"{slugify(wl['brand_name'])}-branded-report-{stamp}.pdf"
        return render_analytics_pdf(report), "application/pdf", filename

    def _find_client(self, client_id: str) -> dict[str, Any]:
        found = next((c for c in self._clients if c["id"] == client_id), None)
        if found is None:
            raise ResourceNotFoundError("AgencyClient", client_id)
        return found


@lru_cache(maxsize=1)
def get_agency_preview_store() -> AgencyInteractivePreviewStore:
    return AgencyInteractivePreviewStore()
