# ADR-0004: Redis and ARQ for Async Job Queues

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
Review ingestion, Gemini policy risk analysis, evidence bundling, and notification dispatch must execute asynchronously outside HTTP request lifetimes. The technology stack specifies Redis with Celery or ARQ.

## Decision
Select **ARQ** over Celery as the Redis-backed job queue for Phase 0 and core async pipelines.

## Rationale
- ARQ is built natively on `asyncio` and `redis.asyncio`, reusing the exact same async SQLAlchemy sessions, `httpx` clients, and `google-genai` async calls as FastAPI.
- Eliminates Celery's prefork/eventlet complexity and Windows developer friction.
- Lightweight operational footprint with built-in retries, timeouts, and cron scheduling.

## Consequences
- **Positive:** Single async Python programming model across API and workers, low memory overhead, straightforward unit testing.
- **Trade-off:** If future phases require complex multi-broker DAG routing or polyglot workers, Celery or Temporal can be evaluated without changing the `/services/*` contracts.
