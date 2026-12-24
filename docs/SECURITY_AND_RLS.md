# Multi-Tenant Security, Authentication, RBAC & PostgreSQL Row-Level Security

AI ReviewGuard implements **defense-in-depth** across authentication, granular authorization, encryption at rest, application-layer tenant verification, background jobs, and PostgreSQL Row-Level Security.

---

## 1. Authentication & Session Security

- **Password Hashing**: Passwords are hashed using **Argon2id** (`argon2-cffi`, 64 MiB memory cost, time cost 2, parallelism 2) with constant-time verification (`apps/api/app/core/crypto.py`).
- **Hybrid JWT + Server-Side Revocable Sessions**:
  - Access tokens are short-lived signed JWTs (15 min default) carrying `sub`, `sid`, `tid`, `role`, `is_super_admin`, `iss`, `aud`, and `exp`.
  - Every session is tracked server-side in `user_sessions` with a SHA-256 hash of the refresh token (`refresh_token_hash`).
  - `resolve_authenticated_principal()` validates the JWT **and** verifies in the database that the session is neither revoked nor expired, that the user is active and not deleted, and that `jwt.tid == user_sessions.active_tenant_id`.
  - **Logout** sets `user_sessions.revoked_at = now()`, immediately invalidating both the refresh token and any remaining lifetime on the access token.
  - **Password Reset** consumes a single-use SHA-256 hashed token (`auth_tokens`) and revokes **all** active sessions for the user.
  - **Account Deletion** soft-deletes and anonymizes user PII (`email`, `full_name`, `password_hash = NULL`, `google_signin_sub = NULL`, `is_active = FALSE`, `deleted_at = now()`) and revokes all active sessions immediately.

---

## 2. Strict OAuth Purpose Separation (Google Sign-In vs Google Business Profile)

Google Sign-In and Google Business Profile integration are architected as **completely separate OAuth applications, scopes, state tokens, and consent flows**:

| Dimension | Google Sign-In (`google_signin`) | Google Business Profile (`google_business_profile`) |
| :--- | :--- | :--- |
| **Purpose** | User identity & authentication | Tenant review ingestion & location management |
| **Config Vars** | `GOOGLE_SIGNIN_CLIENT_ID`, `GOOGLE_SIGNIN_CLIENT_SECRET`, `GOOGLE_SIGNIN_REDIRECT_URI` | `GOOGLE_GBP_CLIENT_ID`, `GOOGLE_GBP_CLIENT_SECRET`, `GOOGLE_GBP_REDIRECT_URI` |
| **Scopes** | `openid email profile` ONLY | `https://www.googleapis.com/auth/business.manage` (`access_type=offline&prompt=consent`) |
| **Endpoints** | `/api/v1/auth/oauth/google/start` & `/callback` | `/api/v1/integrations/google-business-profile/oauth/start` & `/callback` |
| **Access Guard** | Public auth entry | Authenticated session + `integrations:manage` permission + verified `tenant_id` |
| **State Guard** | Rejects non-`google_signin` states (`OAUTH_PURPOSE_MISMATCH`) | Rejects non-`google_business_profile` states and cross-tenant states (`403`) |
| **Token Storage** | Links `users.google_signin_sub` only | Encrypted at rest inside `integrations.credentials_encrypted` |

---

## 3. Never Trust Unverified Frontend `tenant_id`

- Unverified headers (e.g., arbitrary `X-Tenant-ID`) or request body `tenant_id` fields are **never** trusted for authorization or tenant scoping on Phase 2 endpoints.
- Active tenant scope is stored server-side on `user_sessions.active_tenant_id` and verified against `tenant_members` (`status = 'active'`) on every request.
- Switching tenants via `POST /api/v1/auth/switch-tenant` verifies an active `tenant_members` record before updating the session and issuing a new token.
- Foreign keys supplied by clients (such as `client_id` when creating a `Location`) are explicitly validated to belong to `principal.tenant_id`, preventing cross-tenant reference injection.
- Direct object lookups (`/clients/{id}`, `/locations/{id}`, `/members/{id}`) always filter by `(id, tenant_id = principal.tenant_id)` in addition to PostgreSQL RLS, returning `404` on cross-tenant IDOR probes.

---

## 4. Granular Permission-Based RBAC & Escalation Prevention

Roles define default permission bundles, while every endpoint enforces explicit `Permission` grants via `require_permission(...)` evaluated as:

