# AI ReviewGuard — REST API v1 Documentation

**Base Prefix:** `/api/v1`  
**Interactive OpenAPI:** `GET /api/v1/docs` and `GET /api/v1/openapi.json`  
**Owner:** IMPACT Enterprise

All endpoints return `X-Request-ID` and `X-API-Version: v1` headers and follow the standardized JSON error envelope:

```json
{
  "error": {
    "code": "FORBIDDEN",
    "message": "Missing required permission(s): clients:create.",
    "request_id": "a7f3c8e2-...",
    "status_code": 403,
    "timestamp": "2026-12-24T01:45:00+00:00"
  }
}
```

---

## 1. Authentication & Sessions (`/api/v1/auth`)

Protected endpoints require `Authorization: Bearer <access_token>`. The backend **never trusts a `tenant_id` header sent by an unverified frontend request**; active tenant scope is resolved strictly from the verified server-side `user_sessions.active_tenant_id` and active `tenant_members` record.

| Method & Path | Auth | Description |
| :--- | :--- | :--- |
| `POST /api/v1/auth/register` | Public | Register with email/password (Argon2id), create initial tenant (`individual_business`, `multi_location_business`, `marketing_agency`), owner membership, starter subscription, email verification token, and session. |
| `POST /api/v1/auth/login` | Public | Authenticate via email/password, verify active non-deleted account & membership, issue JWT access token + rotating refresh token. |
| `POST /api/v1/auth/refresh` | Refresh token | Validate SHA-256 refresh token digest, rotate refresh token atomically, return new access token. Rejects expired or revoked sessions (`401`). |
| `POST /api/v1/auth/logout` | Bearer JWT | Immediately revokes the current `user_sessions` record (`revoked_at = now()`). Subsequent requests using that access token fail with `401`. |
| `POST /api/v1/auth/logout-all` | Bearer JWT | Revokes all active sessions for the authenticated user. |
| `POST /api/v1/auth/verify-email/request` | Bearer JWT | Issues single-use expiring email verification token. |
| `POST /api/v1/auth/verify-email/confirm` | Public (token) | Consumes verification token and sets `email_verified = true`. |
| `POST /api/v1/auth/password-reset/request` | Public | Issues single-use expiring password reset token without leaking account existence in production. |
| `POST /api/v1/auth/password-reset/confirm` | Public (token) | Resets password (Argon2id) and immediately revokes all active sessions for that user. |
| `GET /api/v1/auth/oauth/google/start` | Public | Starts **Google Sign-In OAuth** strictly for identity (`oauth_purpose="google_signin"`, scopes `openid email profile`). |
| `POST /api/v1/auth/oauth/google/callback` | Public (state) | Verifies single-use state and enforces `oauth_purpose == "google_signin"`. Rejects Google Business Profile states (`OAUTH_PURPOSE_MISMATCH`). |
| `GET /api/v1/auth/sessions` | Bearer JWT | Lists sessions for the authenticated user (active & revoked). |
| `POST /api/v1/auth/switch-tenant` | Bearer JWT | Switches `user_sessions.active_tenant_id` **only after confirming active `tenant_members` ownership** in DB (or `SUPER_ADMIN`). Returns a freshly bound access token. |

---

## 2. Tenants (`/api/v1/tenants`)

Supports all five architectures: `individual_business`, `multi_location_business`, `marketing_agency`, `agency_client` (linked via `parent_tenant_id`), and `platform_admin`.

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/tenants` | Authenticated | Lists all tenants where the caller holds active membership (or all tenants for `SUPER_ADMIN`). |
| `POST /api/v1/tenants` | `tenants:create` | Creates a new tenant (including agency-managed child client tenants) and owner membership. Only `SUPER_ADMIN` may create `platform_admin`. |
| `GET /api/v1/tenants/current` | `tenants:read` | Returns active session tenant profile, settings, and white-label config. |
| `PATCH /api/v1/tenants/current` | `tenants:update` | Updates name, settings, or white-label configuration for the active tenant. |
| `GET /api/v1/tenants/{tenant_id}` | Authenticated | Returns tenant details strictly if `tenant_id == session.active_tenant_id` or `SUPER_ADMIN`. Cross-tenant attempts return `403` and write a `denied` audit log. |

---

## 3. Members (`/api/v1/members`)

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/members` | `members:read` | Lists members of the active tenant with resolved effective granular permissions. |
| `POST /api/v1/members` | `members:invite` | Invites/adds a member with role and optional `granted_permissions` / `revoked_permissions`. Enforces strict hierarchy rules against privilege escalation. |
| `PATCH /api/v1/members/{member_id}` | `members:update_role` | Updates role, granular permissions, scopes, or status within the active tenant. Blocks self-elevation, equal/higher role assignment, granting permissions caller lacks, and cross-tenant IDOR (`404`). |
| `DELETE /api/v1/members/{member_id}` | `members:remove` | Removes a member from the active tenant (IDOR-protected). |

