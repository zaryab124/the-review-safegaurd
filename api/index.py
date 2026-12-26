"""Vercel Serverless ASGI entrypoint for the AI ReviewGuard FastAPI backend.

Deploy this repository as a second Vercel project with Root Directory = `.`
and connect a free Neon PostgreSQL database (`https://neon.tech`, no credit card).
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent

# Put apps/api and all modular /services/* packages onto sys.path for Vercel Python runtime
for rel_path in (
    "apps/api",
    "services/review-ingestion",
    "services/ai-intelligence",
    "services/reporting",
    "services/notifications",
):
    candidate = str(ROOT_DIR / rel_path)
    if candidate not in sys.path:
        sys.path.insert(0, candidate)

os.environ.setdefault("AUTO_INIT_DB_TABLES", "true")

from app.main import create_app  # noqa: E402

app = create_app()
