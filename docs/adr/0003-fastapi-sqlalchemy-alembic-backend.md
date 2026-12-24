# ADR-0003: FastAPI, SQLAlchemy 2.0 Async, and Alembic

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
AI ReviewGuard relies heavily on async I/O (PostgreSQL queries, Redis queues, external review platform APIs, and Gemini LLM calls) and requires strict schema typing, versioned OpenAPI documentation, and reproducible schema migrations.

## Decision
- Use **FastAPI** with Pydantic v2 and centralized `/api/v1` routing.
- Use **SQLAlchemy 2.0** async engine with `asyncpg` driver and bounded connection pooling (`pool_size`, `max_overflow`, `pool_pre_ping`, `pool_recycle`).
- Use **Alembic** configured with async migrations (`alembic/env.py`) running under the dedicated `DATABASE_MIGRATION_URL` owner role.
- Use **structlog** for structured JSON/console logging with request ID and tenant context propagation.

## Consequences
- **Positive:** End-to-end async execution, automatic `/api/v1/docs` OpenAPI generation, and version-controlled migrations covering both tables and PostgreSQL RLS policies.
- **Trade-off:** Async SQLAlchemy sessions disallow implicit lazy loading across detached objects, requiring explicit eager loading (`selectinload`/`joinedload`).
