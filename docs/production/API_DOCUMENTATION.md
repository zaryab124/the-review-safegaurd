# AI ReviewGuard — REST API Documentation (`/api/v1`)

**Owner:** IMPACT Enterprise  
**Base URL:** `https://api.<your-domain>/api/v1` (Local: `http://localhost:8000/api/v1`)  
**Interactive OpenAPI:** Available at `/api/v1/docs` and `/api/v1/openapi.json` in `development`/`staging` (disabled in `production` by default unless `ENABLE_PRODUCTION_DOCS=true`).

---

## 1. Authentication, Headers & Standard Envelopes

### Request Headers
| Header | Purpose |
| :--- | :--- |
| `Authorization: Bearer <access_token>` | Standard user/tenant JWT (`aud=ai-reviewguard-api`, 15 min TTL). Tenant context is resolved strictly from verified JWT + active `tenant_members` row (never trusted from raw client payload). |
| `X-Admin-Authorization: Bearer <admin_token>` | Privileged step-up Platform Admin JWT (`aud=ai-reviewguard-admin`, signed by separate `ADMIN_JWT_SECRET`, 30 min TTL). Required on all `/api/v1/admin/*` routes. |
| `Idempotency-Key: <unique-key>` | Required/recommended on billing mutations (`POST /billing/subscription`, `change-plan`, `cancel`, `renew`) to prevent duplicate charges. |
| `X-Billing-Signature` / `Stripe-Signature` | Cryptographic HMAC-SHA256 webhook signature (`t=<unix_ts>,v1=<hex_sig>`). |
| `X-Request-ID` | Optional caller correlation ID (auto-generated UUID if omitted; echoed in responses & JSON logs). |

### Response Headers (Automatically Attached)
- `X-Request-ID`, `X-API-Version: v1`
- `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: strict-origin-when-cross-origin`, `Permissions-Policy`
- `Strict-Transport-Security` (in production) and `Cache-Control: no-store` (on `/auth/*` and `/admin/*`)
- `X-RateLimit-Limit`, `X-RateLimit-Remaining`, and `Retry-After` (on `429`)

### Standard Error Envelope
Every `4xx` / `5xx` error returns sanitized structured JSON (never stack traces, SQL strings, or secrets):
```json
{
  "error": {
    "code": "RATE_LIMIT_EXCEEDED",
    "message": "Rate limit exceeded (20 requests/minute). Retry after 42s.",
    "request_id": "550e8400-e29b-41d4-a716-446655440000",
    "details": { "bucket": "auth", "retry_after_seconds": 42 }
  }
}
```

### Rate Limits
- **General API bucket**: `120 requests/minute` per IP (`RATE_LIMIT_REQUESTS_PER_MINUTE`)
- **Auth & Privileged Elevation bucket** (`/auth/login`, `/auth/register`, `/auth/password-reset/*`, `/admin/auth/elevate`, `/agency/register`): `20 requests/minute` per IP (`RATE_LIMIT_AUTH_REQUESTS_PER_MINUTE`)
- Health probes (`/health`, `/health/live`, `/health/ready`) are exempt.

---

## 2. Endpoint Catalog by Domain

### 2.1 Health & Platform Diagnostics
| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health` | Public | Service metadata, version, environment, uptime |
| `GET` | `/api/v1/health/live` | Public | Liveness probe (no downstream I/O) |
| `GET` | `/api/v1/health/ready` | Public | Readiness probe (`SELECT 1` DB + Redis `PING` + active adapter modes; `200` or `503`) |
| `GET` | `/api/v1/platform/modules` | Public | Active modular services and adapter modes |
| `GET` | `/api/v1/platform/context` | Bearer | Returns verified tenant & principal context |

### 2.2 Authentication & Account Management
| Method | Endpoint | Auth | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/auth/register` | Public | Email signup + initial tenant & owner role creation |
| `POST` | `/api/v1/auth/login` | Public | Email/password login returning access & refresh tokens |
| `POST` | `/api/v1/auth/refresh` | Public | Rotating refresh token exchange |
| `POST` | `/api/v1/auth/logout` | Bearer | Revoke active session |
| `POST` | `/api/v1/auth/logout-all` | Bearer | Revoke all active sessions for the user |
| `POST` | `/api/v1/auth/verify-email/request` | Bearer | Issue one-time email verification token |
| `POST` | `/api/v1/auth/verify-email/confirm` | Public | Confirm email verification token |
| `POST` | `/api/v1/auth/password-reset/request` | Public | Request time-limited password reset token |
| `POST` | `/api/v1/auth/password-reset/confirm` | Public | Confirm password reset & revoke all sessions |
| `GET` | `/api/v1/auth/oauth/google/start` | Public | Start Google Sign-In OAuth (`openid email profile` ONLY) |
| `POST` | `/api/v1/auth/oauth/google/callback` | Public | Complete Google Sign-In OAuth |
| `GET` | `/api/v1/auth/sessions` | Bearer | List active user sessions |
| `POST` | `/api/v1/auth/switch-tenant` | Bearer | Re-issue session scoped to another authorized tenant |
| `GET` / `PATCH` / `DELETE` | `/api/v1/account` | Bearer | View/update profile or delete & anonymize account |
| `POST` | `/api/v1/account/change-password` | Bearer | Change password and invalidate other sessions |

