-- AI ReviewGuard — PostgreSQL Row-Level Security & Index Verification Audit (Phase 2)
-- Run via: psql "$DATABASE_MIGRATION_URL" -f infrastructure/database/verify-rls.sql

-- 1. Confirm RLS + FORCE RLS are active on tenants and every tenant-owned table
SELECT
  c.relname AS table_name,
  c.relrowsecurity AS rls_enabled,
  c.relforcerowsecurity AS force_rls_enabled,
  (
    SELECT count(*)
    FROM pg_policies p
    WHERE p.schemaname = 'public' AND p.tablename = c.relname
  ) AS policy_count
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE n.nspname = 'public'
  AND c.relkind = 'r'
  AND c.relname IN (
    'tenants', 'tenant_members', 'clients', 'locations', 'integrations',
    'reviews', 'review_analysis', 'evidence', 'evidence_events', 'policy_rules', 'reports',
    'report_events', 'responses', 'brand_voice_profiles', 'response_events',
    'subscriptions', 'usage_records',
    'notifications', 'audit_logs', 'sync_runs', 'ai_evaluation_runs',
    'analytics_report_schedules', 'client_invitations', 'client_access_grants',
    'billing_invoices', 'billing_idempotency_keys', 'billing_webhook_events',
    'support_tickets', 'operational_alerts'
  )
ORDER BY c.relname;

-- 2. Confirm runtime application role cannot bypass RLS and is not a superuser
SELECT
  rolname,
  rolsuper,
  rolbypassrls,
  rolcanlogin
FROM pg_roles
WHERE rolname IN ('reviewguard_migrator', 'reviewguard_app')
ORDER BY rolname;

-- 3. Confirm zero unindexed foreign-key columns exist in schema public
SELECT
  c.conrelid::regclass AS table_name,
  a.attname AS unindexed_fk_column
FROM pg_constraint c
JOIN pg_attribute a ON a.attrelid = c.conrelid AND a.attnum = ANY(c.conkey)
WHERE c.contype = 'f'
  AND NOT EXISTS (
    SELECT 1
    FROM pg_index i
    WHERE i.indrelid = c.conrelid
      AND a.attnum = ANY(i.indkey)
  );
