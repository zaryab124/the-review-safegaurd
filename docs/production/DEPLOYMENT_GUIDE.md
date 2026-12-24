# AI ReviewGuard — Production Deployment Guide

**Owner:** IMPACT Enterprise  
**Architecture:** Decoupled Multi-Tenant SaaS (Next.js 15 on Vercel + FastAPI & ARQ Worker on Independent Hosting + Managed PostgreSQL 16 + Managed Redis 7 + Private S3-Compatible Storage)  
**Target Release:** Production Candidate (`v0.2.0`)

---

## 1. Reference Production Topology

```text
                         HTTPS / TLS 1.3 (HSTS)
  End Users / Agencies ──────────────────────────► Vercel Edge + Next.js 15 (`apps/web`)
                                                      │  Next.js API Proxy / Auth.js v5
                                                      ▼
                         HTTPS / TLS 1.3          FastAPI API Service (`apps/api`, Uvicorn/Gunicorn)
                                                      ├──► Managed PostgreSQL 16 (`reviewguard_app`, NOBYPASSRLS + RLS)
                                                      ├──► Managed Redis 7 (`rediss://` TLS, ARQ queue + DLQ)
                                                      ├──► Private S3-Compatible Bucket (`AES256`, Private ACL)
                                                      ├──► Google Business Profile API (`businessprofilereviews.googleapis.com`)
                                                      ├──► Google Gemini API (`gemini-2.5-flash`)
                                                      └──► Payment Gateway (Stripe or Regional Gateway)
                                                      ▲
                                                  ARQ Async Worker (`arq app.queue.worker.WorkerSettings`)
                                                      └── Scheduled GBP polling, AI analysis, exports, retry + DLQ
```

---

## 2. Step-by-Step Infrastructure Provisioning

### 2.1 Managed PostgreSQL 16 (Neon, Supabase, AWS RDS, or Render Postgres)

1. Provision PostgreSQL 16+ with TLS required (`sslmode=require`), automated daily snapshots, and Point-in-Time Recovery (PITR) enabled (minimum 14–30 day retention).
2. Create **two distinct database roles** (never run the application with a superuser or `BYPASSRLS` role):
   - **`reviewguard_migrator`**: Schema owner used exclusively by `alembic upgrade head` (`DATABASE_MIGRATION_URL`).
   - **`reviewguard_app`**: Runtime application role with `NOBYPASSRLS` and least-privilege `SELECT, INSERT, UPDATE, DELETE` (`DATABASE_URL`).
   - Reference bootstrap SQL: [`infrastructure/database/init/01_init_roles.sql`](../../infrastructure/database/init/01_init_roles.sql).
3. Run all 10 migrations (`0001` through `0010`) from the backend container or pre-deploy release hook:
   ```bash
   cd apps/api
   alembic upgrade head
   ```
4. Verify PostgreSQL Row-Level Security (`ENABLE` + `FORCE ROW LEVEL SECURITY`) and foreign-key indexes on every tenant-owned table:
   ```bash
   psql "$DATABASE_MIGRATION_URL" -f infrastructure/database/verify-rls.sql
   ```
5. Execute the live PostgreSQL cross-tenant RLS test against staging before cutover:
   ```bash
   cd apps/api
   RUN_LIVE_DB_TESTS=1 pytest tests/test_rls_live_postgres.py -v
   ```

### 2.2 Managed Redis 7 (Upstash, Redis Cloud, or AWS ElastiCache)

1. Provision a managed Redis 7 instance with TLS (`rediss://...`), password authentication, and persistence (`AOF` or snapshot) enabled.
2. Configure `REDIS_URL=rediss://:<password>@<host>:<port>/0` for both the FastAPI web service and the ARQ background worker.
3. Monitor `reviewguard:dlq:jobs` (dead-letter queue list) via the Admin Monitoring endpoint (`/api/v1/admin/monitoring`) or Redis metrics.

### 2.3 Private S3-Compatible Object Storage (AWS S3, Cloudflare R2, or DigitalOcean Spaces)

1. Create a **strictly private** bucket (e.g. `reviewguard-evidence-prod`) with:
   - **Block All Public Access**: `ON`
   - **Default Encryption**: SSE-S3 (`AES256`) or KMS
   - **Bucket Versioning**: Enabled (prevents accidental deletion)
   - **IAM Policy**: Scoped to `s3:PutObject`, `s3:GetObject`, `s3:DeleteObject` on `arn:aws:s3:::reviewguard-evidence-prod/*` only.
2. Set `EVIDENCE_STORAGE_BACKEND=s3`, `S3_BUCKET_NAME`, `S3_REGION`, `S3_ENDPOINT_URL` (for R2/Spaces/MinIO), `S3_ACCESS_KEY_ID`, and `S3_SECRET_ACCESS_KEY`.
3. Every object is stored under `<tenant_id>/<review_id>/<uuid>_<sanitized_filename>` with `ACL="private"` and `ServerSideEncryption="AES256"`. Cross-tenant key access raises `PermissionError` in addition to PostgreSQL RLS.

---

## 3. Deploying the Backend (`apps/api` + ARQ Worker)

### Option A — Render / PaaS Blueprint (`infrastructure/deploy/render.yaml`)

The repository ships a ready-to-deploy Blueprint at [`infrastructure/deploy/render.yaml`](../../infrastructure/deploy/render.yaml) defining:
- **`reviewguard-api`** (Web Service): built from `infrastructure/docker/api.Dockerfile`, pre-deploy command `alembic upgrade head`, health check `/api/v1/health/ready`, Uvicorn workers on port `8000`.
- **`reviewguard-worker`** (Background Worker): same Docker image, start command `arq app.queue.worker.WorkerSettings`, handling scheduled GBP polling, async AI analysis, scheduled analytics summaries, exponential backoff retries (`max_tries = 5`), and Redis DLQ archival.