### 2.3 Multi-Tenant Workspaces, Members, Clients, Locations & RBAC
| Method | Endpoint | Permission | Description |
| :--- | :--- | :--- | :--- |
| `GET` / `POST` | `/api/v1/tenants` | Authenticated | List accessible tenants / create tenant workspace |
| `GET` / `PATCH` | `/api/v1/tenants/current` | `tenant:read` / `tenant:manage` | Read or update active tenant settings |
| `GET` | `/api/v1/tenants/{tenant_id}` | Ownership check | Tenant detail (IDOR protected) |
| `GET` / `POST` | `/api/v1/members` | `members:read` / `members:manage` | List or invite tenant members |
| `PATCH` / `DELETE` | `/api/v1/members/{member_id}` | `members:manage` | Update role/granular permissions or remove member |
| `GET` / `POST` | `/api/v1/clients` | `clients:read` / `clients:manage` | List or create tenant clients |
| `GET` / `PATCH` / `DELETE` | `/api/v1/clients/{client_id}` | `clients:*` | Manage single client (tenant-isolated) |
| `GET` / `POST` | `/api/v1/locations` | `locations:read` / `locations:manage` | List or create locations (enforces subscription location quota -> `402`) |
| `GET` / `PATCH` / `DELETE` | `/api/v1/locations/{location_id}` | `locations:*` | Manage single location (tenant-isolated) |
| `GET` | `/api/v1/roles`, `/api/v1/permissions` | Bearer | Inspect role catalog & caller's effective granular grants |

### 2.4 Google Business Profile Integration (`business.manage`)
| Method | Endpoint | Permission | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/gbp/oauth/start` | `integrations:manage` | Start separate GBP OAuth 2.0 flow with CSRF `state` |
| `POST` | `/api/v1/gbp/oauth/callback` | `integrations:manage` | Exchange code & store encrypted refresh/access tokens |
| `GET` | `/api/v1/gbp/integrations` | `integrations:read` | List tenant GBP integrations (secrets never returned) |
| `POST` | `/api/v1/gbp/integrations/{id}/refresh-token` | `integrations:manage` | Force OAuth access token refresh |
| `POST` | `/api/v1/gbp/integrations/{id}/disconnect` | `integrations:manage` | Revoke & wipe encrypted credentials |
| `GET` | `/api/v1/gbp/integrations/{id}/accounts` | `integrations:read` | List authorized GBP accounts |
| `GET` | `/api/v1/gbp/integrations/{id}/locations` | `integrations:read` | List accessible GBP locations & verification state |
| `POST` | `/api/v1/gbp/integrations/{id}/locations/connect` | `locations:manage` | Bind selected GBP locations to tenant |
| `POST` | `/api/v1/gbp/locations/{id}/sync` | `reviews:sync` | Run initial/incremental paginated review sync |
| `GET` | `/api/v1/gbp/locations/{id}/summary` | `reviews:read` | Location rating & review summary |
| `GET` | `/api/v1/gbp/reviews`, `/{review_id}` | `reviews:read` | Paginated review listing (filterable by `data_origin`) & detail |
| `PUT` | `/api/v1/gbp/reviews/{review_id}/reply` | `responses:publish` | Publish or update approved owner reply via official GBP API |
| `POST` | `/api/v1/gbp/locations/{id}/import-csv` | `reviews:sync` | Development/historical CSV review import (`data_origin=csv_import`) |
| `GET` | `/api/v1/gbp/sync-runs` | `integrations:read` | Inspect sync history, rate-limit retries & failures |

### 2.5 AI Review Intelligence Engine
| Method | Endpoint | Permission | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/intelligence/analyze` | `reviews:analyze` | 6-stage AI classification on ad-hoc payload (strict JSON schema + ethical guardrails) |
| `POST` | `/api/v1/intelligence/reviews/{id}/analyze` | `reviews:analyze` | Analyze stored review with caching, cost limit check & history |
| `GET` | `/api/v1/intelligence/reviews/{id}/history` | `reviews:read` | Retrieve full versioned analysis history for a review |
| `GET` | `/api/v1/intelligence/prompts` | `reviews:read` | List registered prompt versions & Google policy catalog |
| `GET` / `PATCH` | `/api/v1/intelligence/budget` | `tenant:manage` | Read or update monthly AI token & USD cost caps |
| `POST` / `GET` | `/api/v1/intelligence/evaluate`, `/evaluations` | `reviews:analyze` | Run 36-case multilingual quality gate & view historical runs |

