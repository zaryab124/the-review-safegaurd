"""Production HTTP Middleware: Correlation IDs, Security Headers, CSRF Origin Guard & Rate Limiting."""
from __future__ import annotations

import math
import time
from collections import defaultdict, deque
from urllib.parse import urlparse
from uuid import uuid4

import structlog
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)

_STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
_AUTH_RATE_LIMIT_PREFIXES = (
    "/api/v1/auth/login",
    "/api/v1/auth/register",
    "/api/v1/auth/password-reset",
    "/api/v1/admin/auth/elevate",
    "/api/v1/agency/register",
)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attaches correlation X-Request-ID, production HTTP security headers, and structured logs."""

    def __init__(self, app, *, is_production: bool = False) -> None:
        super().__init__(app)
        self._is_production = is_production

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        request_id = request.headers.get("X-Request-ID") or str(uuid4())
        request.state.request_id = request_id
        start = time.perf_counter()

        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(
            request_id=request_id,
            http_method=request.method,
            http_path=request.url.path,
        )

        try:
            response = await call_next(request)
        except Exception:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.error("http_request_failed", duration_ms=duration_ms)
            raise

        duration_ms = round((time.perf_counter() - start) * 1000, 2)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-API-Version"] = "v1"
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault(
            "Referrer-Policy", "strict-origin-when-cross-origin"
        )
        response.headers.setdefault(
            "Permissions-Policy", "camera=(), microphone=(), geolocation=(self)"
        )
        if request.url.path.startswith(("/api/v1/auth", "/api/v1/admin")):
            response.headers["Cache-Control"] = "no-store"
        if self._is_production:
            response.headers["Strict-Transport-Security"] = (
                "max-age=63072000; includeSubDomains; preload"
            )

        logger.info(
            "http_request_completed",
            status_code=response.status_code,
            duration_ms=duration_ms,
            client_ip=request.client.host if request.client else None,
        )
        return response


class CsrfOriginMiddleware(BaseHTTPMiddleware):
    """Blocks cross-site cookie-authenticated state-changing requests (CSRF defense-in-depth).

    Bearer-token API calls and HMAC-signed webhooks are inherently CSRF-resistant;
    when a browser Cookie header is present on POST/PUT/PATCH/DELETE without Bearer
    or webhook signatures, the Origin/Referer origin MUST match configured CORS_ORIGINS.
    """

    def __init__(self, app, *, allowed_origins: list[str]) -> None:
        super().__init__(app)
        self._allowed = {o.rstrip("/").lower() for o in allowed_origins}

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        if (
            request.method in _STATE_CHANGING_METHODS
            and request.headers.get("cookie")
            and not request.headers.get("authorization")
            and not request.headers.get("x-admin-authorization")
            and not request.headers.get("x-billing-signature")
            and not request.headers.get("stripe-signature")
        ):
            origin = request.headers.get("origin")
            referer = request.headers.get("referer")
            candidate: str | None = None
            if origin:
                candidate = origin.rstrip("/").lower()
            elif referer:
                parsed = urlparse(referer)
                if parsed.scheme and parsed.netloc:
                    candidate = f"{parsed.scheme}://{parsed.netloc}".lower()

            if candidate is None or candidate not in self._allowed:
                request_id = getattr(request.state, "request_id", str(uuid4()))
                return JSONResponse(
                    status_code=403,
                    content={
                        "error": {
                            "code": "CSRF_ORIGIN_MISMATCH",
                            "message": "Cross-site state-changing cookie request rejected (invalid Origin/Referer).",
                            "request_id": request_id,
                            "details": {},
                        }
                    },
                )
        return await call_next(request)


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Per-IP sliding-window rate limiter with stricter bucket on sensitive auth endpoints."""

    def __init__(self, app, *, settings: Settings) -> None:
        super().__init__(app)
        self._enabled = settings.rate_limit_enabled
        self._default_rpm = settings.rate_limit_requests_per_minute
        self._auth_rpm = settings.rate_limit_auth_requests_per_minute
        self._buckets: dict[str, deque[float]] = defaultdict(deque)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        path = request.url.path
        if (
            not self._enabled
            or request.method == "OPTIONS"
            or path in {"/", "/api/v1/health", "/api/v1/health/live", "/api/v1/health/ready"}
        ):
            return await call_next(request)

        is_auth_sensitive = path.startswith(_AUTH_RATE_LIMIT_PREFIXES)
        limit = self._auth_rpm if is_auth_sensitive else self._default_rpm
        bucket_kind = "auth" if is_auth_sensitive else "api"
        client_ip = (
            request.headers.get("x-forwarded-for", "").split(",")[0].strip()
            or (request.client.host if request.client else "unknown")
        )
        key = f"{bucket_kind}:{client_ip}"
        now = time.monotonic()
        window_start = now - 60.0

        dq = self._buckets[key]
        while dq and dq[0] <= window_start:
            dq.popleft()

        if len(dq) >= limit:
            retry_after = max(1, math.ceil(60.0 - (now - dq[0])))
            request_id = getattr(request.state, "request_id", str(uuid4()))
            return JSONResponse(
                status_code=429,
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(limit),
                    "X-RateLimit-Remaining": "0",
                },
                content={
                    "error": {
                        "code": "RATE_LIMIT_EXCEEDED",
                        "message": f"Rate limit exceeded ({limit} requests/minute). Retry after {retry_after}s.",
                        "request_id": request_id,
                        "details": {"bucket": bucket_kind, "retry_after_seconds": retry_after},
                    }
                },
            )

        dq.append(now)
        remaining = max(0, limit - len(dq))
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(limit)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        return response
