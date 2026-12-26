from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_async_database_url(url: str) -> str:
    """Normalize cloud Postgres URLs (Render/Neon/Supabase/Railway) for SQLAlchemy asyncpg."""
    cleaned = (url or "").strip()
    if not cleaned:
        return cleaned
    if cleaned.startswith("postgres://"):
        cleaned = "postgresql+asyncpg://" + cleaned[len("postgres://") :]
    elif cleaned.startswith("postgresql://"):
        cleaned = "postgresql+asyncpg://" + cleaned[len("postgresql://") :]
    elif cleaned.startswith("postgresql+psycopg://"):
        cleaned = "postgresql+asyncpg://" + cleaned[len("postgresql+psycopg://") :]
    elif cleaned.startswith("postgresql+psycopg2://"):
        cleaned = "postgresql+asyncpg://" + cleaned[len("postgresql+psycopg2://") :]

    if cleaned.startswith("postgresql+asyncpg://") and "?" in cleaned:
        parts = urlsplit(cleaned)
        new_params: list[tuple[str, str]] = []
        has_ssl = False
        for k, v in parse_qsl(parts.query, keep_blank_values=True):
            lk = k.lower()
            if lk == "sslmode":
                if v.lower() in {"require", "verify-ca", "verify-full", "prefer"}:
                    new_params.append(("ssl", "require"))
                    has_ssl = True
            elif lk == "channel_binding":
                continue
            else:
                if lk == "ssl":
                    has_ssl = True
                new_params.append((k, v))
        _ = has_ssl
        cleaned = urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(new_params), parts.fragment)
        )
    return cleaned


