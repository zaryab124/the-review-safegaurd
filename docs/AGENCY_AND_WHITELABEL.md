# AI ReviewGuard — Phase 8: Agency Management & White-Label System

Owned by **IMPACT Enterprise**.

## 1. Architecture Overview

Phase 8 upgrades AI ReviewGuard into a scalable multi-tenant SaaS platform engineered for marketing agencies and reputation-management firms while preserving **sovereign client ownership** over Google Business Profile accounts and strict cross-agency tenant isolation.

### Tenant & Ownership Hierarchy

```mermaid
flowchart TD
    PA["Platform Admin (SUPER_ADMIN)"]
    AG_A["Agency Tenant A (marketing_agency)"]
    AG_B["Agency Tenant B (marketing_agency)"]
    AO["AGENCY_OWNER (All authorized clients)"]
    AM["AGENCY_MANAGER (Assigned client_scope_ids ONLY)"]
    C1["Client Record 1 (Multi-Location)"]
    C2["Client Record 2 (Multi-Location)"]
    CT1["Sovereign Client Tenant 1 (agency_client)"]
    CO1["Client Owner (BUSINESS_OWNER)"]
    GRANT1["ClientAccessGrant (RLS write-locked to Client Owner)"]

    PA --> AG_A
    PA --> AG_B
    AG_A --> AO
    AG_A --> AM
    AO --> C1
    AO --> C2
    AM -. "Assigned Only" .-> C1
    C1 <--> GRANT1
    CT1 --> CO1
    CO1 == "Grants / Revokes Agency Google Access" ==> GRANT1
```

## 2. Database Schema & PostgreSQL Row-Level Security (Migration `0008`)

Migration `apps/api/alembic/versions/0008_phase8_agency_and_whitelabel.py` adds:

1. **`subscriptions` columns**:
   - `white_label_enabled` (`BOOLEAN`, default `FALSE`) — explicit feature entitlement alongside eligible plans (`agency`, `agency_pro`, `enterprise`).
   - `client_limit` (`INTEGER`, default `1`) — enforces plan caps on managed agency clients (`HTTP 402 CLIENT_LIMIT_REACHED`).
2. **`client_invitations`** (strictly RLS-protected by `tenant_id`):
   - Stores SHA-256 hashed one-time onboarding tokens (`token_hash`), `invited_email`, `invited_role`, `requested_google_scopes`, expiration, and acceptance state.
3. **`client_access_grants`** (dual-policy PostgreSQL RLS):
   - **Read policy (`client_access_grants_read_isolation`)**: Readable by the owning agency (`tenant_id`), the sovereign client tenant (`client_tenant_id`), or `SUPER_ADMIN`.
   - **Write policy (`client_access_grants_write_client_owner_only`)**: Insert/Update/Delete restricted strictly to `client_tenant_id` (or `SUPER_ADMIN`). Even at the PostgreSQL database layer, an agency tenant cannot modify or self-grant permissions to a client's Google Business Profile connection.

## 3. Permission & Isolation Guarantees

| Actor | Agency Clients | Unassigned Agency Clients | Other Agency's Data | Client Google Access Grant |
| :--- | :--- | :--- | :--- | :--- |
| **`AGENCY_OWNER`** | Full CRUD within agency tenant | All agency clients | **404 Not Found** | Read-only; **403 `CLIENT_OWNER_CONSENT_REQUIRED`** on write |
| **`AGENCY_MANAGER`** | Read/Manage assigned `client_scope_ids` | **403 Forbidden** (filtered out of lists & analytics) | **404 Not Found** | Read-only; **403 `CLIENT_OWNER_CONSENT_REQUIRED`** on write |
| **`BUSINESS_OWNER` (Client Owner)** | Controls own sovereign `agency_client` tenant | N/A | **404 Not Found** | **Full control**: grant, narrow, or revoke (`is_revoked=true`) |

### Client Google Account Boundary
- Accepting a client invitation provisions a sovereign `agency_client` tenant for the client owner and defaults high-risk Google permissions to **least privilege**:
  - `allow_publish_google_replies = False`
  - `allow_manage_google_integrations = False`
- Any agency attempt to act on a client's Google account beyond active Client-Owner grants fails with **`HTTP 403 CLIENT_GOOGLE_ACCESS_DENIED`** and records a durable `AuditLog` entry (`agency.client_google_access_denied`).
- Setting `is_revoked = True` immediately zeroes sensitive Google flags and blocks all agency capability checks.

