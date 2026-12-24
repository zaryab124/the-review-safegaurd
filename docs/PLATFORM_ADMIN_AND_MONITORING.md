# AI ReviewGuard — Phase 10: Platform Administration & System Monitoring

Owned by **IMPACT Enterprise**.

## 1. Administrative Security Architecture

Phase 10 enforces strict defense-in-depth for privileged platform operations in [admin_security.py](file:///d:/reveiwers/apps/api/app/core/admin_security.py):

1. **Separate Privileged Admin Authorization**:
   - Standard tenant JWTs (signed with `AUTH_JWT_SECRET`, `aud=ai-reviewguard-api`) are **rejected** (`HTTP 403 ADMIN_ELEVATION_REQUIRED`) on all `/api/v1/admin/*` routes.
   - `SUPER_ADMIN` operators must complete step-up password re-authentication via `POST /api/v1/admin/auth/elevate` with an explicit audit `reason` and narrow `requested_scopes` to obtain a short-lived (`ADMIN_TOKEN_TTL_MINUTES`, default 30m) privileged JWT signed with a **separate** `ADMIN_JWT_SECRET` and bound to `aud=ai-reviewguard-admin`.
   - Production startup validation (`config.py`) forbids `ADMIN_JWT_SECRET` from being a placeholder or matching `AUTH_JWT_SECRET`.
2. **Least-Privilege Admin Scopes**:
   - Every `/api/v1/admin/*` route enforces explicit `AdminScope` checks (`admin:overview:read`, `admin:users:manage`, `admin:tenants:manage`, `admin:billing:manage`, `admin:integrations:manage`, `admin:prompts:manage`, `admin:policies:manage`, `admin:support:manage`, `admin:monitoring:read`, `admin:audit:read`, `admin:emergency:act`).
   - Missing scopes return `HTTP 403 ADMIN_SCOPE_DENIED` and write an immutable `AuditLog` (`admin.scope_denied`).
3. **Zero Customer OAuth Token Exposure & Data Minimization**:
   - Admin serializers enforce strict metadata allow-lists. `GET /api/v1/admin/integrations` NEVER returns `encrypted_credentials`, `access_token_encrypted`, `refresh_token_encrypted`, `credentials_metadata`, or decrypted tokens (`credentials_redacted: true`).
   - Admin overview, tenant, user, and monitoring responses omit password hashes, raw customer review bodies, and evidence file blobs.
4. **Emergency Account Suspension & Integration Disconnection**:
   - **Emergency User Suspension** (`POST /api/v1/admin/users/{id}/suspend`): Requires `admin:emergency:act` + justification `reason`; disables user and immediately revokes all active `UserSession` records.
   - **Emergency Tenant Suspension** (`POST /api/v1/admin/tenants/{id}/suspend`): Locks workspace (`status='suspended'`), revokes all tenant sessions, and blocks tenant JWT resolution in `security.py`.
   - **Emergency Integration Disconnection** (`POST /api/v1/admin/integrations/{id}/disconnect`): Revokes integration status, wipes all stored encrypted OAuth tokens from PostgreSQL, queues a customer security notification, and logs an immutable audit event.

## 2. Database Schema & RLS (Migration `0010`)

Migration [0010_phase10_platform_admin_and_monitoring.py](file:///d:/reveiwers/apps/api/alembic/versions/0010_phase10_platform_admin_and_monitoring.py) adds:
- `ai_prompt_versions` — versioned Gemini system prompts with atomic activation (archives previous active prompt for the same key).
- `policy_rule_versions` — immutable versioned Google/platform policy catalog snapshots (`draft` -> `published` -> `deprecated`).
- `support_tickets` — tenant-scoped support queue with strict `FORCE ROW LEVEL SECURITY` (`tenant_id` isolation + `SUPER_ADMIN` management).
- `operational_alerts` — automated operational threshold alerts (`open` -> `acknowledged` -> `resolved`) with `SUPER_ADMIN`-only RLS.

## 3. Super-Admin Overview & 10-Dimension Operational Monitoring

- **`GET /api/v1/admin/overview`** surfaces all 11 platform KPIs: total registered users, active tenants, active subscriptions, connected Google accounts, total connected locations, reviews processed, AI analyses completed, reporting cases, platform revenue (MRR & collected), API consumption, and AI costs/tokens.
- **`GET /api/v1/admin/monitoring`** & **`POST /api/v1/admin/alerts/evaluate`** track and alert across all 10 operational dimensions:
  1. Backend health (version, environment, uptime)
  2. Database health (`SELECT 1` latency)
  3. Redis health (`PING` latency)
  4. Background job status (running, succeeded & failed 24h)
  5. Google API errors (429/reauth/failed sync counts)
  6. Gemini API errors (24h failure count & model mode)
  7. Failed synchronizations (metadata-only recent failures)
  8. AI processing latency (avg & P95 vs `ADMIN_AI_LATENCY_ALERT_THRESHOLD_MS`)
  9. Queue backlog (pending syncs + queued notifications vs `ADMIN_QUEUE_BACKLOG_ALERT_THRESHOLD`)
  10. Cost monitoring (24h & 30d AI spend vs `ADMIN_AI_COST_ALERT_THRESHOLD_USD`)

## 4. Super-Admin Portal Routes

- `/admin` — 11-KPI Super-Admin Overview, security posture strip, open alerts, and recent privileged audit events
- `/admin/tenants` — Tenants, Marketing Agencies & Users directory with audited Emergency Suspend/Reactivate controls
- `/admin/integrations` — Token-redacted Google integration health monitor & Emergency Credential Wipe/Disconnect
- `/admin/subscriptions` — MRR analytics & live Platform Admin tier limit configuration (from Phase 9)
- `/admin/governance` — AI Prompt Version Registry & Policy Rule Versioning console
- `/admin/support` — Least-privilege Support Ticket Management queue
- `/admin/usage` — API & Gemini AI consumption breakdown
- `/admin/monitoring` — Live `/api/v1/health` + `/api/v1/health/ready` probes, 10-dimension operational telemetry & interactive Alerts
- `/admin/audit-logs` — Searchable immutable privileged security audit ledger