---

## 4. Clients (`/api/v1/clients`)

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/clients` | `clients:read` | Lists clients belonging strictly to `principal.tenant_id`. |
| `POST /api/v1/clients` | `clients:create` | Creates a client under the active tenant. |
| `GET /api/v1/clients/{client_id}` | `clients:read` | Retrieves a client strictly scoped by `(id, tenant_id)` — returns `404` for cross-tenant IDs (IDOR protection). |
| `PATCH /api/v1/clients/{client_id}` | `clients:update` | Updates an owned client. |
| `DELETE /api/v1/clients/{client_id}` | `clients:delete` | Deletes an owned client. |

---

## 5. Locations (`/api/v1/locations`)

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/locations` | `locations:read` | Lists locations scoped to `principal.tenant_id`. |
| `POST /api/v1/locations` | `locations:create` | Creates a location. If `client_id` is provided, verifies `client_id` belongs to the SAME tenant (`403` otherwise). |
| `GET /api/v1/locations/{location_id}` | `locations:read` | Retrieves an owned location (`404` for cross-tenant IDOR). |
| `PATCH /api/v1/locations/{location_id}` | `locations:update` | Updates an owned location. |
| `DELETE /api/v1/locations/{location_id}` | `locations:delete` | Deletes an owned location. |

---

## 6. Integrations & Google Business Profile OAuth (`/api/v1/integrations`)

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/integrations` | `integrations:read` | Lists tenant integrations with **masked credentials** (`credentials_stored: true/false`, never raw tokens). |
| `POST /api/v1/integrations` | `integrations:manage` | Stores a tenant integration with `credentials` encrypted at rest via `CredentialEncryptor` (`v1:...`). |
| `GET /api/v1/integrations/google-business-profile/oauth/start` | `integrations:manage` | Initiates **separate Google Business Profile OAuth** (`oauth_purpose="google_business_profile"`, scope `https://www.googleapis.com/auth/business.manage`, `access_type=offline`, `prompt=consent`). |
| `POST /api/v1/integrations/google-business-profile/oauth/callback` | `integrations:manage` | Validates state `oauth_purpose` and `tenant_id` binding, stores encrypted OAuth tokens in `integrations.credentials_encrypted`. |

---

## 7. Roles & Permissions (`/api/v1/roles`, `/api/v1/permissions`)

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/roles` | `roles:read` | Returns all 7 roles (`SUPER_ADMIN`, `AGENCY_OWNER`, `AGENCY_MANAGER`, `BUSINESS_OWNER`, `BUSINESS_MANAGER`, `ANALYST`, `SUPPORT_AGENT`), privilege ranks, and default permissions. |
| `GET /api/v1/permissions` | `permissions:read` | Returns the full granular permission catalog and the caller's effective resolved permissions. |

---

## 8. Account Management (`/api/v1/account`)

| Method & Path | Required Permission | Description |
| :--- | :--- | :--- |
| `GET /api/v1/account` | `account:read` | Returns profile, verification status, Google Sign-In linkage, memberships, and effective permissions. |
| `PATCH /api/v1/account` | `account:update` | Updates `full_name`, `timezone`, or `avatar_url`. |
| `POST /api/v1/account/change-password` | `account:update` | Verifies current Argon2id hash, sets new hash, and revokes all other active sessions. |
| `DELETE /api/v1/account` | `account:delete` | Requires `{"confirm_phrase": "DELETE"}`. Soft-deletes and anonymizes user PII, strips password/OAuth identifiers, and immediately revokes all sessions. |
