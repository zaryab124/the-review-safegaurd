# AI ReviewGuard — Database Backup & Disaster Recovery Guide

**Owner:** IMPACT Enterprise  
**Database Engine:** Managed PostgreSQL 16 (with Row-Level Security across all tenant tables)  
**Scripts Provided:**
- [`infrastructure/database/backup-postgres.sh`](../../infrastructure/database/backup-postgres.sh)
- [`infrastructure/database/restore-postgres.sh`](../../infrastructure/database/restore-postgres.sh)
- [`infrastructure/database/verify-rls.sql`](../../infrastructure/database/verify-rls.sql)

---

## 1. Recovery Objectives (RPO / RTO)

| Tier / Failure Mode | Target RPO | Target RTO | Mechanism |
| :--- | :--- | :--- | :--- |
| Accidental deletion / bad migration | **<= 5 minutes** | **<= 30 minutes** | Managed PostgreSQL Point-in-Time Recovery (PITR / WAL archiving) |
| Full database / region outage | **<= 24 hours** (<= 5 min with cross-region WAL) | **<= 60 minutes** | Encrypted logical `pg_dump` in cross-region S3 bucket + `restore-postgres.sh` |
| Evidence object loss | **Near-zero** | **<= 15 minutes** | S3/R2 bucket versioning + cross-region replication |

---

## 2. Two-Layer Backup Strategy

### Layer 1 — Managed PostgreSQL Continuous PITR & Snapshots (Primary)
Configure on your managed database provider (Neon, Supabase, AWS RDS, or Render Postgres):
- Continuous WAL archiving / PITR enabled with **minimum 14-day retention** (30 days recommended for Enterprise/Agency SLAs).
- Automated encrypted daily snapshots stored in a separate availability zone or region.
- Deletion protection enabled on the primary production instance.

### Layer 2 — Automated Encrypted Off-Site Logical Backups (`backup-postgres.sh`)
Schedule [`infrastructure/database/backup-postgres.sh`](../../infrastructure/database/backup-postgres.sh) daily via GitHub Actions cron, Kubernetes CronJob, or Render Cron Job:

```bash
export DATABASE_BACKUP_URL="postgresql://reviewguard_migrator:<PASS>@<HOST>:5432/reviewguard?sslmode=require"
export BACKUP_S3_BUCKET="reviewguard-db-backups-prod"
export BACKUP_RETENTION_DAYS=30
./infrastructure/database/backup-postgres.sh
```

What `backup-postgres.sh` guarantees:
1. Executes `pg_dump --format=custom --compress=9 --no-owner --no-privileges --lock-wait-timeout=30000` (non-blocking consistent snapshot, safe for live traffic).
2. Generates a SHA-256 checksum sidecar (`.dump.sha256`) and immediately validates archive integrity using `pg_restore --list`.
3. Uploads both `.dump` and `.sha256` to a dedicated **private** S3 bucket with `--sse AES256` server-side encryption (distinct from the application evidence bucket).
4. Prunes local temporary files older than `BACKUP_RETENTION_DAYS` (configure S3 Lifecycle Rules to transition backups >30 days to Glacier/Infrequent Access and expire after 365 days or per compliance retention policy).

---

## 3. Restore & Verification Procedure (`restore-postgres.sh`)

> **Never restore directly over a live production database without taking an emergency pre-restore snapshot first.** Always restore into a clean staging/recovery database, verify RLS & row counts, and then cut over connection strings.

```bash
# 1. Download dump + checksum from private S3 backup bucket
aws s3 cp s3://reviewguard-db-backups-prod/postgres/reviewguard_20261224T020000Z.dump /tmp/
aws s3 cp s3://reviewguard-db-backups-prod/postgres/reviewguard_20261224T020000Z.dump.sha256 /tmp/

# 2. Run automated restore + integrity & RLS verification
export TARGET_DATABASE_URL="postgresql://reviewguard_migrator:<PASS>@<RECOVERY_HOST>:5432/reviewguard?sslmode=require"
./infrastructure/database/restore-postgres.sh /tmp/reviewguard_20261224T020000Z.dump
```

What `restore-postgres.sh` automatically verifies:
1. Validates the SHA-256 checksum against `.dump.sha256` before touching the database.
2. Restores schema, data, indexes, and RLS policies atomically via `pg_restore --single-transaction --clean --if-exists`.
3. Executes [`infrastructure/database/verify-rls.sql`](../../infrastructure/database/verify-rls.sql) to confirm `relrowsecurity = true` and `relforcerowsecurity = true` on every tenant-scoped table.
4. Re-grants least-privilege DML permissions to `reviewguard_app` (verifying `rolbypassrls = false`).

### Post-Restore Smoke Checks (Mandatory Before Traffic Cutover)
1. Confirm Alembic head matches `0010_phase10_platform_admin_and_monitoring`:
   ```bash
   cd apps/api && alembic current
   ```
2. Run the live PostgreSQL RLS isolation test against the restored instance:
   ```bash
   RUN_LIVE_DB_TESTS=1 pytest tests/test_rls_live_postgres.py -v
   ```
3. Verify `/api/v1/health/ready` returns `200 OK` with `database.status == "healthy"`.

---

## 4. Backup Encryption & Access Control Rules

- **Credentials Separation**: Backup automation uses a read-only/migrator credential and an IAM key that has `s3:PutObject` ONLY (no `s3:DeleteObject` permission on the backup prefix, protecting backups from ransomware/compromised app credentials).
- **Restore Drills**: Conduct and log a full staging restore drill **at least once per quarter**, recording restore duration (RTO), checksum verification, and `verify-rls.sql` pass status.
- **Encrypted Integration Tokens**: Because `integrations.credentials_encrypted` is application-encrypted using `CREDENTIALS_ENCRYPTION_KEY`, retain archived versions of `CREDENTIALS_ENCRYPTION_KEY` in your KMS/vault corresponding to `credentials_key_version` so restored historical backups remain decryptable.
