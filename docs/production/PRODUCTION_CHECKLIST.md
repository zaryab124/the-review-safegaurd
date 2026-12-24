# AI ReviewGuard — Production Launch Checklist (Go / No-Go Gate)

**Owner:** IMPACT Enterprise  
**Rule:** Do **not** cut over live production traffic if any item under **Section 1 (Security & Tenant Isolation)** fails.

---

## 1. Critical Security & Tenant Isolation Gates (BLOCKING)

- [x] Cross-tenant IDOR, RBAC role-escalation, and header-spoofing tests passing (`test_phase2_auth_and_security.py`, `test_phase8_agency_and_whitelabel.py`, `test_phase9_billing_and_subscriptions.py`)
- [x] Separate privileged Platform Admin JWT (`ADMIN_JWT_SECRET`, `aud=ai-reviewguard-admin`) & least-privilege scopes verified with zero OAuth token leakage (`test_phase10_admin_and_monitoring.py`)
- [x] CSRF cross-origin cookie guard (`403 CSRF_ORIGIN_MISMATCH`), XSS `javascript:` rejection, SQL injection resilience, HTTP security headers (`HSTS`, `CSP`, `X-Frame-Options: DENY`, `nosniff`), and rate limiting (`429`) verified (`test_phase11_production_readiness.py`)
- [x] Production startup validators reject `AUTH_MODE=dev_adapter`, `BILLING_PROVIDER_MODE=test_gateway`, and placeholder secrets (`AUTH_JWT_SECRET`, `ADMIN_JWT_SECRET`, `CREDENTIALS_ENCRYPTION_KEY`, `BILLING_WEBHOOK_SECRET`)
- [x] OpenAPI Swagger/ReDoc hidden (`404`) when `APP_ENV=production` and `ENABLE_PRODUCTION_DOCS=false`
- [x] Alembic PostgreSQL 16 DDL (`0001 -> 0010`) verified with `ENABLE` + `FORCE ROW LEVEL SECURITY` on every tenant table (`test_tenancy_and_rls.py`)
- [ ] **PRE-CUTOVER STAGING REQUIREMENT:** Run `psql "$DATABASE_MIGRATION_URL" -f infrastructure/database/verify-rls.sql` AND `RUN_LIVE_DB_TESTS=1 pytest tests/test_rls_live_postgres.py -v` against the live staging Managed PostgreSQL instance using the `NOBYPASSRLS` `reviewguard_app` role (skipped locally because local Docker daemon was stopped).

---

## 2. Secrets, Storage & External Providers

- [ ] Provision unique 64-hex production secrets in secret manager: `AUTH_JWT_SECRET`, `ADMIN_JWT_SECRET`, `CREDENTIALS_ENCRYPTION_KEY`, `BILLING_WEBHOOK_SECRET`, and Vercel `AUTH_SECRET`
- [ ] Set `APP_ENV=production`, `LOG_FORMAT=json`, `AUTH_MODE=jwt`, `AUTH_DEV_ADAPTER_ENABLED=false`
- [ ] Configure `EVIDENCE_STORAGE_BACKEND=s3` with private bucket (`Block All Public Access = ON`, SSE `AES256`, versioning enabled) and verify `boto3` installed in API container
- [ ] Provision `GEMINI_API_KEY`, set `AI_PROVIDER_MODE=production`, and verify per-tenant monthly AI cost caps are active
- [ ] Provision separate Google Cloud OAuth clients for Sign-In (`GOOGLE_SIGNIN_*`) and Google Business Profile (`GOOGLE_GBP_*`), complete Google OAuth verification for `business.manage`, and test live OAuth connect + sync + reply publish on a verified test GBP location
- [ ] Configure live payment provider (`BILLING_PROVIDER_MODE=stripe` or `regional_gateway`), register production webhook endpoint (`https://api.<domain>/api/v1/billing/webhooks/<provider>`), and verify HMAC webhook delivery & idempotency

---

## 3. AI Evaluation & Ethical Guardrails

- [x] Expanded 36-case multilingual (`ar/de/en/es/fr/pt`) & 15-industry evaluation dataset (`rg-eval-multilingual-v1.1`) passes quality gate (`Precision=1.0`, `Recall=1.0`, `FPR=0.0`, `FNR=0.0`, `Category Accuracy=1.0`, `ECE=0.1144`, `Brier=0.0156`)
- [x] Short, long narrative, sarcastic 1-star, and ambiguous 3-star reviews verified with zero false positives and zero false negatives
- [ ] **PRE-CUTOVER STAGING REQUIREMENT:** Re-run `POST /api/v1/intelligence/evaluate` with `AI_PROVIDER_MODE=production` (`gemini-2.5-flash`) on staging to verify live LLM calibration & FP/FN rates pass `EvaluationThresholds` before enabling automatic `PREPARE_REPORT` recommendations

---

## 4. Infrastructure, Backups, Monitoring & CI/CD

- [ ] Deploy Managed PostgreSQL 16 (TLS + PITR >= 14 days), Managed Redis 7 (`rediss://` TLS), FastAPI API, ARQ Worker (`retry_jobs=True`, `max_tries=5`, DLQ), and Vercel Next.js frontend
- [ ] Configure daily `backup-postgres.sh` job to encrypted off-site S3 bucket and execute initial staging `restore-postgres.sh` drill
- [ ] Configure `SENTRY_DSN` (`sentry-sdk[fastapi]` installed), JSON log shipping, and external uptime monitors on `/api/v1/health/live`, `/api/v1/health/ready`, and `/api/health`
- [ ] Configure GitHub Actions secrets (`RENDER_API_DEPLOY_HOOK_URL`, `RENDER_WORKER_DEPLOY_HOOK_URL`, `VERCEL_TOKEN`, `VERCEL_ORG_ID`, `VERCEL_PROJECT_ID`) and protect `main` branch with required CI status checks
- [ ] Verify rollback procedure: Vercel instant rollback, Render previous image deploy, and pre-migration PostgreSQL snapshot taken prior to schema upgrades
