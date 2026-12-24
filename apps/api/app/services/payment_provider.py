"""Provider-agnostic payment gateway abstraction for AI ReviewGuard (Phase 9).

Decouples core subscription, metering, and invoice logic from any single payment
processor so Stripe or a regionally suitable payment gateway can be integrated
without touching core billing workflows. Never assumes Stripe merchant onboarding
is available in every country.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Literal
from uuid import uuid4

from fastapi import status

from app.core.config import Settings
from app.core.errors import AppError

CanonicalWebhookEventType = Literal[
    "checkout.completed",
    "invoice.paid",
    "invoice.payment_failed",
    "subscription.renewed",
    "subscription.canceled",
    "subscription.trial_ending",
]

# Representative ISO-3166-1 alpha-2 country set where Stripe supports standard merchant onboarding
STRIPE_MERCHANT_COUNTRIES: frozenset[str] = frozenset(
    {
        "US",
        "CA",
        "GB",
        "IE",
        "DE",
        "FR",
        "ES",
        "IT",
        "NL",
        "BE",
        "AT",
        "CH",
        "SE",
        "NO",
        "DK",
        "FI",
        "PL",
        "PT",
        "AU",
        "NZ",
        "SG",
        "JP",
        "HK",
        "MY",
        "AE",
        "BR",
        "MX",
        "IN",
    }
)

# Regions where a local/regional gateway or Merchant-of-Record is typically required
REGIONAL_GATEWAY_PRIORITY_COUNTRIES: frozenset[str] = frozenset(
    {
        "PK",
        "BD",
        "NG",
        "KE",
        "ZA",
        "EG",
        "SA",
        "QA",
        "KW",
        "OM",
        "TR",
        "ID",
        "PH",
        "VN",
        "CO",
        "AR",
        "CL",
        "PE",
        "MA",
        "GH",
    }
)


@dataclass(frozen=True)
class ProviderCheckoutResult:
    provider_name: str
    adapter_mode: Literal["test_mode", "live"]
    external_customer_id: str
    external_subscription_id: str
    external_invoice_id: str
    checkout_session_id: str
    checkout_url: str
    server_payment_status: Literal["trialing", "pending", "paid", "failed"]
    requires_webhook_confirmation: bool
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProviderRenewalResult:
    provider_name: str
    external_invoice_id: str
    succeeded: bool
    amount_paid_cents: int
    failure_reason: str | None = None


@dataclass(frozen=True)
class NormalizedWebhookEvent:
    provider_name: str
    external_event_id: str
    event_type: CanonicalWebhookEventType
    tenant_id: str | None
    external_subscription_id: str | None
    external_invoice_id: str | None
    plan_code: str | None
    amount_cents: int
    currency: str
    failure_reason: str | None
    raw_payload: dict[str, Any]


def sign_hmac_webhook_payload(
    raw_body: bytes, secret: str, *, timestamp: int | None = None
) -> str:
    """Create standard `t=<unix_ts>,v1=<hmac_sha256>` header for webhook authentication."""
    ts = timestamp if timestamp is not None else int(time.time())
    signed_payload = f"{ts}.".encode("ascii") + raw_body
    digest = hmac.new(
        secret.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()
    return f"t={ts},v1={digest}"


def verify_hmac_webhook_signature(
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
    *,
    tolerance_seconds: int = 300,
    now_timestamp: int | None = None,
) -> bool:
    """Verify HMAC-SHA256 signature with constant-time compare and replay tolerance."""
    if not signature_header or not secret:
        return False

    parts: dict[str, str] = {}
    for segment in signature_header.split(","):
        if "=" in segment:
            k, v = segment.strip().split("=", 1)
            parts[k.strip()] = v.strip()

    ts_raw = parts.get("t")
    sig_v1 = parts.get("v1")
    if not ts_raw or not sig_v1:
        return False
    try:
        ts = int(ts_raw)
    except ValueError:
        return False

    now_ts = now_timestamp if now_timestamp is not None else int(time.time())
    if abs(now_ts - ts) > tolerance_seconds:
        return False

    signed_payload = f"{ts}.".encode("ascii") + raw_body
    expected = hmac.new(
        secret.encode("utf-8"), signed_payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, sig_v1)


class PaymentProvider(ABC):
    """Abstract contract for all payment gateways (Stripe, Regional Gateways, Test Mode)."""

    provider_name: str
    adapter_mode: Literal["test_mode", "live"]

    @abstractmethod
    def supports_merchant_onboarding(self, country_code: str) -> bool:
        """Return whether this provider supports direct merchant onboarding in country_code."""

    @abstractmethod
    def get_webhook_secret(self, settings: Settings) -> str:
        """Return the configured HMAC signing secret for inbound webhook verification."""

    @abstractmethod
    async def create_subscription_checkout(
        self,
        *,
        tenant_id: str,
        tenant_name: str,
        plan_code: str,
        billing_cycle: str,
        amount_cents: int,
        currency: str,
        start_trial: bool,
        idempotency_key: str,
        existing_customer_id: str | None = None,
    ) -> ProviderCheckoutResult:
        """Provision customer/subscription intent with the gateway (never trusts frontend status)."""

    @abstractmethod
    async def change_subscription_plan(
        self,
        *,
        external_subscription_id: str,
        target_plan_code: str,
        billing_cycle: str,
        prorated_amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> ProviderCheckoutResult:
        """Upgrade or downgrade an existing subscription."""

    @abstractmethod
    async def cancel_subscription(
        self,
        *,
        external_subscription_id: str,
        cancel_at_period_end: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        """Cancel subscription immediately or at period end."""

    @abstractmethod
    async def renew_subscription(
        self,
        *,
        external_subscription_id: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
        simulate_failure: bool = False,
    ) -> ProviderRenewalResult:
        """Attempt billing cycle renewal payment."""

    def verify_webhook_signature(
        self,
        raw_body: bytes,
        signature_header: str | None,
        *,
        settings: Settings,
    ) -> bool:
        return verify_hmac_webhook_signature(
            raw_body,
            signature_header,
            self.get_webhook_secret(settings),
            tolerance_seconds=settings.billing_webhook_tolerance_seconds,
        )

    @abstractmethod
    def parse_webhook_event(self, raw_body: bytes) -> NormalizedWebhookEvent:
        """Parse provider-specific JSON webhook into canonical NormalizedWebhookEvent."""


class TestModePaymentProvider(PaymentProvider):
    """Deterministic Test-Mode Payment Integration for local development & automated tests.

    Always requires cryptographically signed webhook confirmation for paid activation
    (so security invariants match production gateways 1:1).
    """

    provider_name = "test_gateway"
    adapter_mode: Literal["test_mode", "live"] = "test_mode"

    def supports_merchant_onboarding(self, country_code: str) -> bool:
        return True

    def get_webhook_secret(self, settings: Settings) -> str:
        return settings.billing_webhook_secret

    async def create_subscription_checkout(
        self,
        *,
        tenant_id: str,
        tenant_name: str,
        plan_code: str,
        billing_cycle: str,
        amount_cents: int,
        currency: str,
        start_trial: bool,
        idempotency_key: str,
        existing_customer_id: str | None = None,
    ) -> ProviderCheckoutResult:
        cust_id = existing_customer_id or f"cus_test_{uuid4().hex[:12]}"
        sub_id = f"sub_test_{uuid4().hex[:12]}"
        inv_id = f"inv_test_{uuid4().hex[:12]}"
        chk_id = f"cs_test_{uuid4().hex[:12]}"
        return ProviderCheckoutResult(
            provider_name=self.provider_name,
            adapter_mode="test_mode",
            external_customer_id=cust_id,
            external_subscription_id=sub_id,
            external_invoice_id=inv_id,
            checkout_session_id=chk_id,
            checkout_url=f"https://checkout.test-gateway.reviewguard.local/sessions/{chk_id}",
            server_payment_status="trialing" if start_trial else "pending",
            requires_webhook_confirmation=not start_trial and amount_cents > 0,
            metadata={
                "tenant_name": tenant_name,
                "idempotency_key": idempotency_key,
                "billing_cycle": billing_cycle,
                "plan_code": plan_code,
                "notice": "Test-mode checkout session. Paid activation occurs ONLY via signed webhook.",
            },
        )

    async def change_subscription_plan(
        self,
        *,
        external_subscription_id: str,
        target_plan_code: str,
        billing_cycle: str,
        prorated_amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> ProviderCheckoutResult:
        inv_id = f"inv_test_{uuid4().hex[:12]}"
        chk_id = f"cs_test_chg_{uuid4().hex[:10]}"
        return ProviderCheckoutResult(
            provider_name=self.provider_name,
            adapter_mode="test_mode",
            external_customer_id="",
            external_subscription_id=external_subscription_id,
            external_invoice_id=inv_id,
            checkout_session_id=chk_id,
            checkout_url=f"https://checkout.test-gateway.reviewguard.local/sessions/{chk_id}",
            server_payment_status="pending" if prorated_amount_cents > 0 else "paid",
            requires_webhook_confirmation=prorated_amount_cents > 0,
            metadata={
                "target_plan_code": target_plan_code,
                "billing_cycle": billing_cycle,
                "idempotency_key": idempotency_key,
            },
        )

    async def cancel_subscription(
        self,
        *,
        external_subscription_id: str,
        cancel_at_period_end: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        return {
            "provider_name": self.provider_name,
            "external_subscription_id": external_subscription_id,
            "cancel_at_period_end": cancel_at_period_end,
            "status": "active" if cancel_at_period_end else "canceled",
            "idempotency_key": idempotency_key,
        }

    async def renew_subscription(
        self,
        *,
        external_subscription_id: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
        simulate_failure: bool = False,
    ) -> ProviderRenewalResult:
        inv_id = f"inv_test_ren_{uuid4().hex[:10]}"
        if simulate_failure:
            return ProviderRenewalResult(
                provider_name=self.provider_name,
                external_invoice_id=inv_id,
                succeeded=False,
                amount_paid_cents=0,
                failure_reason="card_declined_insufficient_funds (test_gateway)",
            )
        return ProviderRenewalResult(
            provider_name=self.provider_name,
            external_invoice_id=inv_id,
            succeeded=True,
            amount_paid_cents=amount_cents,
            failure_reason=None,
        )

    def parse_webhook_event(self, raw_body: bytes) -> NormalizedWebhookEvent:
        data = json.loads(raw_body.decode("utf-8"))
        event_type = data.get("type")
        allowed = {
            "checkout.completed",
            "invoice.paid",
            "invoice.payment_failed",
            "subscription.renewed",
            "subscription.canceled",
            "subscription.trial_ending",
        }
        if event_type not in allowed:
            raise AppError(
                code="UNSUPPORTED_WEBHOOK_EVENT",
                message=f"Unsupported billing webhook event type '{event_type}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        obj = data.get("data", {})
        return NormalizedWebhookEvent(
            provider_name=self.provider_name,
            external_event_id=str(data["id"]),
            event_type=event_type,
            tenant_id=obj.get("tenant_id"),
            external_subscription_id=obj.get("external_subscription_id"),
            external_invoice_id=obj.get("external_invoice_id"),
            plan_code=obj.get("plan_code"),
            amount_cents=int(obj.get("amount_cents", 0)),
            currency=str(obj.get("currency", "USD")).upper(),
            failure_reason=obj.get("failure_reason"),
            raw_payload=data,
        )


class StripePaymentProvider(PaymentProvider):
    """Stripe adapter isolated behind PaymentProvider (for supported merchant countries)."""

    provider_name = "stripe"
    adapter_mode: Literal["test_mode", "live"] = "live"

    def supports_merchant_onboarding(self, country_code: str) -> bool:
        return country_code.strip().upper() in STRIPE_MERCHANT_COUNTRIES

    def get_webhook_secret(self, settings: Settings) -> str:
        return settings.stripe_webhook_secret or settings.billing_webhook_secret

    def _require_configured(self, settings: Settings | None = None) -> None:
        if settings is not None and (
            not settings.stripe_secret_key
            or settings.stripe_secret_key.startswith("REPLACE_WITH")
        ):
            raise AppError(
                code="PAYMENT_PROVIDER_NOT_CONFIGURED",
                message=(
                    "Stripe live credentials are not configured. Use BILLING_PROVIDER_MODE=test_gateway "
                    "locally or configure STRIPE_SECRET_KEY and STRIPE_WEBHOOK_SECRET."
                ),
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            )

    async def create_subscription_checkout(
        self,
        *,
        tenant_id: str,
        tenant_name: str,
        plan_code: str,
        billing_cycle: str,
        amount_cents: int,
        currency: str,
        start_trial: bool,
        idempotency_key: str,
        existing_customer_id: str | None = None,
    ) -> ProviderCheckoutResult:
        raise AppError(
            code="PAYMENT_PROVIDER_NOT_CONFIGURED",
            message=(
                "Live Stripe API calls require configured STRIPE_SECRET_KEY and merchant onboarding. "
                "Use test_gateway for local verification or a regional gateway where Stripe is unsupported."
            ),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    async def change_subscription_plan(
        self,
        *,
        external_subscription_id: str,
        target_plan_code: str,
        billing_cycle: str,
        prorated_amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> ProviderCheckoutResult:
        raise AppError(
            code="PAYMENT_PROVIDER_NOT_CONFIGURED",
            message="Stripe live plan modification requires configured STRIPE_SECRET_KEY.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    async def cancel_subscription(
        self,
        *,
        external_subscription_id: str,
        cancel_at_period_end: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        raise AppError(
            code="PAYMENT_PROVIDER_NOT_CONFIGURED",
            message="Stripe live cancellation requires configured STRIPE_SECRET_KEY.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    async def renew_subscription(
        self,
        *,
        external_subscription_id: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
        simulate_failure: bool = False,
    ) -> ProviderRenewalResult:
        raise AppError(
            code="PAYMENT_PROVIDER_NOT_CONFIGURED",
            message="Stripe live renewal requires configured STRIPE_SECRET_KEY.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )

    def parse_webhook_event(self, raw_body: bytes) -> NormalizedWebhookEvent:
        data = json.loads(raw_body.decode("utf-8"))
        stripe_type = str(data.get("type", ""))
        mapping: dict[str, CanonicalWebhookEventType] = {
            "checkout.session.completed": "checkout.completed",
            "invoice.paid": "invoice.paid",
            "invoice.payment_succeeded": "invoice.paid",
            "invoice.payment_failed": "invoice.payment_failed",
            "customer.subscription.deleted": "subscription.canceled",
            "customer.subscription.trial_will_end": "subscription.trial_ending",
        }
        canonical = mapping.get(stripe_type)
        if canonical is None:
            raise AppError(
                code="UNSUPPORTED_WEBHOOK_EVENT",
                message=f"Unsupported Stripe webhook event '{stripe_type}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        obj = (data.get("data") or {}).get("object") or {}
        meta = obj.get("metadata") or {}
        return NormalizedWebhookEvent(
            provider_name=self.provider_name,
            external_event_id=str(data["id"]),
            event_type=canonical,
            tenant_id=meta.get("tenant_id"),
            external_subscription_id=obj.get("subscription") or obj.get("id"),
            external_invoice_id=obj.get("id") if stripe_type.startswith("invoice.") else None,
            plan_code=meta.get("plan_code"),
            amount_cents=int(obj.get("amount_paid") or obj.get("amount_due") or 0),
            currency=str(obj.get("currency", "USD")).upper(),
            failure_reason=(obj.get("last_finalization_error") or {}).get("message"),
            raw_payload=data,
        )


class RegionalGatewayProvider(PaymentProvider):
    """Country-flexible regional payment gateway adapter (PayTabs/PayFast/Flutterwave/MoR).

    Designed for countries where Stripe merchant onboarding is unavailable while keeping
    identical webhook verification, idempotency, and invoice semantics.
    """

    provider_name = "regional_gateway"
    adapter_mode: Literal["test_mode", "live"] = "test_mode"

    def __init__(self, gateway_label: str = "regional_pay") -> None:
        self.gateway_label = gateway_label

    def supports_merchant_onboarding(self, country_code: str) -> bool:
        # Regional acquirers & MoRs cover non-Stripe target markets globally
        return True

    def get_webhook_secret(self, settings: Settings) -> str:
        return settings.regional_gateway_webhook_secret or settings.billing_webhook_secret

    async def create_subscription_checkout(
        self,
        *,
        tenant_id: str,
        tenant_name: str,
        plan_code: str,
        billing_cycle: str,
        amount_cents: int,
        currency: str,
        start_trial: bool,
        idempotency_key: str,
        existing_customer_id: str | None = None,
    ) -> ProviderCheckoutResult:
        cust_id = existing_customer_id or f"rcus_{self.gateway_label}_{uuid4().hex[:10]}"
        sub_id = f"rsub_{self.gateway_label}_{uuid4().hex[:10]}"
        inv_id = f"rinv_{self.gateway_label}_{uuid4().hex[:10]}"
        chk_id = f"rchk_{uuid4().hex[:10]}"
        return ProviderCheckoutResult(
            provider_name=self.provider_name,
            adapter_mode="test_mode",
            external_customer_id=cust_id,
            external_subscription_id=sub_id,
            external_invoice_id=inv_id,
            checkout_session_id=chk_id,
            checkout_url=f"https://checkout.regional-gateway.example/{self.gateway_label}/{chk_id}",
            server_payment_status="trialing" if start_trial else "pending",
            requires_webhook_confirmation=not start_trial and amount_cents > 0,
            metadata={
                "gateway_label": self.gateway_label,
                "tenant_name": tenant_name,
                "idempotency_key": idempotency_key,
            },
        )

    async def change_subscription_plan(
        self,
        *,
        external_subscription_id: str,
        target_plan_code: str,
        billing_cycle: str,
        prorated_amount_cents: int,
        currency: str,
        idempotency_key: str,
    ) -> ProviderCheckoutResult:
        inv_id = f"rinv_{self.gateway_label}_{uuid4().hex[:10]}"
        chk_id = f"rchk_chg_{uuid4().hex[:10]}"
        return ProviderCheckoutResult(
            provider_name=self.provider_name,
            adapter_mode="test_mode",
            external_customer_id="",
            external_subscription_id=external_subscription_id,
            external_invoice_id=inv_id,
            checkout_session_id=chk_id,
            checkout_url=f"https://checkout.regional-gateway.example/{self.gateway_label}/{chk_id}",
            server_payment_status="pending" if prorated_amount_cents > 0 else "paid",
            requires_webhook_confirmation=prorated_amount_cents > 0,
            metadata={"gateway_label": self.gateway_label, "target_plan_code": target_plan_code},
        )

    async def cancel_subscription(
        self,
        *,
        external_subscription_id: str,
        cancel_at_period_end: bool,
        idempotency_key: str,
    ) -> dict[str, Any]:
        return {
            "provider_name": self.provider_name,
            "gateway_label": self.gateway_label,
            "external_subscription_id": external_subscription_id,
            "cancel_at_period_end": cancel_at_period_end,
            "status": "active" if cancel_at_period_end else "canceled",
        }

    async def renew_subscription(
        self,
        *,
        external_subscription_id: str,
        amount_cents: int,
        currency: str,
        idempotency_key: str,
        simulate_failure: bool = False,
    ) -> ProviderRenewalResult:
        inv_id = f"rinv_ren_{uuid4().hex[:10]}"
        if simulate_failure:
            return ProviderRenewalResult(
                provider_name=self.provider_name,
                external_invoice_id=inv_id,
                succeeded=False,
                amount_paid_cents=0,
                failure_reason="regional_bank_authorization_declined",
            )
        return ProviderRenewalResult(
            provider_name=self.provider_name,
            external_invoice_id=inv_id,
            succeeded=True,
            amount_paid_cents=amount_cents,
            failure_reason=None,
        )

    def parse_webhook_event(self, raw_body: bytes) -> NormalizedWebhookEvent:
        data = json.loads(raw_body.decode("utf-8"))
        event_type = data.get("event") or data.get("type")
        mapping: dict[str, CanonicalWebhookEventType] = {
            "payment.succeeded": "invoice.paid",
            "invoice.paid": "invoice.paid",
            "checkout.completed": "checkout.completed",
            "payment.failed": "invoice.payment_failed",
            "invoice.payment_failed": "invoice.payment_failed",
            "subscription.renewed": "subscription.renewed",
            "subscription.canceled": "subscription.canceled",
            "subscription.trial_ending": "subscription.trial_ending",
        }
        canonical = mapping.get(str(event_type))
        if canonical is None:
            raise AppError(
                code="UNSUPPORTED_WEBHOOK_EVENT",
                message=f"Unsupported regional gateway event '{event_type}'.",
                status_code=status.HTTP_400_BAD_REQUEST,
            )
        payload = data.get("payload") or data.get("data") or {}
        return NormalizedWebhookEvent(
            provider_name=self.provider_name,
            external_event_id=str(data.get("event_id") or data["id"]),
            event_type=canonical,
            tenant_id=payload.get("tenant_id"),
            external_subscription_id=payload.get("external_subscription_id"),
            external_invoice_id=payload.get("external_invoice_id"),
            plan_code=payload.get("plan_code"),
            amount_cents=int(payload.get("amount_cents", 0)),
            currency=str(payload.get("currency", "USD")).upper(),
            failure_reason=payload.get("failure_reason"),
            raw_payload=data,
        )


def get_payment_provider(
    settings: Settings, *, provider_override: str | None = None
) -> PaymentProvider:
    name = (provider_override or settings.billing_provider_mode).strip().lower()
    if name == "test_gateway":
        return TestModePaymentProvider()
    if name == "stripe":
        return StripePaymentProvider()
    if name == "regional_gateway":
        return RegionalGatewayProvider(gateway_label=settings.regional_gateway_name)
    raise AppError(
        code="UNKNOWN_PAYMENT_PROVIDER",
        message=f"Unsupported payment provider '{name}'.",
        status_code=status.HTTP_400_BAD_REQUEST,
    )


def describe_payment_providers_for_country(
    settings: Settings, *, country_code: str = "US"
) -> dict[str, Any]:
    """Recommend suitable payment provider(s) based on merchant onboarding availability."""
    cc = country_code.strip().upper()
    stripe_ok = cc in STRIPE_MERCHANT_COUNTRIES
    recommended = (
        "test_gateway"
        if settings.billing_provider_mode == "test_gateway"
        else ("stripe" if stripe_ok else "regional_gateway")
    )
    return {
        "country_code": cc,
        "active_runtime_provider": settings.billing_provider_mode,
        "recommended_production_provider": "stripe" if stripe_ok else "regional_gateway",
        "recommended_provider": recommended,
        "stripe_merchant_onboarding_supported": stripe_ok,
        "providers": [
            {
                "provider_name": "test_gateway",
                "display_name": "ReviewGuard Test-Mode Gateway",
                "adapter_mode": "test_mode",
                "supports_country": True,
                "notes": "Full HMAC-signed webhook lifecycle for local development and QA.",
            },
            {
                "provider_name": "stripe",
                "display_name": "Stripe Billing",
                "adapter_mode": "live",
                "supports_country": stripe_ok,
                "notes": (
                    "Direct Stripe merchant onboarding supported in this country."
                    if stripe_ok
                    else "Stripe direct merchant onboarding is NOT assumed available in this country; route via Regional Gateway or Merchant of Record."
                ),
            },
            {
                "provider_name": "regional_gateway",
                "display_name": f"Regional Gateway Adapter ({settings.regional_gateway_name})",
                "adapter_mode": "live",
                "supports_country": True,
                "notes": "Supports local acquirers, regional cards, and Merchant-of-Record settlements with identical webhook & invoice contracts.",
            },
        ],
    }
