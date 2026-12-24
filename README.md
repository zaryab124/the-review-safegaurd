# AI ReviewGuard

**Owned by IMPACT Enterprise**  
Multi-tenant AI reputation intelligence SaaS platform for identifying suspicious reviews, detecting potential platform policy violations, collecting verifiable supporting evidence, preparing legitimate review reports, and managing customer feedback.

---

## Architecture Overview

```text
/
├── apps/
│   ├── web/                     # Next.js 15 + TypeScript + Tailwind CSS v4 + shadcn/ui + Auth.js v5
│   └── api/                     # FastAPI + SQLAlchemy 2.0 (async) + Alembic + ARQ + structlog
├── services/
│   ├── review-ingestion/        # Review source adapters & ingestion contracts
│   ├── ai-intelligence/         # Gemini API provider + labeled development adapter
│   ├── reporting/               # Evidence dossier & legitimate report builder
│   └── notifications/           # Tenant alert dispatcher contracts & dev adapter
├── packages/
│   ├── shared-types/            # Shared TypeScript DTOs & multi-tenant contracts
│   └── ui/                      # Shared shadcn/ui component primitives
├── infrastructure/
│   ├── docker/                  # docker-compose.yml, api.Dockerfile, web.Dockerfile
│   └── database/                # PostgreSQL role bootstrap (NOBYPASSRLS) & RLS audit SQL
└── docs/
    ├── ARCHITECTURE.md          # Complete system architecture
    ├── SECURITY_AND_RLS.md      # Multi-tenant isolation & PostgreSQL RLS design
    └── adr/                     # Architecture Decision Records (ADR-0001..0006)
```

Read [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) and [`docs/SECURITY_AND_RLS.md`](docs/SECURITY_AND_RLS.md) for detailed architecture and security decisions.

---

## Prerequisites

- **Node.js** `>= 20` and **npm** `>= 10`
- **Python** `>= 3.11`
- **Docker** & **Docker Compose v2** (for PostgreSQL 16, Redis 7, or full containerized stack)

---

## Environment Setup

Never commit `.env` or `.env.local` files or real credentials. Start from the placeholder templates:

```bash
cp .env.example .env
cp apps/api/.env.example apps/api/.env
cp apps/web/.env.example apps/web/.env.local
```

Key adapter flags for Phase 0 local development (all explicitly labeled in `/api/v1/health/ready`):
- `AUTH_MODE=dev_adapter` (forbidden when `APP_ENV=production`)
- `AI_PROVIDER_MODE=dev_adapter` (switch to `production` once `GEMINI_API_KEY` is provisioned)
- `INGESTION_ADAPTER_MODE=dev_adapter`
- `NOTIFICATION_ADAPTER_MODE=dev_adapter`

---

## Option A — Full Local Stack via Docker Compose

Starts PostgreSQL 16 (with least-privilege `reviewguard_app` role), Redis 7, runs the initial Alembic migration (`0001_initial_multitenant`), and launches FastAPI (`:8000`), the ARQ worker, and Next.js (`:3000`):

```bash
docker compose -f infrastructure/docker/docker-compose.yml up -d --build
```

Verify logs and health:

```bash
docker compose -f infrastructure/docker/docker-compose.yml ps
curl http://localhost:8000/api/v1/health
curl http://localhost:8000/api/v1/health/ready
curl http://localhost:3000/api/health
```

Tear down:

```bash
docker compose -f infrastructure/docker/docker-compose.yml down
```

---

## Option B — Hybrid Local Development (Docker Infra + Native App Processes)

### 1. Start PostgreSQL & Redis

```bash
npm run docker:infra
```

### 2. Backend Setup (`apps/api`)

```bash
cd apps/api
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1
# macOS / Linux
source .venv/bin/activate

pip install -e ../../services/review-ingestion \
            -e ../../services/ai-intelligence \
            -e ../../services/reporting \
            -e ../../services/notifications \
            -e ".[dev]"
```

Run database migrations (uses `DATABASE_MIGRATION_URL`):

