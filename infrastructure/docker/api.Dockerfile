FROM python:3.12-slim AS base

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /workspace

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Install modular Python domain services and FastAPI backend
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
       /workspace/apps/api

RUN groupadd --system appgroup && useradd --system --gid appgroup appuser \
    && chown -R appuser:appgroup /workspace

USER appuser

WORKDIR /workspace/apps/api

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8000/api/v1/health/live || exit 1

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
