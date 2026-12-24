# ADR-0001: Modular Monorepo Layout

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
AI ReviewGuard spans a TypeScript Next.js frontend, a Python FastAPI backend, four distinct business domains (review ingestion, AI intelligence, reporting, and notifications), shared TypeScript contracts/UI components, and containerized infrastructure.

## Decision
Adopt a single modular monorepo separated into:
- `/apps` (`web`, `api`) for deployable runtime entrypoints.
- `/services` (`review-ingestion`, `ai-intelligence`, `reporting`, `notifications`) as independently structured Python packages with clean contracts and swappable adapters.
- `/packages` (`shared-types`, `ui`) as npm workspace packages consumed directly by `apps/web`.
- `/infrastructure` (`docker`, `database`) for local compose, production Dockerfiles, and DB role/RLS scripts.
- `/docs` for architecture docs and ADRs.

## Consequences
- **Positive:** Atomic cross-stack changes, clear domain ownership, zero premature microservice network overhead in Phase 0, and clean extraction path if any `/services/*` module needs independent scaling later.
- **Trade-off:** Requires coordinated Python + Node tooling in CI/CD pipelines.