> **Production Python extras:** Ensure `boto3` (for S3 evidence storage) and `sentry-sdk[fastapi]` (for Sentry error monitoring) are installed in your production container build.

### Option B — Self-Hosted Production Docker Compose

Use [`infrastructure/docker/docker-compose.prod.yml`](../../infrastructure/docker/docker-compose.prod.yml), which applies `no-new-privileges:true`, `cap_drop: [ALL]`, non-root container execution, restart policies, and liveness/readiness checks behind a TLS-terminating reverse proxy (Cloudflare / Nginx / Caddy / AWS ALB):

```bash
docker compose -f infrastructure/docker/docker-compose.prod.yml --env-file .env.production up -d --build
```

---

## 4. Deploying the Frontend (`apps/web`) on Vercel

1. Connect the monorepo in **Vercel** (`Project Settings -> General`):
   - **Framework Preset**: Next.js
   - **Root Directory**: `apps/web`
   - **Include source files outside of the Root Directory in the Build Step**: **Enabled** (required for `@reviewguard/ui` and `@reviewguard/shared-types` npm workspaces).
   - **Install Command**: `npm ci --prefix ../..` (configured in [`apps/web/vercel.json`](../../apps/web/vercel.json))
   - **Build Command**: `npm run build`
2. Configure all production frontend environment variables (see [`ENVIRONMENT_VARIABLES.md`](./ENVIRONMENT_VARIABLES.md)), ensuring `AUTH_DEV_ADAPTER_ENABLED=false` and `NEXT_PUBLIC_API_BASE_URL=https://api.<your-domain>/api/v1`.
3. Configure custom domains and TLS:
   - Primary domain: `app.<your-domain>` (automatic Vercel Let's Encrypt HTTPS + HSTS via `next.config.ts` & `vercel.json`).
   - Agency White-Label custom domains: Add verified agency custom domains in Vercel Domains API / Dashboard and map the agency slug in `/agency/white-label`.

---

## 5. Domain, HTTPS, CORS & Security Headers

- Terminate TLS 1.3 at the edge (Vercel for frontend; Render/ALB/Cloudflare for FastAPI).
- Configure `CORS_ORIGINS=https://app.<your-domain>` (plus any approved white-label custom domains). Never use `*` with `allow_credentials=true`.
- FastAPI (`app/core/middleware.py`) automatically sets:
  - `Strict-Transport-Security: max-age=63072000; includeSubDomains; preload` (when `APP_ENV=production`)
  - `X-Content-Type-Options: nosniff`
  - `X-Frame-Options: DENY`
  - `Referrer-Policy: strict-origin-when-cross-origin`
  - `Permissions-Policy: camera=(), microphone=(), geolocation=()`
  - `Cache-Control: no-store` on `/api/v1/auth/*` and `/api/v1/admin/*`
  - `X-Request-ID` correlation header and `X-RateLimit-Limit` / `X-RateLimit-Remaining` headers
- OpenAPI docs (`/api/v1/docs`, `/api/v1/redoc`, `/api/v1/openapi.json`) are **automatically disabled** (`404`) when `APP_ENV=production` and `ENABLE_PRODUCTION_DOCS=false`.

---

## 6. Monitoring, Structured Logging, Alerts & CI/CD

### Error Monitoring & Structured JSON Logs
- Set `LOG_FORMAT=json` and `LOG_LEVEL=INFO` in production so `structlog` emits structured JSON logs with `request_id`, `tenant_id`, `actor_user_id`, `http_method`, `http_path`, `status_code`, and `duration_ms` to stdout for aggregation (Datadog, Grafana Loki, CloudWatch, or Better Stack).
- Set `SENTRY_DSN` and `SENTRY_TRACES_SAMPLE_RATE=0.1` (`send_default_pii=False` enforced in `app/main.py`).

### Operational Alerts
- Platform operational monitoring (`GET /api/v1/admin/monitoring` & `POST /api/v1/admin/alerts/evaluate`) evaluates 10 real-time dimensions: backend health, PostgreSQL latency, Redis health, background job status, Google API errors, Gemini API errors, failed syncs, AI latency (`ADMIN_AI_LATENCY_ALERT_THRESHOLD_MS`), queue/DLQ backlog (`ADMIN_QUEUE_BACKLOG_ALERT_THRESHOLD`), and monthly AI cost (`ADMIN_AI_COST_ALERT_THRESHOLD_USD`).
- Wire external uptime checks (Checkly / Pingdom / Better Stack) to:
  - `GET https://api.<your-domain>/api/v1/health/live` (30s interval)
  - `GET https://api.<your-domain>/api/v1/health/ready` (60s interval, alerts on non-200)
  - `GET https://app.<your-domain>/api/health` (60s interval)

### CI/CD Pipeline (`.github/workflows/ci-cd.yml`)
Every push and pull request runs:
1. **Backend Quality & Security Gate**: Ruff lint, full `pytest -v` suite, Alembic PostgreSQL DDL validation (`0001 -> 0010`), and the 36-case multilingual AI evaluation gate (`gate_passed == True`).
2. **Frontend Quality Gate**: Workspace TypeScript typecheck (`@reviewguard/shared-types`, `@reviewguard/ui`, `@reviewguard/web`) and Next.js production build.
3. **Production Deployment (main branch only)**: Triggers Render backend/worker deploy hooks and Vercel production deployment only after both CI gates pass.
