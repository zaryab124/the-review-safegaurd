# AI ReviewGuard — Phase 9: SaaS Billing & Subscription Engine

Owned by **IMPACT Enterprise**.

## 1. Subscription Tier Catalog (Platform-Admin Configurable)

All tier quotas, pricing, trial durations, and white-label flags live in the `billing_plans` database catalog (seeded in Alembic migration `0009_phase9_billing_and_subscriptions`) and can be updated dynamically by `SUPER_ADMIN` without redeploying:

| Tier | Businesses / Clients | Locations | Default Pricing | Trial | White-Label |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`STARTER`** | 1 business | 2 locations | \$49/mo (\$470/yr) | 14 days | No |
| **`GROWTH`** | 3 businesses | 10 locations | \$149/mo (\$1,430/yr) | 14 days | No |
| **`PROFESSIONAL`** | 10 businesses | 30 locations | \$349/mo (\$3,350/yr) | 14 days | No |
| **`AGENCY`** | 30 clients | 100 locations | \$699/mo (\$6,710/yr) | 14 days | Yes |
| **`ENTERPRISE`** | Custom limits (default 100) | Custom limits (default 500) | Negotiated pricing | 30 days | Yes |

Enterprise tenants also support per-tenant `custom_limits_override` JSONB overrides and negotiated monthly/annual pricing via `PUT /api/v1/billing/admin/tenants/{tenant_id}/subscription`.

## 2. Provider-Agnostic Payment Architecture

Core billing logic (`apps/api/app/services/billing_service.py`) depends exclusively on the abstract `PaymentProvider` interface in [payment_provider.py](file:///d:/reveiwers/apps/api/app/services/payment_provider.py):

- **`TestModePaymentProvider`** (`test_gateway`): Deterministic local/QA payment integration supporting checkouts, upgrades, cancellations, renewals, failure simulation, and HMAC-SHA256 webhooks. Explicitly forbidden when `APP_ENV=production`.
- **`StripePaymentProvider`** (`stripe`): Isolated official Stripe adapter supporting `Stripe-Signature` HMAC-SHA256 verification for markets where Stripe merchant onboarding is available.
- **`RegionalGatewayProvider`** (`regional_gateway`): Country-flexible adapter for target markets (e.g., `PK`, `NG`, `KE`, `EG`, `SA`, `TR`, `BD`, `ID`, `PH`, `CO`) where Stripe direct merchant onboarding is not assumed available.

Query `GET /api/v1/billing/providers?country=<ISO2>` to inspect regional merchant onboarding suitability and active provider routing.

## 3. Security Controls

1. **Never Trust Frontend Payment Status**:
   - All tenant billing request schemas enforce `ConfigDict(extra="forbid")`, rejecting any injected `payment_status` or `status` fields (`HTTP 422`).
   - Selecting a paid non-trial plan leaves the subscription `status="incomplete"`, `payment_status="pending"` with an `open` invoice until an authoritative, cryptographically signed provider webhook confirms settlement.
2. **Cryptographic Webhook Verification & Replay Deduplication**:
   - `POST /api/v1/billing/webhooks/{provider_name}` validates raw request bytes with constant-time `hmac.compare_digest` over `t=<unix_ts>.<raw_body>` and enforces a configurable replay timestamp window (`BILLING_WEBHOOK_TOLERANCE_SECONDS`, default `300s`).
   - Invalid or expired signatures return `HTTP 401 INVALID_WEBHOOK_SIGNATURE` and log a `rejected_signature` record in `billing_webhook_events`.
   - Duplicate `(provider_name, external_event_id)` deliveries return `200 {"status": "duplicate_ignored"}` with zero duplicate invoices or double renewals.
3. **API Idempotency Keys**:
   - Mutating billing endpoints honor `Idempotency-Key`, persisting SHA-256 request payload hashes in RLS-protected `billing_idempotency_keys`.
   - Same key + same payload replays the cached response (`idempotent_replay: true`); same key + altered payload fails with `HTTP 409 IDEMPOTENCY_KEY_CONFLICT`.
4. **PostgreSQL Row-Level Security**:
   - `billing_invoices` and `billing_idempotency_keys` enforce `ENABLE` + `FORCE ROW LEVEL SECURITY` scoped by `tenant_id`.

## 4. Usage Metering & Quota Enforcement

`GET /api/v1/billing/usage` and `enforce_usage_quota(...)` track and enforce all 7 required SaaS dimensions:
1. `reviews_synchronized`
2. `ai_analyses`
3. `ai_tokens`
4. `evidence_storage_mb` (backed by exact `evidence_storage_bytes`)
5. `connected_locations` (enforced directly in `POST /api/v1/locations` and agency location creation)
6. `active_clients` (enforced directly in agency client creation & downgrade guards)
7. `report_generations`

Exceeding a plan limit returns `HTTP 402 USAGE_LIMIT_EXCEEDED`; canceled or past-grace-period subscriptions return `HTTP 402 SUBSCRIPTION_INACTIVE` / `SUBSCRIPTION_PAST_DUE_LOCKED`. Downgrades that violate active location or client usage are blocked safely with `HTTP 409 DOWNGRADE_USAGE_EXCEEDS_TARGET`.

## 5. REST API Endpoints (`/api/v1/billing/*`)

| Method & Path | Permission | Purpose |
| :--- | :--- | :--- |
| `GET /api/v1/billing/plans` | Public | List active subscription tiers & limits |
| `GET /api/v1/billing/providers` | Public | Country-aware payment gateway recommendation |
| `GET /api/v1/billing/subscription` | `billing:read` | Current subscription, usage & invoices |
| `POST /api/v1/billing/subscription` | `billing:manage` | Create/select tier or start trial (idempotent) |
| `POST /api/v1/billing/subscription/change-plan` | `billing:manage` | Upgrade/downgrade with downgrade safety check |
| `POST /api/v1/billing/subscription/cancel` | `billing:manage` | Cancel at period end or immediately |
| `POST /api/v1/billing/subscription/renew` | `billing:manage` | Renew cycle & failed-payment handling |
| `GET /api/v1/billing/usage` | `billing:read` | All 7 real-time usage meters |
| `POST /api/v1/billing/usage/record` | `billing:manage` | Record usage & enforce quotas |
| `GET /api/v1/billing/invoices` | `billing:read` | Tenant-isolated invoice history |
| `POST /api/v1/billing/webhooks/{provider_name}` | HMAC-verified | Process authoritative provider webhook |
| `GET /api/v1/billing/admin/overview` | `platform:tenants:manage` | Platform admin MRR, plans & webhook log |
| `PATCH /api/v1/billing/admin/plans/{plan_code}` | `platform:tenants:manage` | Configure limits, pricing & trial days |
| `PUT /api/v1/billing/admin/tenants/{id}/subscription` | `platform:tenants:manage` | Configure Enterprise custom limits & pricing |
