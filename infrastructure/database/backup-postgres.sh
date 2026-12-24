#!/usr/bin/env bash
# AI ReviewGuard — Encrypted PostgreSQL Logical Backup Script
# Usage: DATABASE_MIGRATION_URL=... S3_BACKUP_BUCKET=... ./backup-postgres.sh
set -euo pipefail

: "${DATABASE_MIGRATION_URL:?DATABASE_MIGRATION_URL is required (use schema owner / backup role)}"
BACKUP_DIR="${BACKUP_DIR:-/var/backups/reviewguard}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_FILE="${BACKUP_DIR}/reviewguard_${STAMP}.dump"

mkdir -p "${BACKUP_DIR}"
umask 077

# Convert SQLAlchemy asyncpg URL to standard libpq URI if needed
PG_URI="${DATABASE_MIGRATION_URL/postgresql+asyncpg:\/\//postgresql://}"

echo "[$(date -u +%FT%TZ)] Starting compressed custom-format PostgreSQL dump..."
pg_dump \
  --format=custom \
  --compress=9 \
  --no-owner \
  --no-acl \
  --verbose \
  --file="${OUT_FILE}" \
  "${PG_URI}"

sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
echo "[$(date -u +%FT%TZ)] Checksum generated: $(cat "${OUT_FILE}.sha256")"

if [[ -n "${S3_BACKUP_BUCKET:-}" ]]; then
  echo "[$(date -u +%FT%TZ)] Uploading private encrypted backup to s3://${S3_BACKUP_BUCKET}/postgres/..."
  aws s3 cp "${OUT_FILE}" "s3://${S3_BACKUP_BUCKET}/postgres/$(basename "${OUT_FILE}")" \
    --sse AES256 \
    ${S3_ENDPOINT_URL:+--endpoint-url "${S3_ENDPOINT_URL}"}
  aws s3 cp "${OUT_FILE}.sha256" "s3://${S3_BACKUP_BUCKET}/postgres/$(basename "${OUT_FILE}.sha256")" \
    --sse AES256 \
    ${S3_ENDPOINT_URL:+--endpoint-url "${S3_ENDPOINT_URL}"}
fi

find "${BACKUP_DIR}" -type f -name "reviewguard_*.dump*" -mtime +"${RETENTION_DAYS}" -delete
echo "[$(date -u +%FT%TZ)] Backup completed successfully."
