# ADR-0005: Auth.js JWT Integration and Development Adapter Boundary

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
The frontend is deployed on Vercel (Next.js) while the backend FastAPI service is hosted independently. Sessions created in Next.js must authenticate tenant-scoped requests against FastAPI securely without sharing database session tables across the frontend boundary.

## Decision
1. Use **Auth.js (NextAuth v5)** in `apps/web` for session management and IdP federation.
2. Mint short-lived signed JWTs (`apps/web/src/lib/backend-token.ts`) on the Next.js server carrying `sub`, `tenant_id`, `email`, and `role`, verified by FastAPI (`apps/api/app/core/security.py`).
3. Provide an explicitly labeled **Development Auth Adapter** (`AUTH_MODE=dev_adapter`) for local Phase 0 testing when OIDC/SSO credentials are not yet provisioned, enforced as illegal when `APP_ENV=production`.

## Consequences
- **Positive:** Stateless cross-origin authentication between Vercel and the independent backend, clean swap to asymmetric JWKS/OIDC (Auth0/Clerk/Okta/Google Workspace) in Phase 1.
- **Trade-off:** Shared HS256 signing secret must be rotated carefully in early environments until asymmetric RS256/JWKS key distribution is enabled.
