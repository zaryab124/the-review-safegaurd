#!/usr/bin/env bash
# AI ReviewGuard — Verified PostgreSQL Restore & RLS Validation Drill Script
# Usage: TARGET_DATABASE_URL=... ./restore-postgres.sh /path/to/reviewguard_YYYYMMDDTHHMMSSZ.dump
set -euo pipefail

DUMP_FILE="${1:?Usage: $0 <dump-file>}"
: "${TARGET_DATABASE_URL:?TARGET_DATABASE_URL is required (must target isolated restore DB)}"

if [[ -f "${DUMP_FILE}.sha256" ]]; then
  echo "[$(date -u +%FT%TZ)] Verifying SHA-256 checksum..."
  sha256sum -c "${DUMP_FILE}.sha256"
fi

PG_URI="${TARGET_DATABASE_URL/postgresql+asyncpg:\/\//postgresql://}"

echo "[$(date -u +%FT%TZ)] Restoring dump into target database..."
pg_restore \
  --clean \
  --if-exists \
  --no-owner \
  --no-acl \
  --single-transaction \
  --dbname="${PG_URI}" \
  "${DUMP_FILE}"

echo "[$(date -u +%FT%TZ)] Running RLS & index verification audit..."
psql "${PG_URI}" -v ON_ERROR_STOP=1 -f "$(dirname "$0")/verify-rls.sql"
echo "[$(date -u +%FT%TZ)] Restore and RLS verification succeeded."
