from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import get_logger

logger = get_logger(__name__)


class ErrorBody(BaseModel):
    code: str
    message: str
    request_id: str
    status_code: int
    timestamp: str
    details: Any | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorBody


class AppError(Exception):
    """Base structured domain/application exception."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        details: Any | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class AuthenticationError(AppError):
    def __init__(self, message: str = "Authentication credentials are invalid or missing.") -> None:
        super().__init__(
            code="AUTHENTICATION_REQUIRED",
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
        )


class AuthorizationError(AppError):
    def __init__(self, message: str = "You do not have permission for this tenant resource.") -> None:
        super().__init__(
            code="FORBIDDEN",
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
        )


class TenantContextError(AppError):
    def __init__(self, message: str = "Valid tenant context is required for this operation.") -> None:
        super().__init__(
            code="TENANT_CONTEXT_INVALID",
            message=message,
            status_code=status.HTTP_400_BAD_REQUEST,
        )


class ResourceNotFoundError(AppError):
    def __init__(self, resource: str, identifier: str | None = None) -> None:
        detail = f"{resource} '{identifier}' was not found." if identifier else f"{resource} was not found."
        super().__init__(
            code="RESOURCE_NOT_FOUND",
            message=detail,
            status_code=status.HTTP_404_NOT_FOUND,
        )


class DependencyUnavailableError(AppError):
    def __init__(self, dependency: str, detail: str) -> None:
        super().__init__(
            code="DEPENDENCY_UNAVAILABLE",
            message=f"Required dependency '{dependency}' is currently unavailable.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            details={"dependency": dependency, "reason": detail},
        )


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unknown")


def build_error_response(
    *,
    request: Request,
    code: str,
    message: str,
    status_code: int,
    details: Any | None = None,
) -> JSONResponse:
    req_id = _request_id(request)
    envelope = ErrorEnvelope(
        error=ErrorBody(
            code=code,
            message=message,
            request_id=req_id,
            status_code=status_code,
            timestamp=datetime.now(UTC).isoformat(),
            details=details,
        )
    )
    return JSONResponse(
        status_code=status_code,
        content=envelope.model_dump(exclude_none=True),
        headers={"X-Request-ID": req_id},
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        logger.warning(
            "application_error",
            error_code=exc.code,
            status_code=exc.status_code,
            path=request.url.path,
            message=exc.message,
        )
        return build_error_response(
            request=request,
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(part) for part in err.get("loc", [])),
                "message": err.get("msg", "Invalid input"),
                "type": err.get("type", "validation_error"),
            }
            for err in exc.errors()
        ]
        logger.warning(
            "request_validation_failed",
            path=request.url.path,
            error_count=len(details),
        )
        return build_error_response(
            request=request,
            code="VALIDATION_ERROR",
            message="One or more request parameters failed validation.",
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            details=details,
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == status.HTTP_404_NOT_FOUND else "HTTP_ERROR"
        return build_error_response(
            request=request,
            code=code,
            message=str(exc.detail),
            status_code=exc.status_code,
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "unhandled_server_error",
            path=request.url.path,
            method=request.method,
            exc_info=exc,
        )
        return build_error_response(
            request=request,
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred. Reference request_id for diagnostics.",
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        )
