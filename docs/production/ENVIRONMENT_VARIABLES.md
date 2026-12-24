# AI ReviewGuard — Environment Variable Reference Guide

**Owner:** IMPACT Enterprise  
**Security Rule:** Never commit `.env`, `.env.local`, or production secrets to version control. Store all production secrets in your hosting provider's encrypted secret manager (Vercel Environment Variables, Render Secrets, AWS Secrets Manager, or Doppler/Vault).

---

## 1. FastAPI Backend & ARQ Worker (`apps/api`)

### Core Runtime & Networking

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `APP_NAME` | No | `AI ReviewGuard API` | Public | Display name for API health metadata |
| `APP_ENV` | **Yes** | `production` | Public | `development \| test \| staging \| production`. Production activates strict security validators, HSTS, and hides OpenAPI docs. |
| `APP_VERSION` | No | `0.2.0` | Public | Release version reported in health checks and Sentry |
| `API_V1_PREFIX` | No | `/api/v1` | Public | API v1 mount prefix |
| `API_HOST` | No | `0.0.0.0` | Public | Server bind host |
| `API_PORT` | No | `8000` | Public | Server bind port |
| `CORS_ORIGINS` | **Yes** | `https://app.example.com` | Public | Comma-separated allowlist for CORS and `CsrfOriginMiddleware` |
| `LOG_LEVEL` | No | `INFO` | Public | `DEBUG \| INFO \| WARNING \| ERROR \| CRITICAL` |
| `LOG_FORMAT` | **Yes** | `json` | Public | Use `json` in production for structured log ingestion |
| `ENABLE_PRODUCTION_DOCS` | No | `false` | Public | Must remain `false` in production so `/api/v1/docs` & `/openapi.json` return `404` |

### PostgreSQL & Redis

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `DATABASE_URL` | **Yes** | `postgresql+asyncpg://reviewguard_app:<PASS>@<HOST>:5432/reviewguard?ssl=require` | **Secret** | Runtime connection using least-privilege `reviewguard_app` role (`NOBYPASSRLS`) |
| `DATABASE_MIGRATION_URL` | **Yes** | `postgresql+asyncpg://reviewguard_migrator:<PASS>@<HOST>:5432/reviewguard?ssl=require` | **Secret** | Schema-owner connection used exclusively by Alembic migrations |
| `DB_POOL_SIZE` | No | `10` | Internal | SQLAlchemy async pool size (`1..100`) |
| `DB_MAX_OVERFLOW` | No | `20` | Internal | Max burst overflow connections (`0..100`) |
| `DB_POOL_TIMEOUT_SECONDS` | No | `30` | Internal | Connection acquisition timeout |
| `DB_POOL_RECYCLE_SECONDS` | No | `1800` | Internal | Connection recycle age for managed Postgres proxies |
| `DB_ECHO_SQL` | No | `false` | Internal | Keep `false` in production (prevents SQL/PII log bloat) |
| `REDIS_URL` | **Yes** | `rediss://:<PASS>@<HOST>:6379/0` | **Secret** | Managed Redis TLS URL for ARQ worker queues & DLQ |
| `REDIS_HEALTH_TIMEOUT_SECONDS` | No | `2.0` | Internal | Timeout for `/api/v1/health/ready` Redis ping |

### Authentication, Privileged Admin & Encryption

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `AUTH_MODE` | **Yes** | `jwt` | Internal | `dev_adapter` is **rejected at startup** when `APP_ENV=production` |
| `AUTH_JWT_SECRET` | **Yes** | `<random-64-char-hex>` | **Critical Secret** | Min 32 chars; placeholder `CHANGE_ME*` rejected in production. Rotate quarterly. |
| `AUTH_JWT_ALGORITHM` | No | `HS256` | Internal | JWT signing algorithm |
| `AUTH_JWT_ISSUER` | No | `ai-reviewguard` | Internal | Expected JWT `iss` claim |
| `AUTH_JWT_AUDIENCE` | No | `ai-reviewguard-api` | Internal | Expected JWT `aud` claim for user/tenant tokens |
| `ADMIN_JWT_SECRET` | **Yes** | `<distinct-random-64-char-hex>` | **Critical Secret** | **MUST differ** from `AUTH_JWT_SECRET`; signs privileged step-up admin tokens (`aud=ai-reviewguard-admin`) |
| `ADMIN_JWT_AUDIENCE` | No | `ai-reviewguard-admin` | Internal | Audience claim enforced by `admin_security.py` |
| `ADMIN_TOKEN_TTL_MINUTES` | No | `30` | Internal | Short-lived step-up admin elevation window (`5..120` min) |
| `ACCESS_TOKEN_TTL_MINUTES` | No | `15` | Internal | Standard JWT access token TTL |
| `REFRESH_TOKEN_TTL_DAYS` | No | `14` | Internal | Rotating refresh token session lifetime |
| `EMAIL_VERIFICATION_TTL_HOURS` | No | `24` | Internal | Verification link validity |
| `PASSWORD_RESET_TTL_MINUTES` | No | `30` | Internal | One-time password reset token validity |
| `CREDENTIALS_ENCRYPTION_KEY` | **Yes** | `<random-32-byte-secret>` | **Critical Secret** | Encrypts stored OAuth refresh/access tokens at rest (Fernet/AES). Placeholder rejected in prod. |
| `CREDENTIALS_KEY_VERSION` | No | `v1` | Internal | Key rotation identifier stored alongside ciphertext |

