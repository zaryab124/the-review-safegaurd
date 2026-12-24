# ADR-0002: Shared-Database Multi-Tenancy with PostgreSQL Row-Level Security

- **Status:** Accepted
- **Date:** 2026-12-24
- **Owner:** IMPACT Enterprise

## Context
AI ReviewGuard serves independent businesses, multi-brand agencies, and enterprise accounts. Separate databases per tenant introduce prohibitive operational overhead for early growth, while relying solely on application `WHERE tenant_id = ?` filters risks catastrophic cross-tenant leakage if a single query omits the filter.

## Decision
Use a shared PostgreSQL database with:
1. Mandatory `tenant_id UUID NOT NULL` column and leading index on all tenant-owned tables (`agencies`, `businesses`, `locations`, `team_members`, `audit_logs`).
2. Time-ordered RFC 9562 **UUIDv7** primary keys (`generate_uuidv7()`) to maintain B-tree insert locality.
3. PostgreSQL `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with InitPlan-cached `(SELECT app_current_tenant_id())` predicates in both `USING` and `WITH CHECK`.
4. Dedicated least-privilege `reviewguard_app` (`NOBYPASSRLS`) runtime role distinct from `reviewguard_migrator`.
5. Transaction-scoped `set_config('app.current_tenant_id', :tenant_id, true)` for safe connection pooling.

## Consequences
- **Positive:** Database-enforced deny-by-default tenant isolation, low operational cost, and predictable query plans.
- **Trade-off:** Every tenant-scoped API query and background job must explicitly bind tenant context before touching tenant tables.
