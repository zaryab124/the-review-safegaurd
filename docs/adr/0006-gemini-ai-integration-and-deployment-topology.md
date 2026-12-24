# ADR-0006: Gemini API Integration and Split Deployment Topology

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
AI ReviewGuard uses Google's Gemini API for suspicious review detection and policy violation classification, with the frontend deployed to Vercel and the backend hosted independently.

## Decision
1. Encapsulate Gemini access inside `/services/ai-intelligence` behind an `IntelligenceProvider` protocol using the official `google-genai` SDK with strict Pydantic JSON response schemas.
2. Default local environments without credentials to `DevelopmentIntelligenceAdapter` (`AI_PROVIDER_MODE=dev_adapter`), refusing to execute `GeminiIntelligenceProvider` if `GEMINI_API_KEY` is missing or a placeholder.
3. Deploy `/apps/web` directly on **Vercel** (monorepo root directory `apps/web`, workspace packages transpiled via `next.config.ts`) and deploy `/apps/api` + ARQ worker from `/infrastructure/docker/api.Dockerfile` to any container platform (Cloud Run, Fly.io, Railway, ECS, or Kubernetes) with managed PostgreSQL and Redis.

## Consequences
- **Positive:** Zero vendor lock-in for backend compute, fast global edge delivery for the web UI, and strict separation between deterministic local adapters and real LLM calls.
- **Trade-off:** Requires configuring CORS origins and secure HTTPS service URLs (`NEXT_PUBLIC_API_BASE_URL` and `INTERNAL_API_BASE_URL`) across deployment targets.
