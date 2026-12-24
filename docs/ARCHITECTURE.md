# AI ReviewGuard — System Architecture

**Owner:** IMPACT Enterprise  
**Phase:** Phase 0 — Project Foundation  
**API Version:** `/api/v1`

## 1. Product Vision & System Boundaries

**AI ReviewGuard** is a multi-tenant AI reputation intelligence SaaS platform designed to help agencies, single-location businesses, and multi-location enterprises:
1. Ingest and monitor customer reviews across review platforms.
2. Detect suspicious review patterns and potential platform policy violations using Gemini AI.
3. Assemble verifiable supporting evidence dossiers and prepare legitimate, policy-grounded review reports.
4. Coordinate customer feedback responses and alert teams without cross-tenant data exposure.

## 2. High-Level Topology

```
                        +-------------------------------------+
                        |  Vercel (Edge / Serverless Runtime) |
                        |  Next.js App Router + TypeScript    |
                        |  Tailwind CSS + shadcn/ui + Auth.js |
                        +------------------+------------------+
                                           |
                              HTTPS + Signed Bearer JWT
                                 (tenant_id, sub, role)
                                           |
                                           v
+---------------------------------------------------------------------------------+
|                   Independently Hosted Backend Runtime (Docker)                 |
|                                                                                 |
|   +-------------------------------+       +----------------------------------+  |
|   | FastAPI API (/api/v1)         |       | ARQ Async Background Worker      |  |
|   | - RequestContextMiddleware    |       | - ingest_location_reviews_job    |  |
|   | - Structured Logging (JSON)   |       | - analyze_review_risk_job        |  |
|   | - Standard Error Envelopes    |       | - dispatch_notification_job      |  |
|   | - Tenant RLS Session Factory  |       |                                  |  |
|   +---------------+---------------+       +----------------+-----------------+  |
|                   |                                        |                    |
|        +----------+----------------------------------------+-----------+        |
|        |                 Modular Domain Services (/services)           |        |
|        |  review-ingestion | ai-intelligence | reporting | notifications        |
|        +----------+----------------------------------------+-----------+        |
+-------------------|----------------------------------------|--------------------+
                    |                                        |
                    v                                        v
     +-----------------------------+          +-----------------------------+
     | PostgreSQL 16               |          | Redis 7                     |
     | - UUIDv7 Primary Keys       |          | - ARQ Job Transport         |
     | - Mandatory tenant_id       |          | - Rate Limiting / Caching   |
     | - FORCE Row-Level Security  |          +-----------------------------+
     | - Least-Privilege App Role  |
     +-----------------------------+
                                                       |
                                                       v (Production Mode Only)
                                         +-----------------------------+
                                         | Google Gemini API           |
                                         | (google-genai SDK)          |
                                         +-----------------------------+
```

## 3. Monorepo Layout

| Path | Responsibility | Runtime / Toolchain |
| :--- | :--- | :--- |
| `/apps/web` | Multi-tenant SaaS dashboard, Auth.js v5 session & backend JWT exchange, `/api/health` | Next.js 15, React 19, TypeScript, Tailwind CSS v4, shadcn/ui |
| `/apps/api` | Versioned REST API (`/api/v1`), SQLAlchemy 2.0 ORM, Alembic migrations, ARQ worker | Python 3.11+, FastAPI, Uvicorn, AsyncPG, Redis, structlog |
| `/services/review-ingestion` | Review source adapter interfaces & review normalization pipeline | Python package (`review_ingestion`) |
| `/services/ai-intelligence` | Gemini API structured policy analysis provider & dev heuristic adapter | Python package (`ai_intelligence`) |
| `/services/reporting` | Tenant-scoped evidence dossier and legitimate report drafting engine | Python package (`reporting`) |
| `/services/notifications` | Multi-channel alert dispatcher contracts & local capture adapter | Python package (`notifications`) |
| `/packages/shared-types` | Shared TypeScript API DTOs, tenancy models, error envelopes, and enums | `@reviewguard/shared-types` |
| `/packages/ui` | Shared shadcn/ui accessible primitives (`Button`, `Card`, `Badge`, `Separator`, `cn`) | `@reviewguard/ui` |
| `/infrastructure/docker` | `docker-compose.yml`, production `api.Dockerfile`, and `web.Dockerfile` | Docker & Docker Compose v2 |
| `/infrastructure/database` | Least-privilege role bootstrap (`init-roles.sh`) & RLS audit (`verify-rls.sql`) | PostgreSQL 16 |
| `/docs` | Architecture guide, RLS security model, and ADRs | Markdown |

