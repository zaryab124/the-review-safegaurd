FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /workspace

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install modular Python domain services and FastAPI backend (+ cloud production extras)
COPY services/review-ingestion /workspace/services/review-ingestion
COPY services/ai-intelligence /workspace/services/ai-intelligence
COPY services/reporting /workspace/services/reporting
COPY services/notifications /workspace/services/notifications
COPY apps/api /workspace/apps/api

RUN pip install --upgrade pip \
    && pip install --no-cache-dir \
       /workspace/services/review-ingestion \
       /workspace/services/ai-intelligence \
       /workspace/services/reporting \
       /workspace/services/notifications \
       /workspace/apps/api \
       "aiosqlite>=0.20.0" \
       "boto3>=1.35.0" \
       "sentry-sdk[fastapi]>=2.19.0" \
       "google-genai>=1.10.0"

RUN sed -i 's/\r$//' /workspace/apps/api/start-cloud.sh \
    && chmod +x /workspace/apps/api/start-cloud.sh \
    && groupadd --system appgroup && useradd --system --gid appgroup appuser \
    && mkdir -p /workspace/apps/api/storage/evidence \
    && chown -R appuser:appgroup /workspace

USER appuser

WORKDIR /workspace/apps/api

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD sh -c 'curl -fsS http://127.0.0.1:${PORT:-8000}/api/v1/health/live || exit 1'

CMD ["/workspace/apps/api/start-cloud.sh"]
