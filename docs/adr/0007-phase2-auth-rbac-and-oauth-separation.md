# ADR-0007: Phase 2 Authentication, Granular RBAC, OAuth Separation, and 17-Entity RLS Schema

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
Phase 2 requires production-ready authentication (email registration/login, email verification, password reset, Google OAuth sign-in, session management, logout, account deletion), granular permission-based authorization across 7 roles and 5 tenant architectures, credential encryption at rest, and a complete 17-table multi-tenant database protected by PostgreSQL Row-Level Security.

## Decisions
1. **Argon2id + Hybrid JWT & Server-Side Sessions**: Use Argon2id (`argon2-cffi`) for password hashing and pair short-lived JWT access tokens with revocable server-side `user_sessions` (storing SHA-256 refresh token hashes). This guarantees immediate invalidation on logout, password reset, and account deletion while keeping stateless claim inspection fast.
2. **Never Trust Frontend `tenant_id`**: Derive active tenant context exclusively from server-side `user_sessions.active_tenant_id`, verified against active `tenant_members` rows on every request and on `POST /api/v1/auth/switch-tenant`.
3. **Separate Google Sign-In vs Google Business Profile OAuth**: Maintain independent OAuth client configs, scopes (`openid email profile` vs `business.manage`), consent prompts, and DB-tracked `oauth_state` tokens tagged by `oauth_purpose` to eliminate OAuth purpose confusion and avoid over-privileged sign-in consent screens.
4. **Granular Permissions Over Bare Role Checks**: Evaluate effective permissions (`ROLE_DEFAULT_PERMISSIONS[role] | granted - revoked`) on every endpoint via `require_permission(...)` and enforce rank/subset rules to block role and permission escalation.
5. **Encrypted Integration Credentials**: Encrypt `integrations.credentials_encrypted` using versioned Fernet authenticated encryption (`CredentialEncryptor`), never returning secrets in API responses.
6. **17-Entity PostgreSQL Schema with `FORCE RLS`**: Model all 17 entities with UUIDv7 primary keys, explicit indexes on every FK and `tenant_id`, InitPlan-cached RLS helpers (`app_current_tenant_id()`, `app_current_user_id()`, `app_is_super_admin()`), and transaction-scoped `SET LOCAL` binding across both HTTP handlers and ARQ background workers.

## Consequences
- **Positive:** Strong cryptographic posture, instant session revocation, zero cross-tenant IDOR paths, clean separation between user identity and review platform access, and high-throughput Postgres query plans.
- **Trade-off:** Every authenticated request incurs a lightweight indexed primary-key lookup on `user_sessions` + `users` + `tenant_members` (easily cached/optimized with Redis invalidation if scale demands in Phase 4+).