## 4. Multi-Tenant Domain Model

```
tenants (root isolation boundary, UUIDv7 PK)
 ├── agencies       (tenant_id FK, optional grouping for agency customers)
 ├── businesses     (tenant_id FK, optional agency_id FK)
 │    └── locations (tenant_id FK, business_id FK)
 ├── team_members   (tenant_id FK, user_id FK -> users, optional agency_id/business_id scope, RBAC role)
 └── audit_logs     (tenant_id FK, actor_user_id FK -> users, append-only compliance trail)
```

- Every tenant-owned record carries a non-null `tenant_id` foreign key with a dedicated index.
- Every foreign key column is explicitly indexed to guarantee fast `JOIN`s and `ON DELETE CASCADE` performance.
- Primary keys use RFC 9562 time-ordered **UUIDv7** (`generate_uuidv7()` in both Python and PostgreSQL) to avoid B-tree index fragmentation while remaining globally unique.
- All timestamps use `TIMESTAMPTZ` and all string fields use PostgreSQL `TEXT` with `CHECK` constraints for enums.

See [`SECURITY_AND_RLS.md`](./SECURITY_AND_RLS.md) for the Row-Level Security enforcement design.

## 5. Observability, Versioning & Error Handling

- **API Versioning**: All business and diagnostic endpoints are mounted under `/api/v1` (with `X-API-Version: v1` response header).
- **Request Correlation**: `RequestContextMiddleware` honors incoming `X-Request-ID` or generates a UUIDv4, binds it to `structlog.contextvars` alongside `tenant_id` and `actor_role`, and echoes `X-Request-ID` in every response.
- **Structured Logging**: `structlog` renders human-readable console logs in local development (`LOG_FORMAT=console`) and structured JSON logs in staging/production (`LOG_FORMAT=json`).
- **Standardized Error Envelopes**: Every `AppError`, validation error (`422`), HTTP error (`404`/`401`/`403`), and unexpected `500` error returns a deterministic JSON payload:
  ```json
  {
    "error": {
      "code": "TENANT_CONTEXT_INVALID",
      "message": "Missing required X-Dev-Tenant-ID header.",
      "request_id": "2c8d1f7c-...",
      "status_code": 400,
      "timestamp": "2026-12-24T00:00:00+00:00"
    }
  }
  ```
- **Health Endpoints**:
  - `GET /api/v1/health`: Lightweight service summary and uptime.
  - `GET /api/v1/health/live`: Container liveness probe (never hits external dependencies).
  - `GET /api/v1/health/ready`: Active readiness probe executing `SELECT 1` on PostgreSQL and `PING` on Redis with bounded timeouts, returning `200` only when both are healthy and `503` otherwise, plus transparent adapter status metadata.
  - `GET /api/health` (Next.js): Frontend health probe reporting upstream API reachability.

## 6. Development Adapters Policy

AI ReviewGuard enforces a strict **no fake production integrations** policy:
- When external API credentials are absent during Phase 0 local development, services explicitly run clearly named `*Development*Adapter` implementations (`DevelopmentIntelligenceAdapter`, `DevelopmentReviewIngestionAdapter`, `DevelopmentNotificationAdapter`, and `dev_adapter` auth mode).
- Every adapter response and `/api/v1/health/ready` payload transparently declares `mode: "dev_adapter"`.
- Setting `APP_ENV=production` with `AUTH_MODE=dev_adapter` fails fast at startup via Pydantic settings validation.
- Setting `AI_PROVIDER_MODE=production` without a real `GEMINI_API_KEY` raises an explicit configuration error rather than silently mocking AI output.

## 7. Architecture Decision Records

- [ADR-0001: Modular Monorepo Layout](./adr/0001-modular-monorepo-structure.md)
- [ADR-0002: Shared-Database Multi-Tenancy with PostgreSQL Row-Level Security](./adr/0002-multi-tenancy-and-postgresql-rls.md)
- [ADR-0003: FastAPI, SQLAlchemy 2.0 Async, and Alembic](./adr/0003-fastapi-sqlalchemy-alembic-backend.md)
- [ADR-0004: Redis and ARQ for Async Job Queues](./adr/0004-redis-and-arq-async-queue.md)
- [ADR-0005: Auth.js JWT Integration and Development Adapter Boundary](./adr/0005-authjs-jwt-and-dev-adapters.md)
- [ADR-0006: Gemini API Integration and Split Deployment Topology](./adr/0006-gemini-ai-integration-and-deployment-topology.md)
