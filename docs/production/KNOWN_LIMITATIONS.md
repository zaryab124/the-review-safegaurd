# AI ReviewGuard — Known Limitations & Engineering Boundaries

**Owner:** IMPACT Enterprise  
**Purpose:** Transparent engineering disclosure of platform boundaries, third-party API constraints, and items requiring staging/production-environment verification prior to public traffic cutover.

---

## 1. Third-Party API & Compliance Constraints

1. **No Customer-Review Deletion API on Google**:
   - Google's official Business Profile Reviews API supports reading reviews and publishing/updating owner replies only. It does **not** expose a programmatic review-deletion endpoint.
   - AI ReviewGuard prepares structured, evidence-backed policy violation drafts for human review and provides instructions/links for manual submission to Google. It does **not** simulate submissions or run unauthorized browser/scraping bots.
2. **Google Business Profile Reviews API (`v1alpha`) & Polling Cadence**:
   - `businessprofilereviews.googleapis.com` is documented as `v1alpha` and does not guarantee real-time review-change webhooks.
   - All GBP API interactions are isolated behind `GoogleReviewsProvider` (`services/review-ingestion`) so upstream schema changes do not ripple across the platform. Synchronization relies on scheduled ARQ polling (default every 15 minutes) with exponential backoff on HTTP `429 Retry-After`.
3. **Google OAuth App Verification Lead Time**:
   - The `https://www.googleapis.com/auth/business.manage` scope requires Google Cloud API access approval and OAuth verification before non-test users can authorize production accounts.
4. **Regional Payment Gateway Availability**:
   - Because Stripe merchant onboarding is unavailable in certain countries, billing is abstracted behind `PaymentProvider` (`StripePaymentProvider` + `RegionalGatewayProvider`). Production deployment in non-Stripe regions requires supplying the regional gateway's API & HMAC webhook credentials.

---

## 2. Verification Environment Constraints (Local Dev Machine)

1. **Live PostgreSQL RLS Execution Test Skipped Locally**:
   - During local Phase 11 verification on Windows, the local Docker Desktop daemon was offline. Accordingly, the 75 automated backend tests executed SQLAlchemy against `sqlite+aiosqlite:///:memory:`, while `apps/api/tests/test_rls_live_postgres.py` (`1 skipped`) was skipped because `RUN_LIVE_DB_TESTS=1` requires a live PostgreSQL 16 server.
   - Static PostgreSQL DDL validation (`alembic upgrade head --sql`, 2,226 lines across migrations `0001 -> 0010`) and `test_migrations_enforce_rls_on_all_tenant_tables` **did** pass, confirming `ENABLE` + `FORCE ROW LEVEL SECURITY` on all tenant tables.
   - **Required Staging Action:** Run `RUN_LIVE_DB_TESTS=1 pytest tests/test_rls_live_postgres.py -v` and `psql "$DATABASE_MIGRATION_URL" -f infrastructure/database/verify-rls.sql` against the live staging Managed PostgreSQL instance before launching to production customers.
2. **AI Evaluation Executed Against Deterministic Dev Adapter**:
   - The 36-case multilingual AI evaluation (`rg-eval-multilingual-v1.1`, `Precision=1.0`, `Recall=1.0`, `FPR=0.0`, `FNR=0.0`) ran against the deterministic heuristic pipeline (`AI_PROVIDER_MODE=dev_adapter`) because no production `GEMINI_API_KEY` is stored in the local repository.
   - **Required Staging Action:** Execute `POST /api/v1/intelligence/evaluate` with live `GEMINI_API_KEY` (`AI_PROVIDER_MODE=production`) in staging to benchmark live Gemini model FP/FN and calibration before enabling automatic `PREPARE_REPORT` recommendations.

---

## 3. Infrastructure & Horizontal Scaling Notes

1. **In-Memory Rate-Limit Store per API Replica**:
   - `RateLimitMiddleware` currently tracks per-IP sliding windows in process memory (`collections.deque`). For single-replica deployments this works out of the box; for multi-replica horizontal autoscaling, place an edge rate limiter (Cloudflare WAF / API Gateway) in front of FastAPI or upgrade the sliding-window store to Redis atomic `INCR`/`ZREMRANGEBYSCORE`.
2. **Optional Production Python Packages (`boto3`, `sentry-sdk`)**:
   - S3 evidence storage (`EVIDENCE_STORAGE_BACKEND=s3`) and Sentry tracing (`SENTRY_DSN`) lazily import `boto3` and `sentry_sdk` so local dev/test environments remain lightweight. Production Docker images must include `boto3` and `sentry-sdk[fastapi]`.
3. **Preview/Demo Dashboard Routes**:
   - Interactive demo preview routes under `/api/v1/dashboard/*-preview` serve clearly labeled demo/sample data for onboarding and UI exploration. In production, customer workspaces should connect to the authenticated, RLS-enforced `/api/v1/*` domain routes, and preview routes should be disabled or restricted if unauthenticated demo previews are not desired.
4. **White-Label Custom Domains**:
   - White-label custom domain fields and validation are implemented in `/api/v1/agency/white-label`; automated DNS/TLS certificate provisioning depends on integrating the hosting provider's Domains API (e.g., Vercel Domains API + Cloudflare Custom Hostnames) during infrastructure setup.