`effective_permissions = (ROLE_DEFAULT_PERMISSIONS[role] ∪ granted_permissions) \ revoked_permissions`

| Role | Rank | Intended Scope |
| :--- | :---: | :--- |
| `SUPER_ADMIN` | 100 | IMPACT Enterprise platform administrator (full cross-tenant oversight) |
| `AGENCY_OWNER` | 80 | Agency tenant owner (clients, locations, white-label, billing, members) |
| `BUSINESS_OWNER` | 75 | Business tenant owner (locations, billing, members, approvals) |
| `AGENCY_MANAGER` | 60 | Manages assigned clients, locations, reports, analysts |
| `BUSINESS_MANAGER` | 55 | Operational manager for locations, integrations, approvals |
| `ANALYST` | 35 | Reviews triage, AI analysis, evidence management, report drafting |
| `SUPPORT_AGENT` | 25 | Customer feedback viewing and response drafting |

**Anti-Escalation Rules (`app/core/rbac.py`):**
1. Non-`SUPER_ADMIN` users can never modify their own role or permission grants.
2. Only `SUPER_ADMIN` may assign `SUPER_ADMIN`.
3. A user cannot assign a role with rank `>=` their own role, nor modify members holding rank `>=` their own role.
4. A user cannot grant custom permissions (`granted_permissions`) that they do not themselves hold.
5. Blocked escalation attempts return `403 FORBIDDEN` and append a `rbac.escalation_blocked` (`outcome = 'denied'`) row to `audit_logs`.

---

## 5. Encryption of Sensitive Integration Credentials

- `integrations.credentials_encrypted` stores OAuth refresh/access tokens and API keys encrypted via `CredentialEncryptor` (`apps/api/app/core/crypto.py`) using authenticated symmetric encryption (Fernet AES-CBC + HMAC-SHA256) with a key-version prefix (`v1:<ciphertext>`) for clean future key rotation.
- API serializers expose only `credentials_stored: true/false` and `credentials_key_version`, never ciphertext or plaintext secrets.
- Starting in `APP_ENV=production` with a placeholder `CREDENTIALS_ENCRYPTION_KEY` fails fast via Pydantic config validation.

---

## 6. PostgreSQL Row-Level Security (17-Entity Schema)

All tenant-owned tables (`tenants`, `tenant_members`, `clients`, `locations`, `integrations`, `reviews`, `review_analysis`, `evidence`, `policy_rules`, `reports`, `report_events`, `responses`, `subscriptions`, `usage_records`, `notifications`, `audit_logs`) enforce `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` in migrations `0001` and `0002`:

- **Least-Privilege Runtime Role**: FastAPI & ARQ connect as `reviewguard_app` (`NOSUPERUSER`, `NOBYPASSRLS`) with `SELECT, INSERT, UPDATE, DELETE` on operational tables and append-only `SELECT, INSERT` on `audit_logs` and `report_events`. Migrations run exclusively under `reviewguard_migrator`.
- **Connection Pooling Safety**: `set_rls_tenant_context()` sets `app.current_tenant_id`, `app.current_user_id`, and `app.is_super_admin` using `set_config(..., is_local := true)` so pooled connections automatically clear context on transaction commit/rollback.
- **InitPlan-Cached Predicates**: Every RLS policy wraps helper calls in scalar subqueries (`(SELECT app_current_tenant_id())`, `(SELECT app_is_super_admin())`) and indexes `tenant_id` and every foreign key column.

---

## 7. Background Job Tenant Context Preservation

Every ARQ job (`apps/api/app/queue/worker.py`) validates a mandatory UUID `tenant_id` via `require_valid_job_tenant_id()`, binds `tenant_id` into structured log contextvars, and uses `open_tenant_worker_session()` to apply transaction-scoped `SET LOCAL app.current_tenant_id` before executing any database queries.

---

## 8. Security Verification Commands

```powershell
# Phase 2 integration & security test suite (cross-tenant IDOR, escalation, expiry, deletion, encryption)
cd apps/api
.\.venv\Scripts\pytest.exe -v

# Live PostgreSQL RLS isolation test (with running Postgres 16)
$env:RUN_LIVE_DB_TESTS="1"; .\.venv\Scripts\pytest.exe tests/test_rls_live_postgres.py -v

# PostgreSQL RLS & missing FK index audit
psql "$DATABASE_MIGRATION_URL" -f infrastructure/database/verify-rls.sql
```