```bash
alembic upgrade head
```

Start the FastAPI API server:

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

Start the ARQ async worker (in a separate terminal):

```bash
arq app.queue.worker.WorkerSettings
```

### 3. Frontend Setup (`apps/web`)

From the repository root:

```bash
npm install
npm run dev:web
```

Open [http://localhost:3000](http://localhost:3000) to view the AI ReviewGuard operations console, and [http://localhost:8000/api/v1/docs](http://localhost:8000/api/v1/docs) for OpenAPI v1 documentation.

---

## Health & Diagnostic Endpoints

| Endpoint | Service | Purpose |
| :--- | :--- | :--- |
| `GET /api/v1/health` | FastAPI | Service metadata, version, environment, uptime |
| `GET /api/v1/health/live` | FastAPI | Liveness probe (no downstream I/O) |
| `GET /api/v1/health/ready` | FastAPI | Readiness probe: tests PostgreSQL `SELECT 1`, Redis `PING`, and reports active adapter modes (`200` healthy / `503` degraded or unhealthy) |
| `GET /api/v1/platform/modules` | FastAPI | Lists modular `/services/*` capabilities and adapter modes |
| `GET /api/v1/platform/context` | FastAPI | Verifies resolved tenant context via Bearer JWT or `X-Dev-Tenant-ID` |
| `GET /api/health` | Next.js | Frontend runtime health and upstream FastAPI connectivity |

---

## Automated Testing & Verification

### Backend Tests (pytest)

```bash
cd apps/api
pytest -v
```

### Live PostgreSQL RLS Isolation Test (when PostgreSQL is running & migrated)

```bash
cd apps/api
RUN_LIVE_DB_TESTS=1 pytest tests/test_rls_live_postgres.py -v
```

### PostgreSQL RLS & Foreign Key Index SQL Audit

```bash
psql "$DATABASE_MIGRATION_URL" -f infrastructure/database/verify-rls.sql
```

### Frontend Typecheck & Production Build

```bash
npm run typecheck
npm run build:web
```

---

## Deployment Topology & Production Documentation (Phase 11)

- **Frontend (`apps/web`) on Vercel**: Connect repository in Vercel, set Root Directory to `apps/web`, enable Include Source Files Outside Root Directory for npm workspaces (`@reviewguard/ui`, `@reviewguard/shared-types`), and configure `NEXT_PUBLIC_API_BASE_URL`, `AUTH_SECRET`, and `AUTH_JWT_SECRET` (see [`apps/web/vercel.json`](apps/web/vercel.json)).
- **Backend (`apps/api` + ARQ Worker) Independently Hosted**: Deploy from [`infrastructure/deploy/render.yaml`](infrastructure/deploy/render.yaml) or [`infrastructure/docker/docker-compose.prod.yml`](infrastructure/docker/docker-compose.prod.yml) using `infrastructure/docker/api.Dockerfile` with managed PostgreSQL 16 (RLS enabled, separate migrator & app roles), managed Redis 7 (`rediss://`), and private S3-compatible object storage (`EVIDENCE_STORAGE_BACKEND=s3`).

### Production Readiness Guides (`docs/production/`)
1. [Deployment Guide](docs/production/DEPLOYMENT_GUIDE.md)
2. [Environment Variable Guide](docs/production/ENVIRONMENT_VARIABLES.md)
3. [Database Backup & Disaster Recovery Guide](docs/production/DATABASE_BACKUP_AND_RECOVERY.md)
4. [REST API Documentation (`/api/v1`)](docs/production/API_DOCUMENTATION.md)
5. [Google OAuth & Business Profile Setup Guide](docs/production/GOOGLE_OAUTH_SETUP_GUIDE.md)
6. [Production Launch Checklist (Go / No-Go)](docs/production/PRODUCTION_CHECKLIST.md)
7. [Known Limitations & Engineering Boundaries](docs/production/KNOWN_LIMITATIONS.md)
8. [Production Readiness Test Results](docs/production/TEST_RESULTS.md)