### 2.6 Evidence Management & 11-State Reporting Center
| Method | Endpoint | Permission | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/evidence/upload` | `evidence:manage` | Multipart upload (MIME, magic-byte, size & malware checks; S3 AES256 private storage) |
| `POST` | `/api/v1/evidence/records` | `evidence:manage` | Record transaction/appointment references or investigation notes |
| `GET` | `/api/v1/evidence/reviews/{review_id}` | `evidence:read` | List evidence linked to a review |
| `GET` / `PATCH` | `/api/v1/evidence/{id}/history`, `/{id}` | `evidence:*` | View append-only history or update verification status |
| `GET` | `/api/v1/evidence/{id}/download` | `evidence:read` | Tenant-isolated file download (`X-Content-Type-Options: nosniff`) |
| `POST` | `/api/v1/reports/prepare` | `reports:draft` | Generate 11-field AI-prepared policy report draft |
| `GET` / `PATCH` | `/api/v1/reports`, `/{report_id}` | `reports:*` | List/inspect reports or edit draft fields |
| `POST` | `/api/v1/reports/{id}/transition` | `reports:draft` | Validated 11-state workflow transition |
| `POST` | `/api/v1/reports/{id}/approve`, `/reject` | `reports:approve` | Human approval or rejection with audit record |
| `POST` | `/api/v1/reports/{id}/record-submission` | `reports:approve` | Record confirmed manual external submission to Google |
| `POST` | `/api/v1/reports/{id}/record-outcome` | `reports:approve` | Record Google decision (`UNDER_REVIEW`, `REMOVED`, `NOT_REMOVED`, `APPEALED`, `CLOSED`) |
| `GET` | `/api/v1/reports/analytics` | `reports:read` | Reporting funnel & time-to-resolution analytics |

### 2.7 AI Response Studio
| Method | Endpoint | Permission | Description |
| :--- | :--- | :--- | :--- |
| `GET` / `PUT` | `/api/v1/responses/brand-voice` | `responses:read` / `approve` | Configure tenant/location Brand Voice, avoided words & guidelines |
| `POST` | `/api/v1/responses/reviews/{id}/generate` | `responses:draft` | Generate short/medium/detailed replies across tones & languages with privacy scan |
| `POST` | `/api/v1/responses/privacy-check` | `responses:draft` | Live PII/HIPAA/avoided-word privacy scanner |
| `GET` / `PATCH` | `/api/v1/responses`, `/{response_id}` | `responses:*` | List, view, or edit draft reply (re-runs privacy scan) |
| `POST` | `/api/v1/responses/{id}/approve` | `responses:approve` | Human approval (blocks high-risk PII; requires explicit sign-off on sensitive disputes) |
| `POST` | `/api/v1/responses/{id}/publish` | `responses:publish` | Publish approved reply to Google Business Profile API |
| `GET` | `/api/v1/responses/analytics` | `responses:read` | Response rate, response time, unanswered count & sentiment |

### 2.8 Review Analytics, Exports & Agency White-Label
| Method | Endpoint | Permission | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/analytics/dashboard` | `analytics:read` | Full KPIs, complaints, clusters, anomalies & grounded AI insights |
| `GET` | `/api/v1/analytics/agency`, `/agency/clients/{id}` | `clients:read` | Multi-client & multi-location agency comparisons |
| `GET` | `/api/v1/analytics/export?format=csv\|pdf` | `reports:read` | Real CSV & white-labeled native PDF report export |
| `GET`/`POST`/`PATCH`/`DELETE` | `/api/v1/analytics/schedules` | `reports:*` | Manage & trigger scheduled summary deliveries |
| `POST` | `/api/v1/agency/register` | Public | Register a new Marketing Agency tenant |
| `GET` | `/api/v1/agency/branding/public?slug=...` | Public | Public white-label login screen branding |
| `GET` | `/api/v1/agency/workspace`, `/usage` | `tenant:read` | Agency overview & portfolio usage metering |
| `GET` / `POST` | `/api/v1/agency/clients`, `/{id}/locations`, `/{id}/invitations` | `clients:manage` | Client lifecycle, locations & sovereign client invitations |
| `POST` / `PUT` | `/api/v1/agency/invitations/accept`, `/client-access/{id}` | Client Owner | Client-owner sovereignty over Google account grant scopes |
| `GET` / `PUT` | `/api/v1/agency/white-label` | `tenant:manage` | Plan-gated white-label logo, colors, login, email & report branding |

