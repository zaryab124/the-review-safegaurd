#!/bin/sh
set -e

if [ "${RUN_MIGRATIONS_ON_STARTUP:-true}" = "true" ]; then
  case "${DATABASE_URL:-}" in
    postgres*|postgresql*)
      echo "[AI ReviewGuard] Running Alembic PostgreSQL migrations..."
      alembic upgrade head
      ;;
  esac
fi

echo "[AI ReviewGuard] Starting FastAPI on port ${PORT:-8000}..."
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
