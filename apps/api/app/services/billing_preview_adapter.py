"""Interactive Phase 9 SaaS Billing, Usage Metering & Platform Admin Plan Preview Store (Demo Data).

Uses the exact Phase 9 plan tiers (STARTER, GROWTH, PROFESSIONAL, AGENCY, ENTERPRISE),
regional payment provider discovery (`describe_payment_providers_for_country`), and
real HMAC-SHA256 webhook signature signing/verification so `/dashboard/billing` and
`/admin/subscriptions` work interactively end-to-end.
"""
from __future__ import annotations

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from typing import Any, Literal
from uuid import uuid4

from app.core.config import get_settings
from app.core.errors import AppError, ResourceNotFoundError
from app.services.billing_service import DEFAULT_BILLING_PLANS, PLAN_RANK
from app.services.payment_provider import (
    describe_payment_providers_for_country,
    sign_hmac_webhook_payload,
    verify_hmac_webhook_signature,
)


class BillingInteractivePreviewStore:
    def __init__(self) -> None:
        now = datetime.now(UTC)
        self._plans: dict[str, dict[str, Any]] = {}
        for spec in DEFAULT_BILLING_PLANS:
            self._plans[spec["code"]] = {
                "code": spec["code"],
                "display_name": spec["display_name"],
                "description": spec["description"],
                "sort_order": spec["sort_order"],
                "monthly_price_cents": int(spec["monthly_price_cents"]),
                "monthly_price_usd": round(spec["monthly_price_cents"] / 100.0, 2),
                "annual_price_cents": int(spec["annual_price_cents"]),
                "annual_price_usd": round(spec["annual_price_cents"] / 100.0, 2),
                "currency": spec["currency"],
                "is_custom_pricing": spec["is_custom_pricing"],
                "trial_days": spec["trial_days"],
                "white_label_enabled": spec["white_label_enabled"],
                "limits": {
                    "business_limit": spec["business_limit"],
                    "location_limit": spec["location_limit"],
                    "client_limit": spec["client_limit"],
                    "seat_limit": spec["seat_limit"],
                    "review_sync_limit": spec["review_sync_limit"],
                    "ai_analysis_limit": spec["ai_analysis_limit"],
                    "monthly_ai_token_limit": int(spec["monthly_ai_token_limit"]),
                    "monthly_ai_cost_limit_usd": float(spec["monthly_ai_cost_limit_usd"]),
                    "evidence_storage_limit_mb": spec["evidence_storage_limit_mb"],
                    "report_generation_limit": spec["report_generation_limit"],
                },
            }

        self._subscription: dict[str, Any] = {
            "id": "sub-preview-001",
            "plan_tier": "growth",
            "billing_cycle": "monthly",
            "status": "active",
            "payment_status": "paid",
            "provider_name": "test_gateway",
            "country_code": "US",
            "currency": "USD",
            "monthly_price_cents": 14900,
            "monthly_price_usd": 149.0,
            "annual_price_cents": 143000,
            "annual_price_usd": 1430.0,
            "trial_ends_at": None,
            "trial_days_remaining": 0,
            "current_period_start": (now - timedelta(days=11)).isoformat(),
            "current_period_end": (now + timedelta(days=19)).isoformat(),
            "cancel_at_period_end": False,
            "canceled_at": None,
            "grace_period_ends_at": None,
            "failed_payment_count": 0,
            "last_payment_error": None,
            "external_customer_id": "cus_test_meridian01",
            "external_subscription_id": "sub_test_meridian01",
        }

        self._usage_counts: dict[str, float | int] = {
            "reviews_synchronized": 2480,
            "ai_analyses": 612,
            "ai_tokens": 1_140_500,
            "evidence_storage_mb": 142.4,
            "connected_locations": 4,
            "active_clients": 2,
            "report_generations": 31,
        }

        self._invoices: list[dict[str, Any]] = [
            {
                "id": "inv-prev-103",
                "invoice_number": "INV-RG-202612-8A4F10",
                "provider_name": "test_gateway",
                "external_invoice_id": "inv_test_103",
                "status": "paid",
                "billing_reason": "subscription_cycle",
                "currency": "USD",
                "amount_due_usd": 149.0,
                "amount_paid_usd": 149.0,
                "issued_at": (now - timedelta(days=11)).isoformat(),
                "paid_at": (now - timedelta(days=11)).isoformat(),
                "failure_reason": None,
            },
            {
                "id": "inv-prev-102",
                "invoice_number": "INV-RG-202611-4C9B22",
                "provider_name": "test_gateway",
                "external_invoice_id": "inv_test_102",
                "status": "paid",
                "billing_reason": "subscription_cycle",
                "currency": "USD",
                "amount_due_usd": 149.0,
                "amount_paid_usd": 149.0,
                "issued_at": (now - timedelta(days=41)).isoformat(),
                "paid_at": (now - timedelta(days=41)).isoformat(),
                "failure_reason": None,
            },
        ]

        self._webhook_log: list[dict[str, Any]] = [
            {
                "id": "wh-prev-001",
                "provider_name": "test_gateway",
                "external_event_id": "evt_test_seed_001",
                "event_type": "invoice.paid",
                "signature_verified": True,
                "processing_status": "processed",
                "created_at": (now - timedelta(days=11)).isoformat(),
            }
        ]

    def _build_usage_meters(self) -> list[dict[str, Any]]:
        plan = self._plans[self._subscription["plan_tier"]]
        lim = plan["limits"]
        specs = [
            ("reviews_synchronized", "Reviews Synchronized", lim["review_sync_limit"], "reviews"),
            ("ai_analyses", "AI Analyses", lim["ai_analysis_limit"], "analyses"),
            ("ai_tokens", "AI Token Consumption", lim["monthly_ai_token_limit"], "tokens"),
            ("evidence_storage_mb", "Evidence Storage", lim["evidence_storage_limit_mb"], "MB"),
            ("connected_locations", "Connected Locations", lim["location_limit"], "locations"),
            ("active_clients", "Active Clients / Businesses", max(lim["client_limit"], lim["business_limit"]), "clients"),
            ("report_generations", "Report Generation Usage", lim["report_generation_limit"], "reports"),
        ]
        meters = []
        for key, label, limit, unit in specs:
            used = self._usage_counts[key]
            pct = round((float(used) / float(limit)) * 100.0, 1) if limit > 0 else 0.0
            meters.append(
                {
                    "metric": key,
                    "label": label,
                    "used": used,
                    "limit": limit,
                    "unit": unit,
                    "utilization_pct": min(pct, 100.0),
                    "over_limit": float(used) > float(limit) if limit > 0 else False,
                }
            )
        return meters

    def get_state(self, *, country_code: str | None = None) -> dict[str, Any]:
        cc = (country_code or self._subscription.get("country_code") or "US").upper()
        self._subscription["country_code"] = cc
        plan = self._plans[self._subscription["plan_tier"]]
        sub_copy = {
            **deepcopy(self._subscription),
            "limits": deepcopy(plan["limits"]),
            "white_label_enabled": plan["white_label_enabled"],
            "monthly_price_cents": plan["monthly_price_cents"],
            "monthly_price_usd": plan["monthly_price_usd"],
            "annual_price_cents": plan["annual_price_cents"],
            "annual_price_usd": plan["annual_price_usd"],
        }
        return {
            "meta": {
                "is_demo_data": True,
                "data_source": "demo_adapter",
                "notice": (
                    "DEMO DATA — Interactive Phase 9 SaaS Billing & Test-Mode Payment Gateway "
                    "(paid state changes execute via HMAC-SHA256 signed webhook verification)."
                ),
                "generated_at": datetime.now(UTC).isoformat(),
            },
            "subscription": sub_copy,
            "plans": sorted(self._plans.values(), key=lambda p: p["sort_order"]),
            "usage_meters": self._build_usage_meters(),
            "invoices": self._invoices,
            "provider_routing": describe_payment_providers_for_country(
                get_settings(), country_code=cc
            ),
            "webhook_audit": self._webhook_log[:12],
        }

    def change_plan(
        self,
        *,
        plan_code: str,
        billing_cycle: Literal["monthly", "annual"],
        start_trial: bool = False,
        provider_name: str | None = None,
    ) -> dict[str, Any]:
        code = plan_code.lower()
        if code not in self._plans:
            raise ResourceNotFoundError("BillingPlan", plan_code)
        target = self._plans[code]
        old_rank = PLAN_RANK.get(self._subscription["plan_tier"], 1)
        new_rank = PLAN_RANK.get(code, 1)

        if (
            new_rank < old_rank
            and int(self._usage_counts["connected_locations"])
            > target["limits"]["location_limit"]
        ):
                raise AppError(
                    code="DOWNGRADE_USAGE_EXCEEDS_TARGET",
                    message=(
                        f"Cannot downgrade to {target['display_name']}: "
                        f"active locations ({self._usage_counts['connected_locations']}) exceed "
                        f"target limit ({target['limits']['location_limit']})."
                    ),
                    status_code=409,
                )

        now = datetime.now(UTC)
        self._subscription["plan_tier"] = code
        self._subscription["billing_cycle"] = billing_cycle
        if provider_name:
            self._subscription["provider_name"] = provider_name
        self._subscription["cancel_at_period_end"] = False
        self._subscription["canceled_at"] = None

        amount_usd = (
            target["annual_price_usd"]
            if billing_cycle == "annual"
            else target["monthly_price_usd"]
        )
        if start_trial:
            self._subscription["status"] = "trialing"
            self._subscription["payment_status"] = "trialing"
            self._subscription["trial_ends_at"] = (
                now + timedelta(days=target["trial_days"])
            ).isoformat()
            self._subscription["trial_days_remaining"] = target["trial_days"]
        else:
            # Mirrors production rule: pending until signed webhook confirms payment!
            self._subscription["status"] = "incomplete" if amount_usd > 0 else "active"
            self._subscription["payment_status"] = "pending" if amount_usd > 0 else "paid"
            self._subscription["trial_ends_at"] = None
            self._subscription["trial_days_remaining"] = 0
            if amount_usd > 0:
                self._invoices.insert(
                    0,
                    {
                        "id": f"inv-prev-{uuid4().hex[:6]}",
                        "invoice_number": f"INV-RG-{now.strftime('%Y%m')}-{uuid4().hex[:6].upper()}",
                        "provider_name": self._subscription["provider_name"],
                        "external_invoice_id": f"inv_test_{uuid4().hex[:8]}",
                        "status": "open",
                        "billing_reason": "subscription_upgrade"
                        if new_rank > old_rank
                        else "subscription_create",
                        "currency": target["currency"],
                        "amount_due_usd": amount_usd,
                        "amount_paid_usd": 0.0,
                        "issued_at": now.isoformat(),
                        "paid_at": None,
                        "failure_reason": None,
                    },
                )
        return self.get_state()

    def simulate_signed_webhook(
        self,
        *,
        event_type: Literal[
            "invoice.paid",
            "invoice.payment_failed",
            "subscription.renewed",
            "subscription.canceled",
        ],
    ) -> dict[str, Any]:
        """Execute a REAL HMAC-SHA256 sign + verify round-trip for test-mode QA."""
        settings = get_settings()
        secret = settings.billing_webhook_secret
        now = datetime.now(UTC)
        plan = self._plans[self._subscription["plan_tier"]]
        amount_usd = (
            plan["annual_price_usd"]
            if self._subscription["billing_cycle"] == "annual"
            else plan["monthly_price_usd"]
        )
        evt_id = f"evt_test_{uuid4().hex[:10]}"
        payload_bytes = json.dumps(
            {
                "id": evt_id,
                "type": event_type,
                "data": {
                    "external_subscription_id": self._subscription["external_subscription_id"],
                    "amount_cents": round(amount_usd * 100),
                    "currency": plan["currency"],
                },
            }
        ).encode("utf-8")

        sig = sign_hmac_webhook_payload(payload_bytes, secret)
        verified = verify_hmac_webhook_signature(payload_bytes, sig, secret)
        assert verified is True

        open_inv = next((i for i in self._invoices if i["status"] == "open"), None)

        if event_type in {"invoice.paid", "subscription.renewed"}:
            self._subscription["status"] = "active"
            self._subscription["payment_status"] = "paid"
            self._subscription["failed_payment_count"] = 0
            self._subscription["last_payment_error"] = None
            self._subscription["grace_period_ends_at"] = None
            self._subscription["current_period_start"] = now.isoformat()
            self._subscription["current_period_end"] = (
                now
                + timedelta(
                    days=365 if self._subscription["billing_cycle"] == "annual" else 30
                )
            ).isoformat()
            if open_inv and event_type == "invoice.paid":
                open_inv["status"] = "paid"
                open_inv["amount_paid_usd"] = open_inv["amount_due_usd"]
                open_inv["paid_at"] = now.isoformat()
            else:
                self._invoices.insert(
                    0,
                    {
                        "id": f"inv-prev-{uuid4().hex[:6]}",
                        "invoice_number": f"INV-RG-{now.strftime('%Y%m')}-{uuid4().hex[:6].upper()}",
                        "provider_name": self._subscription["provider_name"],
                        "external_invoice_id": f"inv_test_{uuid4().hex[:8]}",
                        "status": "paid",
                        "billing_reason": "subscription_cycle",
                        "currency": plan["currency"],
                        "amount_due_usd": amount_usd,
                        "amount_paid_usd": amount_usd,
                        "issued_at": now.isoformat(),
                        "paid_at": now.isoformat(),
                        "failure_reason": None,
                    },
                )
        elif event_type == "invoice.payment_failed":
            self._subscription["status"] = "past_due"
            self._subscription["payment_status"] = "failed"
            self._subscription["failed_payment_count"] += 1
            self._subscription["last_payment_error"] = "card_declined_insufficient_funds"
            self._subscription["grace_period_ends_at"] = (
                now + timedelta(days=7)
            ).isoformat()
            if open_inv:
                open_inv["status"] = "payment_failed"
                open_inv["failure_reason"] = "card_declined_insufficient_funds"
            else:
                self._invoices.insert(
                    0,
                    {
                        "id": f"inv-prev-{uuid4().hex[:6]}",
                        "invoice_number": f"INV-RG-{now.strftime('%Y%m')}-{uuid4().hex[:6].upper()}",
                        "provider_name": self._subscription["provider_name"],
                        "external_invoice_id": f"inv_test_{uuid4().hex[:8]}",
                        "status": "payment_failed",
                        "billing_reason": "subscription_cycle",
                        "currency": plan["currency"],
                        "amount_due_usd": amount_usd,
                        "amount_paid_usd": 0.0,
                        "issued_at": now.isoformat(),
                        "paid_at": None,
                        "failure_reason": "card_declined_insufficient_funds",
                    },
                )
        elif event_type == "subscription.canceled":
            self._subscription["status"] = "canceled"
            self._subscription["payment_status"] = "canceled"
            self._subscription["canceled_at"] = now.isoformat()

        self._webhook_log.insert(
            0,
            {
                "id": f"wh-prev-{uuid4().hex[:6]}",
                "provider_name": self._subscription["provider_name"],
                "external_event_id": evt_id,
                "event_type": event_type,
                "signature_verified": True,
                "processing_status": "processed",
                "created_at": now.isoformat(),
            },
        )
        return self.get_state()

    def cancel_subscription(self, *, cancel_at_period_end: bool) -> dict[str, Any]:
        now = datetime.now(UTC)
        if cancel_at_period_end:
            self._subscription["cancel_at_period_end"] = True
        else:
            self._subscription["status"] = "canceled"
            self._subscription["payment_status"] = "canceled"
            self._subscription["canceled_at"] = now.isoformat()
        return self.get_state()

    def admin_update_plan(
        self, *, plan_code: str, updates: dict[str, Any]
    ) -> dict[str, Any]:
        code = plan_code.lower()
        if code not in self._plans:
            raise ResourceNotFoundError("BillingPlan", plan_code)
        plan = self._plans[code]
        for field in (
            "monthly_price_cents",
            "annual_price_cents",
            "trial_days",
            "white_label_enabled",
            "description",
        ):
            if field in updates and updates[field] is not None:
                plan[field] = updates[field]
        plan["monthly_price_usd"] = round(plan["monthly_price_cents"] / 100.0, 2)
        plan["annual_price_usd"] = round(plan["annual_price_cents"] / 100.0, 2)

        for lim_field in (
            "business_limit",
            "location_limit",
            "client_limit",
            "seat_limit",
            "review_sync_limit",
            "ai_analysis_limit",
            "monthly_ai_token_limit",
            "evidence_storage_limit_mb",
            "report_generation_limit",
        ):
            if lim_field in updates and updates[lim_field] is not None:
                plan["limits"][lim_field] = updates[lim_field]
        return self.get_state()


@lru_cache(maxsize=1)
def get_billing_preview_store() -> BillingInteractivePreviewStore:
    return BillingInteractivePreviewStore()