### 2.9 SaaS Billing & Subscriptions
| Method | Endpoint | Auth / Permission | Description |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/billing/plans`, `/providers` | Public / Bearer | Configurable 5-tier plan catalog (`starter`..`enterprise`) & regional payment provider routing |
| `GET` / `POST` | `/api/v1/billing/subscription` | `billing:read` / `manage` | View or create subscription (`extra="forbid"` blocks client `payment_status`) |
| `POST` | `/api/v1/billing/subscription/change-plan`, `/cancel`, `/renew` | `billing:manage` | Upgrade, safe downgrade, cancellation & renewal (idempotent) |
| `GET` / `POST` | `/api/v1/billing/usage`, `/usage/record` | `billing:*` | 7-metric usage metering & `402 Payment Required` quota enforcement |
| `GET` | `/api/v1/billing/invoices` | `billing:read` | Tenant-isolated invoice history |
| `POST` | `/api/v1/billing/webhooks/{provider_name}` | HMAC Signature | Verified payment webhook ingestion with replay deduplication |

### 2.10 Platform Administration & System Monitoring (Privileged)
Requires `X-Admin-Authorization: Bearer <admin_token>` obtained via `POST /api/v1/admin/auth/elevate` with explicit least-privilege scopes (`admin:overview:read`, `admin:users:manage`, `admin:tenants:manage`, `admin:integrations:manage`, `admin:governance:manage`, `admin:support:manage`, `admin:monitoring:read`, `admin:audit:read`). Never exposes raw OAuth credentials or unnecessary customer review bodies.

| Method | Endpoint | Scope | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/api/v1/admin/auth/elevate` | `SUPER_ADMIN` Bearer | Issue short-lived separate admin JWT with scoped claims |
| `GET` | `/api/v1/admin/overview` | `admin:overview:read` | Platform KPIs, revenue, API/AI consumption & spend |
| `GET` / `POST` | `/api/v1/admin/users`, `/{id}/suspend`, `/{id}/reactivate` | `admin:users:manage` | Emergency user suspension (revokes all sessions) & reactivation |
| `GET` / `POST` / `PATCH` | `/api/v1/admin/tenants`, `/agencies`, `/{id}/suspend`, `/{id}/limits` | `admin:tenants:manage` | Tenant/agency oversight, emergency suspend & usage overrides |
| `GET` / `POST` | `/api/v1/admin/integrations`, `/{id}/disconnect` | `admin:integrations:manage` | Integration metadata only (zero token exposure) + emergency credential-wipe disconnect |
| `GET` / `POST` | `/api/v1/admin/prompts`, `/policy-versions` | `admin:governance:manage` | Versioned AI prompts & Google policy rule activation/publishing |
| `GET` / `POST` / `PATCH` | `/api/v1/admin/support/tickets` | `admin:support:manage` | Platform support ticket management |
| `GET` / `POST` / `PATCH` | `/api/v1/admin/monitoring`, `/alerts/evaluate`, `/alerts/{id}` | `admin:monitoring:read` | 10-dimension health telemetry & automated operational alerts |
| `GET` | `/api/v1/admin/audit-logs` | `admin:audit:read` | Immutable platform & privileged admin audit trail |