### Separate Google OAuth Clients (Strict Purpose Separation)

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `GOOGLE_SIGNIN_MODE` | **Yes** | `production` | Internal | User Identity Sign-In ONLY (`openid email profile`) |
| `GOOGLE_SIGNIN_CLIENT_ID` | **Yes** | `<signin-client-id>.apps.googleusercontent.com` | Internal | Google Cloud OAuth Client #1 (Login) |
| `GOOGLE_SIGNIN_CLIENT_SECRET` | **Yes** | `<signin-client-secret>` | **Secret** | Secret for Client #1 |
| `GOOGLE_SIGNIN_REDIRECT_URI` | **Yes** | `https://app.example.com/auth/google/callback` | Public | Registered callback URL for Client #1 |
| `GOOGLE_GBP_MODE` | **Yes** | `production` | Internal | Business Profile Integration ONLY (`business.manage`) |
| `GOOGLE_GBP_CLIENT_ID` | **Yes** | `<gbp-client-id>.apps.googleusercontent.com` | Internal | Google Cloud OAuth Client #2 (GBP Reviews) |
| `GOOGLE_GBP_CLIENT_SECRET` | **Yes** | `<gbp-client-secret>` | **Secret** | Secret for Client #2 |
| `GOOGLE_GBP_REDIRECT_URI` | **Yes** | `https://app.example.com/dashboard/integrations/google-gbp/callback` | Public | Registered callback URL for Client #2 |

### Gemini AI & Private S3-Compatible Evidence Storage

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `AI_PROVIDER_MODE` | **Yes** | `production` | Internal | Switches from `dev_adapter` to live Google Gemini API |
| `GEMINI_API_KEY` | **Yes** | `<gemini-api-key>` | **Secret** | Google AI Studio / Gemini API key |
| `GEMINI_MODEL` | No | `gemini-2.5-flash` | Internal | Gemini model identifier |
| `INGESTION_ADAPTER_MODE` | **Yes** | `production` | Internal | Controls review ingestion adapter mode |
| `NOTIFICATION_ADAPTER_MODE` | **Yes** | `production` | Internal | Controls notification delivery adapter mode |
| `EVIDENCE_STORAGE_BACKEND` | **Yes** | `s3` | Internal | `local \| s3` — MUST be `s3` for multi-replica production hosting |
| `EVIDENCE_STORAGE_DIR` | Dev only | `./storage/evidence` | Internal | Local fallback path for dev/testing |
| `EVIDENCE_MAX_FILE_SIZE_BYTES` | No | `10485760` (10 MiB) | Internal | Max uploaded evidence file size (`1 KiB..50 MiB`) |
| `S3_ENDPOINT_URL` | R2/Spaces | `https://<acct>.r2.cloudflarestorage.com` | Internal | Leave empty for standard AWS S3; required for R2/Spaces/MinIO |
| `S3_BUCKET_NAME` | **Yes** | `reviewguard-evidence-prod` | Internal | Private bucket name (public access blocked) |
| `S3_REGION` | **Yes** | `us-east-1` (or `auto` for R2) | Internal | Bucket region |
| `S3_ACCESS_KEY_ID` | **Yes** | `<iam-access-key>` | **Secret** | Scoped IAM key for evidence bucket |
| `S3_SECRET_ACCESS_KEY` | **Yes** | `<iam-secret-key>` | **Secret** | Scoped IAM secret |

### SaaS Billing & Payment Gateways

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `BILLING_PROVIDER_MODE` | **Yes** | `stripe` or `regional_gateway` | Internal | `test_gateway` is **rejected at startup** when `APP_ENV=production` |
| `BILLING_DEFAULT_CURRENCY` | No | `USD` | Public | ISO-4217 currency code |
| `BILLING_WEBHOOK_SECRET` | **Yes** | `<random-32-char-secret>` | **Secret** | HMAC-SHA256 verification secret (min 24 chars in prod) |
| `BILLING_WEBHOOK_TOLERANCE_SECONDS` | No | `300` | Internal | Replay timestamp drift window |
| `BILLING_GRACE_PERIOD_DAYS` | No | `7` | Internal | Past-due grace window before feature suspension |
| `STRIPE_SECRET_KEY` | If Stripe | `sk_live_...` | **Critical Secret** | Live Stripe secret key |
| `STRIPE_WEBHOOK_SECRET` | If Stripe | `whsec_...` | **Secret** | Stripe webhook signing secret |
| `REGIONAL_GATEWAY_*` | If Regional | `NAME`, `API_KEY`, `WEBHOOK_SECRET`, `BASE_URL` | **Secret** | Regional payment gateway credentials when Stripe onboarding is unavailable |