class Settings(BaseSettings):
    """Typed, validated configuration for AI ReviewGuard API."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "AI ReviewGuard API"
    organization_name: str = "IMPACT Enterprise"
    app_env: Literal["development", "test", "staging", "production"] = "development"
    app_version: str = "0.2.0"
    api_v1_prefix: str = "/api/v1"

    api_host: str = "0.0.0.0"
    api_port: int = 8000
    cors_origins: str = "http://localhost:3000"

    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["console", "json"] = "console"

    # Database (least-privilege runtime role + migrator role)
    database_url: str = (
        "postgresql+asyncpg://reviewguard_app:CHANGE_ME_APP_PASSWORD@localhost:5432/reviewguard"
    )
    database_migration_url: str = (
        "postgresql+asyncpg://reviewguard_migrator:CHANGE_ME_MIGRATOR_PASSWORD@localhost:5432/reviewguard"
    )
    db_pool_size: int = Field(default=10, ge=1, le=100)
    db_max_overflow: int = Field(default=20, ge=0, le=100)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)
    db_pool_recycle_seconds: int = Field(default=1800, ge=60)
    db_echo_sql: bool = False
    db_health_timeout_seconds: float = Field(default=2.0, gt=0.1, le=30.0)

    # Redis & ARQ
    redis_url: str = "redis://localhost:6379/0"
    redis_health_timeout_seconds: float = Field(default=2.0, gt=0.1, le=30.0)

    # Authentication & Session Security
    auth_mode: Literal["jwt", "dev_adapter"] = "dev_adapter"
    auth_jwt_secret: str = "CHANGE_ME_GENERATE_MIN_32_CHAR_SECRET"
    auth_jwt_algorithm: str = "HS256"
    auth_jwt_issuer: str = "ai-reviewguard"
    auth_jwt_audience: str = "ai-reviewguard-api"
    # Separate Privileged Platform Admin Authorization (Phase 10)
    admin_jwt_secret: str = "CHANGE_ME_GENERATE_SEPARATE_ADMIN_32_CHAR_SECRET"
    admin_jwt_audience: str = "ai-reviewguard-admin"
    admin_token_ttl_minutes: int = Field(default=30, ge=5, le=120)
    admin_ai_cost_alert_threshold_usd: float = Field(default=500.0, ge=1.0)
    admin_ai_latency_alert_threshold_ms: int = Field(default=4000, ge=100)
    admin_queue_backlog_alert_threshold: int = Field(default=50, ge=1)
    access_token_ttl_minutes: int = Field(default=15, ge=1, le=120)
    refresh_token_ttl_days: int = Field(default=14, ge=1, le=90)
    email_verification_ttl_hours: int = Field(default=24, ge=1, le=168)
    password_reset_ttl_minutes: int = Field(default=30, ge=5, le=120)

    # Sensitive Integration Credential Encryption at Rest (Fernet/AES key or master secret)
    credentials_encryption_key: str = "CHANGE_ME_GENERATE_32_BYTE_ENCRYPTION_MASTER_KEY"
    credentials_key_version: str = "v1"

    # Separate OAuth Configuration 1: Google Sign-In (Identity / Authentication ONLY)
    # Scopes strictly limited to: openid email profile
    google_signin_mode: Literal["production", "dev_adapter"] = "dev_adapter"
    google_signin_client_id: str = ""
    google_signin_client_secret: str = ""
    google_signin_redirect_uri: str = "http://localhost:3000/auth/google/callback"

    # Separate OAuth Configuration 2: Google Business Profile (Review Integration ONLY)
    # Scopes strictly limited to: https://www.googleapis.com/auth/business.manage
    google_gbp_mode: Literal["production", "dev_adapter"] = "dev_adapter"
    google_gbp_client_id: str = ""
    google_gbp_client_secret: str = ""
    google_gbp_redirect_uri: str = "http://localhost:3000/dashboard/integrations/google-gbp/callback"

    # Official Google Places API (New) — optional API key for lawful public Place lookup
    google_places_api_key: str = ""

    # Gemini AI
    ai_provider_mode: Literal["production", "dev_adapter"] = "dev_adapter"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"

    # Domain adapters & evidence storage (local dev or private S3-compatible object storage)
    ingestion_adapter_mode: Literal["production", "dev_adapter"] = "dev_adapter"
    notification_adapter_mode: Literal["production", "dev_adapter"] = "dev_adapter"
    evidence_storage_backend: Literal["local", "s3"] = "local"
    evidence_storage_dir: str = "./storage/evidence"
    evidence_max_file_size_bytes: int = Field(default=10 * 1024 * 1024, ge=1024, le=50 * 1024 * 1024)
    s3_endpoint_url: str = ""
    s3_bucket_name: str = ""
    s3_region: str = "us-east-1"
    s3_access_key_id: str = ""
    s3_secret_access_key: str = ""

    # API Rate Limiting, Error Monitoring & Production OpenAPI Visibility (Phase 11)
    rate_limit_enabled: bool = True
    rate_limit_requests_per_minute: int = Field(default=120, ge=1, le=10000)
    rate_limit_auth_requests_per_minute: int = Field(default=20, ge=1, le=1000)
    sentry_dsn: str = ""
    sentry_traces_sample_rate: float = Field(default=0.1, ge=0.0, le=1.0)
    enable_production_docs: bool = False

    # SaaS Billing & Provider-Agnostic Payment Gateway (Phase 9)
    billing_provider_mode: Literal["test_gateway", "stripe", "regional_gateway"] = "test_gateway"
    billing_default_currency: str = "USD"
    billing_webhook_secret: str = "CHANGE_ME_GENERATE_BILLING_WEBHOOK_HMAC_SECRET"
    billing_webhook_tolerance_seconds: int = Field(default=300, ge=30, le=3600)
    billing_grace_period_days: int = Field(default=7, ge=1, le=30)
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    regional_gateway_name: str = "regional_pay"
    regional_gateway_api_key: str = ""
    regional_gateway_webhook_secret: str = ""
    regional_gateway_base_url: str = ""

    @field_validator("database_url", "database_migration_url", mode="before")
    @classmethod
    def _normalize_db_urls(cls, value: str) -> str:
        return normalize_async_database_url(str(value)) if value else value

    @model_validator(mode="after")
    def _fallback_migration_url_to_database_url(self) -> "Settings":
        if (
            "CHANGE_ME_MIGRATOR_PASSWORD" in self.database_migration_url
            and "CHANGE_ME_APP_PASSWORD" not in self.database_url
        ):
            self.database_migration_url = self.database_url
        return self

    @field_validator("auth_mode")
    @classmethod
    def forbid_dev_auth_in_production(cls, value: str, info) -> str:
        app_env = info.data.get("app_env")
        if app_env == "production" and value == "dev_adapter":
            raise ValueError("AUTH_MODE=dev_adapter is strictly forbidden in production.")
        return value

    @field_validator("credentials_encryption_key")
    @classmethod
    def forbid_placeholder_encryption_key_in_production(cls, value: str, info) -> str:
        app_env = info.data.get("app_env")
        if app_env == "production" and (not value or value.startswith("CHANGE_ME")):
            raise ValueError(
                "CREDENTIALS_ENCRYPTION_KEY must be set to a strong secret in production."
            )
        return value

    @field_validator("billing_provider_mode")
    @classmethod
    def forbid_test_gateway_in_production(cls, value: str, info) -> str:
        app_env = info.data.get("app_env")
        if app_env == "production" and value == "test_gateway":
            raise ValueError(
                "BILLING_PROVIDER_MODE=test_gateway is forbidden in production."
            )
        return value

    @field_validator("auth_jwt_secret")
    @classmethod
    def forbid_placeholder_jwt_secret_in_production(cls, value: str, info) -> str:
        app_env = info.data.get("app_env")
        if app_env == "production" and (
            not value or value.startswith("CHANGE_ME") or len(value) < 32
        ):
            raise ValueError(
                "AUTH_JWT_SECRET must be a strong secret (>= 32 chars) in production."
            )
        return value

    @field_validator("billing_webhook_secret")
    @classmethod
    def forbid_placeholder_billing_webhook_secret_in_production(
        cls, value: str, info
    ) -> str:
        app_env = info.data.get("app_env")
        if app_env == "production" and (
            not value or value.startswith("CHANGE_ME") or len(value) < 24
        ):
            raise ValueError(
                "BILLING_WEBHOOK_SECRET must be a strong secret (>= 24 chars) in production."
            )
        return value

    @field_validator("admin_jwt_secret")
    @classmethod
    def forbid_shared_or_placeholder_admin_secret_in_production(cls, value: str, info) -> str:
        app_env = info.data.get("app_env")
        auth_secret = info.data.get("auth_jwt_secret")
        if app_env == "production" and (
            not value or value.startswith("CHANGE_ME") or value == auth_secret
        ):
            raise ValueError(
                "ADMIN_JWT_SECRET must be a unique strong secret distinct from AUTH_JWT_SECRET in production."
            )
        return value

    @property
    def cors_origin_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def s3_configured(self) -> bool:
        return bool(
            self.s3_bucket_name
            and self.s3_access_key_id
            and self.s3_secret_access_key
            and not self.s3_access_key_id.startswith("REPLACE_WITH")
        )

    @property
    def gemini_configured(self) -> bool:
        return bool(self.gemini_api_key and not self.gemini_api_key.startswith("REPLACE_WITH"))

    @property
    def google_signin_configured(self) -> bool:
        return bool(
            self.google_signin_client_id
            and self.google_signin_client_secret
            and not self.google_signin_client_id.startswith("REPLACE_WITH")
        )

    @property
    def google_gbp_configured(self) -> bool:
        return bool(
            self.google_gbp_client_id
            and self.google_gbp_client_secret
            and not self.google_gbp_client_id.startswith("REPLACE_WITH")
        )

    @property
    def google_places_configured(self) -> bool:
        return bool(
            self.google_places_api_key
            and not self.google_places_api_key.startswith("REPLACE_WITH")
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