## 4. White-Label System (Subscription-Gated)

Only tenants with an eligible plan (`agency`, `agency_pro`, `enterprise`) or `subscriptions.white_label_enabled = True` may configure white-label branding. Non-eligible tiers (e.g., `starter`) receive **`HTTP 403 WHITE_LABEL_PLAN_REQUIRED`**.

### Supported Surfaces & Validation
- **Logo & Brand Identity**: `brand_name`, `logo_url` (validated strictly to safe `https://` or relative `/` paths; blocks `javascript:` / `data:` XSS vectors), `primary_color_hex`, `secondary_color_hex` (`#RRGGBB`).
- **Login Screen Branding**: Headline, subheadline, accent color, and `hide_powered_by`, served publicly via `GET /api/v1/agency/branding/public?agency_slug=...` or `?domain=...` and rendered live on `/login?agency=<slug>`.
- **Report Branding**: Automatically injected into real UTF-8 CSV and native PDF 1.4 exports (`GET /api/v1/analytics/export?format=pdf|csv`), customizing report headers, prepared-by notices, footers, filename prefixes, and optional removal of IMPACT Enterprise attribution.
- **Email Branding**: Applied to client invitation emails and scheduled analytics summary notifications (`sender_name`, `reply_to_email`, `footer_signature`).
- **Custom Domain**: Strict FQDN validation (blocks `localhost`, IPs, protocols, ports, and cross-tenant hijacking with `HTTP 409 CUSTOM_DOMAIN_IN_USE`), generating a deterministic DNS TXT verification record (`reviewguard-verify=<sha256-prefix>`) for Vercel custom-domain / reverse-proxy deployments without fabricating live TLS status.

## 5. REST API Reference (`/api/v1/agency/*`)

| Method & Path | Auth / Permission | Purpose |
| :--- | :--- | :--- |
| `POST /api/v1/agency/register` | Public | Register `marketing_agency` tenant, `AGENCY_OWNER`, and plan tier |
| `GET /api/v1/agency/branding/public` | Public | Resolve white-label login branding by `agency_slug` or `domain` |
| `GET /api/v1/agency/workspace` | `clients:read` | Agency overview, usage, scoped clients, team & white-label status |
| `GET /api/v1/agency/usage` | `clients:read` | Agency usage monitoring (clients, locations, seats, integrations, AI budget) |
| `GET /api/v1/agency/clients` | `clients:read` | List agency clients (filtered to `client_scope_ids` for `AGENCY_MANAGER`) |
| `POST /api/v1/agency/clients` | `clients:create` | Create managed client within plan `client_limit` |
| `GET /api/v1/agency/clients/{id}` | `clients:read` | Inspect client (404 cross-agency, 403 unassigned manager) |
| `POST /api/v1/agency/clients/{id}/locations` | `locations:create` | Attach multiple locations under a managed client |
| `POST /api/v1/agency/clients/{id}/invitations` | `clients:update` | Dispatch white-labeled client owner/manager invitation |
| `POST /api/v1/agency/invitations/accept` | Public (one-time token) | Provision sovereign `agency_client` tenant & initial `ClientAccessGrant` |
| `GET /api/v1/agency/clients/{id}/access-grant` | `clients:read` | Read client-owner access grant |
| `PUT /api/v1/agency/client-access/{grant_id}` | Sovereign `BUSINESS_OWNER` ONLY | Grant, narrow, or revoke agency Google/data access |
| `POST /api/v1/agency/clients/{id}/google-access-check` | `clients:read` | Assert agency capability against client's active consent grant |
| `PATCH /api/v1/agency/team/{member_id}/assignments` | `members:update_role` | Assign `client_scope_ids` to an agency team member |
| `GET /api/v1/agency/white-label` | `tenants:read` | Fetch white-label config & eligibility |
| `PUT /api/v1/agency/white-label` | `tenants:update` | Update white-label settings (plan-gated) |

## 6. Interactive Preview & UI Routes

- `/agency` — Agency Workspace Overview + **Agency Usage Monitoring** meters & per-client Google consent table
- `/agency/clients` — Client Creation, Multi-Location Management, Client Invitations & Sovereign Google Access Grant Inspector
- `/agency/permissions` — Team Management & Interactive Client-Level Scope Assignments
- `/agency/white-label` — White-Label Studio with Live Login, PDF Report & Email Previews + Real Branded PDF Download
- `/login?agency=apex-reputation-partners` — Live white-labeled agency login screen