### Rate Limiting, Monitoring & Alert Thresholds

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `RATE_LIMIT_ENABLED` | **Yes** | `true` | Internal | Enables sliding-window API & auth rate limiting |
| `RATE_LIMIT_REQUESTS_PER_MINUTE` | No | `120` | Internal | General per-IP RPM cap |
| `RATE_LIMIT_AUTH_REQUESTS_PER_MINUTE` | No | `20` | Internal | Strict per-IP RPM cap on login/register/reset/admin-elevate |
| `SENTRY_DSN` | Recommended | `https://<key>@o0.ingest.sentry.io/0` | Secret | Enables Sentry exception & performance tracing (`send_default_pii=False`) |
| `SENTRY_TRACES_SAMPLE_RATE` | No | `0.1` | Internal | APM trace sampling ratio (`0.0..1.0`) |
| `ADMIN_AI_COST_ALERT_THRESHOLD_USD` | No | `500.0` | Internal | Triggers automated operational alert when platform AI spend exceeds threshold |
| `ADMIN_AI_LATENCY_ALERT_THRESHOLD_MS` | No | `4000` | Internal | Triggers alert when average AI latency exceeds threshold |
| `ADMIN_QUEUE_BACKLOG_ALERT_THRESHOLD` | No | `50` | Internal | Triggers alert when pending/failed queue backlog exceeds threshold |

---

## 2. Next.js Frontend (`apps/web` on Vercel)

| Variable | Required in Prod | Default / Example | Sensitivity | Description |
| :--- | :---: | :--- | :--- | :--- |
| `NEXT_PUBLIC_APP_NAME` | No | `AI ReviewGuard` | Public | Brand name rendered in UI |
| `NEXT_PUBLIC_ORG_NAME` | No | `IMPACT Enterprise` | Public | Parent company attribution |
| `NEXT_PUBLIC_APP_VERSION` | No | `0.2.0` | Public | Displayed in footer/diagnostics |
| `NEXT_PUBLIC_API_BASE_URL` | **Yes** | `https://api.example.com/api/v1` | Public | Browser-reachable FastAPI v1 base URL |
| `INTERNAL_API_BASE_URL` | **Yes** | `https://api.example.com/api/v1` | Internal | Server-to-server proxy URL used by Next.js Route Handlers |
| `AUTH_SECRET` | **Yes** | `<random-64-char-hex>` | **Critical Secret** | NextAuth v5 session cookie encryption key |
| `AUTH_TRUST_HOST` | **Yes** | `true` | Internal | Required behind Vercel/reverse proxy |
| `NEXTAUTH_URL` | **Yes** | `https://app.example.com` | Public | Canonical frontend HTTPS origin |
| `AUTH_JWT_SECRET` | **Yes** | `<matches FastAPI AUTH_JWT_SECRET>` | **Critical Secret** | Shared HS256 signing key for backend API JWT issuance |
| `AUTH_JWT_ISSUER` | No | `ai-reviewguard` | Internal | Matches FastAPI `AUTH_JWT_ISSUER` |
| `AUTH_JWT_AUDIENCE` | No | `ai-reviewguard-api` | Internal | Matches FastAPI `AUTH_JWT_AUDIENCE` |
| `AUTH_DEV_ADAPTER_ENABLED` | **Yes** | `false` | Internal | **MUST be `false`** in production |

---

## 3. Secret Generation & Rotation Quick Reference

```bash
# Generate cryptographically strong 64-hex secrets (Linux/macOS/WSL)
openssl rand -hex 32   # AUTH_JWT_SECRET
openssl rand -hex 32   # ADMIN_JWT_SECRET (must be distinct!)
openssl rand -hex 32   # CREDENTIALS_ENCRYPTION_KEY
openssl rand -hex 32   # BILLING_WEBHOOK_SECRET
openssl rand -hex 32   # AUTH_SECRET (Vercel)
```

- **Rotation Cadence:** Rotate `AUTH_JWT_SECRET`, `ADMIN_JWT_SECRET`, and `BILLING_WEBHOOK_SECRET` every 90 days. When rotating `CREDENTIALS_ENCRYPTION_KEY`, increment `CREDENTIALS_KEY_VERSION` (`v2`) and run a re-encryption migration over `integrations.credentials_encrypted` before retiring `v1`.
