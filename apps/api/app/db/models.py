"""SQLAlchemy 2.0 ORM models for AI ReviewGuard (Phase 2 complete 17-entity schema).

Every tenant-owned table carries a mandatory indexed `tenant_id` foreign key
and is protected by PostgreSQL `ENABLE` + `FORCE ROW LEVEL SECURITY` policies
in the Alembic migrations. Every foreign key column is explicitly indexed.
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import (
    Base,
    JSONType,
    TenantOwnedMixin,
    TimestampMixin,
    utcnow,
    uuid_pk_column,
)

# ---------------------------------------------------------------------------
# 1. tenants
# ---------------------------------------------------------------------------


class Tenant(TimestampMixin, Base):
    __tablename__ = "tenants"
    __table_args__ = (
        CheckConstraint(
            "tenant_type IN ("
            "'individual_business', 'multi_location_business', "
            "'marketing_agency', 'agency_client', 'platform_admin', "
            "'business', 'agency', 'enterprise'"
            ")",
            name="tenant_type_valid",
        ),
        CheckConstraint(
            "status IN ('active', 'trial', 'suspended', 'archived')",
            name="status_valid",
        ),
        Index("ix_tenants_status", "status"),
        Index("ix_tenants_parent_tenant_id", "parent_tenant_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    tenant_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="individual_business"
    )
    parent_tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    plan_tier: Mapped[str] = mapped_column(Text, nullable=False, default="starter")
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    white_label_settings: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )

    members: Mapped[list[TenantMember]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan"
    )
    clients: Mapped[list[Client]] = relationship(
        back_populates="tenant",
        foreign_keys="Client.tenant_id",
        cascade="all, delete-orphan",
    )
    locations: Mapped[list[Location]] = relationship(
        back_populates="tenant", cascade="all, delete-orphan"
    )


# ---------------------------------------------------------------------------
# 2. users
# ---------------------------------------------------------------------------


class User(TimestampMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        UniqueConstraint("auth_provider", "auth_subject", name="uq_users_auth_identity"),
        Index("ix_users_is_active", "is_active"),
        Index("ix_users_google_signin_sub", "google_signin_sub"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    email: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    full_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    password_hash: Mapped[str | None] = mapped_column(Text, nullable=True)
    email_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    email_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    is_super_admin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    auth_provider: Mapped[str] = mapped_column(Text, nullable=False, default="email")
    auth_subject: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Dedicated Google Sign-In identity subject (strictly separate from GBP OAuth)
    google_signin_sub: Mapped[str | None] = mapped_column(
        Text, nullable=True, unique=True
    )
    avatar_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(Text, nullable=False, default="UTC")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_login_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    memberships: Mapped[list[TenantMember]] = relationship(
        back_populates="user", foreign_keys="TenantMember.user_id"
    )
    sessions: Mapped[list[UserSession]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


# ---------------------------------------------------------------------------
# Auth Security Support Tables: user_sessions & auth_tokens
# ---------------------------------------------------------------------------


class UserSession(Base):
    __tablename__ = "user_sessions"
    __table_args__ = (
        Index("ix_user_sessions_user_id", "user_id"),
        Index("ix_user_sessions_active_tenant_id", "active_tenant_id"),
        Index("ix_user_sessions_expires_at", "expires_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    active_tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    refresh_token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    auth_method: Mapped[str] = mapped_column(Text, nullable=False, default="password")
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )

    user: Mapped[User] = relationship(back_populates="sessions")


class AuthToken(Base):
    __tablename__ = "auth_tokens"
    __table_args__ = (
        CheckConstraint(
            "token_purpose IN ('email_verification', 'password_reset', 'oauth_state')",
            name="purpose_valid",
        ),
        Index("ix_auth_tokens_user_id", "user_id"),
        Index("ix_auth_tokens_purpose_expires", "token_purpose", "expires_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=True,
    )
    token_purpose: Mapped[str] = mapped_column(Text, nullable=False)
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# 3. tenant_members
# ---------------------------------------------------------------------------


class TenantMember(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "tenant_members"
    __table_args__ = (
        UniqueConstraint("tenant_id", "user_id", name="uq_tenant_members_tenant_user"),
        CheckConstraint(
            "role IN ('SUPER_ADMIN', 'AGENCY_OWNER', 'AGENCY_MANAGER', "
            "'BUSINESS_OWNER', 'BUSINESS_MANAGER', 'ANALYST', 'SUPPORT_AGENT')",
            name="role_valid",
        ),
        CheckConstraint(
            "status IN ('invited', 'active', 'suspended')",
            name="status_valid",
        ),
        Index("ix_tenant_members_tenant_id", "tenant_id"),
        Index("ix_tenant_members_user_id", "user_id"),
        Index("ix_tenant_members_invited_by_user_id", "invited_by_user_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    user_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(Text, nullable=False, default="SUPPORT_AGENT")
    granted_permissions: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    revoked_permissions: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    client_scope_ids: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    location_scope_ids: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    invited_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    joined_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    tenant: Mapped[Tenant] = relationship(back_populates="members")
    user: Mapped[User] = relationship(
        back_populates="memberships", foreign_keys=[user_id]
    )


# ---------------------------------------------------------------------------
# 4. clients (agency-managed clients / brand accounts)
# ---------------------------------------------------------------------------


class Client(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "clients"
    __table_args__ = (
        UniqueConstraint("tenant_id", "slug", name="uq_clients_tenant_slug"),
        CheckConstraint(
            "status IN ('active', 'onboarding', 'inactive', 'archived')",
            name="status_valid",
        ),
        Index("ix_clients_tenant_id", "tenant_id"),
        Index("ix_clients_linked_tenant_id", "linked_tenant_id"),
        Index("ix_clients_account_manager_user_id", "account_manager_user_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    linked_tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    account_manager_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False)
    industry: Mapped[str | None] = mapped_column(Text, nullable=True)
    website_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="active")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )

    tenant: Mapped[Tenant] = relationship(
        back_populates="clients", foreign_keys="Client.tenant_id"
    )
    locations: Mapped[list[Location]] = relationship(back_populates="client")


# ---------------------------------------------------------------------------
# 5. locations
# ---------------------------------------------------------------------------


class Location(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "locations"
    __table_args__ = (
        CheckConstraint(
            "data_origin IN ('google_gbp', 'mock_provider', 'csv_import', 'manual')",
            name="data_origin_valid",
        ),
        Index("ix_locations_tenant_id", "tenant_id"),
        Index("ix_locations_client_id", "client_id"),
        Index("ix_locations_integration_id", "integration_id"),
        Index("ix_locations_tenant_client", "tenant_id", "client_id"),
        Index("ix_locations_external_place_id", "tenant_id", "external_place_id"),
        Index("ix_locations_tenant_google_loc", "tenant_id", "google_location_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    client_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    integration_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("integrations.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    google_account_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_location_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_place_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    platform_profiles: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    address_line1: Mapped[str | None] = mapped_column(Text, nullable=True)
    city: Mapped[str | None] = mapped_column(Text, nullable=True)
    region: Mapped[str | None] = mapped_column(Text, nullable=True)
    postal_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    country_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    timezone: Mapped[str] = mapped_column(Text, nullable=False, default="UTC")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    verification_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="unknown"
    )
    data_origin: Mapped[str] = mapped_column(Text, nullable=False, default="manual")
    review_average_rating: Mapped[Decimal | None] = mapped_column(
        Numeric(3, 2), nullable=True
    )
    review_total_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_incremental_watermark: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    tenant: Mapped[Tenant] = relationship(back_populates="locations")
    client: Mapped[Client | None] = relationship(back_populates="locations")


# ---------------------------------------------------------------------------
# 6. integrations (encrypted sensitive credentials + explicit OAuth purpose)
# ---------------------------------------------------------------------------


class Integration(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "integrations"
    __table_args__ = (
        CheckConstraint(
            "oauth_purpose IN ("
            "'google_business_profile', 'yelp', 'trustpilot', "
            "'facebook', 'slack', 'webhook', 'gemini_ai'"
            ")",
            name="oauth_purpose_valid",
        ),
        CheckConstraint(
            "status IN ('connected', 'disconnected', 'error', 'dev_adapter', "
            "'reauth_required', 'revoked')",
            name="status_valid",
        ),
        CheckConstraint(
            "data_origin IN ('google_gbp', 'mock_provider', 'csv_import', 'manual')",
            name="data_origin_valid",
        ),
        Index("ix_integrations_tenant_id", "tenant_id"),
        Index("ix_integrations_client_id", "client_id"),
        Index("ix_integrations_location_id", "location_id"),
        Index("ix_integrations_tenant_provider", "tenant_id", "provider"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    client_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider: Mapped[str] = mapped_column(Text, nullable=False)
    oauth_purpose: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="dev_adapter")
    data_origin: Mapped[str] = mapped_column(Text, nullable=False, default="mock_provider")
    external_account_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    scopes: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    credentials_encrypted: Mapped[str | None] = mapped_column(Text, nullable=True)
    credentials_key_version: Mapped[str] = mapped_column(Text, nullable=False, default="v1")
    token_expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )


# ---------------------------------------------------------------------------
# 7. reviews
# ---------------------------------------------------------------------------


class Review(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "reviews"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "platform", "external_review_id", name="uq_reviews_external"
        ),
        CheckConstraint("rating >= 1 AND rating <= 5", name="rating_range"),
        CheckConstraint(
            "sentiment IN ('positive', 'neutral', 'negative')",
            name="sentiment_valid",
        ),
        CheckConstraint(
            "data_origin IN ('google_gbp', 'mock_provider', 'csv_import', 'manual')",
            name="data_origin_valid",
        ),
        Index("ix_reviews_tenant_id", "tenant_id"),
        Index("ix_reviews_client_id", "client_id"),
        Index("ix_reviews_location_id", "location_id"),
        Index("ix_reviews_integration_id", "integration_id"),
        Index("ix_reviews_tenant_published", "tenant_id", "published_at"),
        Index("ix_reviews_tenant_status", "tenant_id", "workflow_status"),
        Index("ix_reviews_tenant_origin", "tenant_id", "data_origin"),
        Index(
            "ix_reviews_tenant_google_ids",
            "tenant_id",
            "google_location_id",
            "google_review_id",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    client_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    location_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=False,
    )
    integration_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("integrations.id", ondelete="SET NULL"),
        nullable=True,
    )
    platform: Mapped[str] = mapped_column(Text, nullable=False)
    external_review_id: Mapped[str] = mapped_column(Text, nullable=False)
    google_review_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_location_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewer_profile_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    rating: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    language_code: Mapped[str] = mapped_column(Text, nullable=False, default="en")
    published_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    external_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    owner_reply_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    owner_reply_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reply_moderation_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    data_origin: Mapped[str] = mapped_column(Text, nullable=False, default="google_gbp")
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sentiment: Mapped[str] = mapped_column(Text, nullable=False, default="neutral")
    workflow_status: Mapped[str] = mapped_column(Text, nullable=False, default="new")
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )


# ---------------------------------------------------------------------------
# 8. review_analysis
# ---------------------------------------------------------------------------


class ReviewAnalysis(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "review_analysis"
    __table_args__ = (
        CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')", name="severity_valid"
        ),
        CheckConstraint(
            "sentiment IN ('positive', 'neutral', 'negative', 'mixed')",
            name="sentiment_valid",
        ),
        CheckConstraint(
            "violation_likelihood >= 0 AND violation_likelihood <= 100",
            name="violation_likelihood_range",
        ),
        CheckConstraint(
            "evidence_strength >= 0 AND evidence_strength <= 100",
            name="evidence_strength_range",
        ),
        CheckConstraint(
            "model_confidence >= 0 AND model_confidence <= 100",
            name="model_confidence_range",
        ),
        CheckConstraint(
            "recommended_action IN ('HUMAN_REVIEW', 'REQUEST_MORE_EVIDENCE', 'PREPARE_REPORT', "
            "'RESPOND_TO_REVIEW', 'NO_ACTION', 'ESCALATE_FOR_MANUAL_INVESTIGATION')",
            name="recommended_action_valid",
        ),
        Index("ix_review_analysis_tenant_id", "tenant_id"),
        Index("ix_review_analysis_review_id", "review_id"),
        Index("ix_review_analysis_tenant_category", "tenant_id", "primary_category"),
        Index(
            "ix_review_analysis_cache_lookup",
            "tenant_id",
            "review_id",
            "input_fingerprint",
            "prompt_version",
        ),
        Index(
            "ix_review_analysis_tenant_review_latest",
            "tenant_id",
            "review_id",
            "is_latest",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    review_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    adapter_mode: Mapped[str] = mapped_column(Text, nullable=False, default="dev_adapter")
    prompt_version: Mapped[str] = mapped_column(
        Text, nullable=False, default="rg-intel-v1.1.0"
    )
    policy_catalog_version: Mapped[str] = mapped_column(
        Text, nullable=False, default="google-gbp-policy-2026.1"
    )
    sentiment: Mapped[str] = mapped_column(Text, nullable=False, default="neutral")
    suspicion_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(4, 3), nullable=False)
    violation_likelihood: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    evidence_strength: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_confidence: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    severity: Mapped[str] = mapped_column(Text, nullable=False, default="low")
    primary_category: Mapped[str] = mapped_column(Text, nullable=False)
    secondary_categories: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    recommended_action: Mapped[str] = mapped_column(
        Text, nullable=False, default="HUMAN_REVIEW"
    )
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    signals: Mapped[list[str]] = mapped_column(JSONType, nullable=False, default=list)
    recommended_next_steps: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    policy_references: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    supporting_evidence: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    evidence_provenance: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    missing_evidence: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    stage_outputs: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    input_fingerprint: Mapped[str] = mapped_column(Text, nullable=False, default="")
    prompt_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completion_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    total_tokens: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_cost_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 6), nullable=False, default=Decimal("0.000000")
    )
    is_latest: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    auto_report_gate_passed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    analyzed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )


# ---------------------------------------------------------------------------
# 9. evidence
# ---------------------------------------------------------------------------


class Evidence(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "evidence"
    __table_args__ = (
        CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="verification_status_valid",
        ),
        CheckConstraint(
            "evidence_role IN ('supporting', 'outcome')",
            name="evidence_role_valid",
        ),
        CheckConstraint(
            "malware_scan_status IN ('clean', 'pending', 'quarantined', 'rejected', 'not_applicable')",
            name="malware_scan_status_valid",
        ),
        Index("ix_evidence_tenant_id", "tenant_id"),
        Index("ix_evidence_review_id", "review_id"),
        Index("ix_evidence_report_id", "report_id"),
        Index("ix_evidence_uploaded_by_user_id", "uploaded_by_user_id"),
        Index("ix_evidence_tenant_review_role", "tenant_id", "review_id", "evidence_role"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    review_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    report_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="SET NULL"),
        nullable=True,
    )
    uploaded_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    evidence_type: Mapped[str] = mapped_column(Text, nullable=False)
    evidence_role: Mapped[str] = mapped_column(
        Text, nullable=False, default="supporting"
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)
    source_label: Mapped[str] = mapped_column(
        Text, nullable=False, default="business_owner"
    )
    evidence_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    reference_code: Mapped[str | None] = mapped_column(Text, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(Text, nullable=True)
    content_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_size_bytes: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    storage_uri: Mapped[str | None] = mapped_column(Text, nullable=True)
    checksum_sha256: Mapped[str | None] = mapped_column(Text, nullable=True)
    malware_scan_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="not_applicable"
    )
    malware_scan_details: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="pending"
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )


class EvidenceEvent(TenantOwnedMixin, Base):
    """Append-only audit history for every evidence upload, link, verification, or access."""

    __tablename__ = "evidence_events"
    __table_args__ = (
        Index("ix_evidence_events_tenant_id", "tenant_id"),
        Index("ix_evidence_events_evidence_id", "evidence_id"),
        Index("ix_evidence_events_review_id", "review_id"),
        Index("ix_evidence_events_actor_user_id", "actor_user_id"),
        Index(
            "ix_evidence_events_tenant_evidence_created",
            "tenant_id",
            "evidence_id",
            "created_at",
        ),
        Index(
            "ix_evidence_events_tenant_review_created",
            "tenant_id",
            "review_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    evidence_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("evidence.id", ondelete="CASCADE"),
        nullable=False,
    )
    review_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# 10. policy_rules (global system rules with tenant_id NULL + tenant overrides)
# ---------------------------------------------------------------------------


class PolicyRule(TimestampMixin, Base):
    __tablename__ = "policy_rules"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id", "platform", "rule_code", name="uq_policy_rules_scope_code"
        ),
        Index("ix_policy_rules_tenant_id", "tenant_id"),
        Index("ix_policy_rules_platform_category", "platform", "category"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
    )
    platform: Mapped[str] = mapped_column(Text, nullable=False)
    rule_code: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    policy_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    severity_default: Mapped[str] = mapped_column(Text, nullable=False, default="medium")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ---------------------------------------------------------------------------
# 11. reports
# ---------------------------------------------------------------------------


class Report(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "reports"
    __table_args__ = (
        CheckConstraint(
            "status IN ("
            "'DETECTED', 'INVESTIGATING', 'NEEDS_EVIDENCE', 'READY_FOR_APPROVAL', "
            "'APPROVED', 'SUBMITTED_EXTERNALLY', 'UNDER_REVIEW', 'REMOVED', "
            "'NOT_REMOVED', 'APPEALED', 'CLOSED', "
            "'draft', 'evidence_collecting', 'awaiting_approval', "
            "'under_review', 'submitted', 'resolved', 'dismissed'"
            ")",
            name="status_valid",
        ),
        Index("ix_reports_tenant_id", "tenant_id"),
        Index("ix_reports_review_id", "review_id"),
        Index("ix_reports_review_analysis_id", "review_analysis_id"),
        Index("ix_reports_client_id", "client_id"),
        Index("ix_reports_location_id", "location_id"),
        Index("ix_reports_policy_rule_id", "policy_rule_id"),
        Index("ix_reports_created_by_user_id", "created_by_user_id"),
        Index("ix_reports_approved_by_user_id", "approved_by_user_id"),
        Index("ix_reports_rejected_by_user_id", "rejected_by_user_id"),
        Index("ix_reports_submitted_by_user_id", "submitted_by_user_id"),
        Index("ix_reports_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    review_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    review_analysis_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("review_analysis.id", ondelete="SET NULL"),
        nullable=True,
    )
    client_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="SET NULL"),
        nullable=True,
    )
    location_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=False,
    )
    policy_rule_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("policy_rules.id", ondelete="SET NULL"),
        nullable=True,
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    rejected_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    submitted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="DETECTED")
    business_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_location_label: Mapped[str | None] = mapped_column(Text, nullable=True)
    suspected_policy_category: Mapped[str | None] = mapped_column(Text, nullable=True)
    relevant_google_policy: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    exact_content_supporting_concern: Mapped[str | None] = mapped_column(
        Text, nullable=True
    )
    violation_explanation: Mapped[str | None] = mapped_column(Text, nullable=True)
    missing_information: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    recommended_reporting_action: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    executive_summary: Mapped[str] = mapped_column(Text, nullable=False)
    platform_case_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    submitted_externally_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    human_submission_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    google_response_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    google_response_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    appealed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    appeal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    closed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )


# ---------------------------------------------------------------------------
# 12. report_events (append-only report lifecycle trail)
# ---------------------------------------------------------------------------


class ReportEvent(TenantOwnedMixin, Base):
    __tablename__ = "report_events"
    __table_args__ = (
        Index("ix_report_events_tenant_id", "tenant_id"),
        Index("ix_report_events_report_id", "report_id"),
        Index("ix_report_events_actor_user_id", "actor_user_id"),
        Index("ix_report_events_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    report_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reports.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    from_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    to_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# 13. responses (customer feedback response studio records)
# ---------------------------------------------------------------------------


class ReviewResponse(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "responses"
    __table_args__ = (
        CheckConstraint(
            "status IN ('draft', 'approved', 'published', 'archived')",
            name="status_valid",
        ),
        CheckConstraint(
            "selected_length IN ('short', 'medium', 'detailed')",
            name="selected_length_valid",
        ),
        Index("ix_responses_tenant_id", "tenant_id"),
        Index("ix_responses_review_id", "review_id"),
        Index("ix_responses_author_user_id", "author_user_id"),
        Index("ix_responses_approved_by_user_id", "approved_by_user_id"),
        Index("ix_responses_tenant_status", "tenant_id", "status"),
        Index("ix_responses_tenant_review_created", "tenant_id", "review_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    review_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    author_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    response_category: Mapped[str] = mapped_column(
        Text, nullable=False, default="POSITIVE_REVIEW"
    )
    tone: Mapped[str] = mapped_column(Text, nullable=False, default="professional")
    selected_length: Mapped[str] = mapped_column(Text, nullable=False, default="medium")
    language_code: Mapped[str] = mapped_column(Text, nullable=False, default="en")
    short_variant: Mapped[str | None] = mapped_column(Text, nullable=True)
    medium_variant: Mapped[str | None] = mapped_column(Text, nullable=True)
    detailed_variant: Mapped[str | None] = mapped_column(Text, nullable=True)
    draft_body: Mapped[str] = mapped_column(Text, nullable=False)
    draft_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    published_body: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    requires_human_intervention: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    sensitivity_flags: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    intervention_reasons: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    privacy_risk_detected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    privacy_findings: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    avoided_words_found: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    uniqueness_score: Mapped[int] = mapped_column(Integer, nullable=False, default=100)
    human_reviewed_sensitive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    google_reply_synced: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    google_moderation_status: Mapped[str | None] = mapped_column(Text, nullable=True)
    model_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    adapter_mode: Mapped[str] = mapped_column(Text, nullable=False, default="dev_adapter")
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class BrandVoiceProfile(TenantOwnedMixin, TimestampMixin, Base):
    """Per-tenant (and optional per-location) Brand Voice configuration for Response Studio."""

    __tablename__ = "brand_voice_profiles"
    __table_args__ = (
        UniqueConstraint("tenant_id", "location_id", name="uq_brand_voice_tenant_location"),
        CheckConstraint(
            "default_tone IN ('formal', 'friendly', 'empathetic', 'professional')",
            name="default_tone_valid",
        ),
        Index("ix_brand_voice_profiles_tenant_id", "tenant_id"),
        Index("ix_brand_voice_profiles_location_id", "location_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=True,
    )
    brand_personality: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Warm, attentive, and solution-oriented team committed to transparent service.",
    )
    preferred_language: Mapped[str] = mapped_column(Text, nullable=False, default="auto")
    communication_style: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Clear, respectful, non-defensive, and tailored to specific customer details.",
    )
    default_tone: Mapped[str] = mapped_column(Text, nullable=False, default="professional")
    words_to_avoid: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    customer_service_guidelines: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="Thank customers specifically, protect customer privacy, and invite offline follow-up.",
    )
    support_contact_instruction: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="reach out to our customer care team directly",
    )


class ResponseEvent(TenantOwnedMixin, Base):
    """Append-only history trail for Response Studio drafts, edits, privacy scans, and Google publishes."""

    __tablename__ = "response_events"
    __table_args__ = (
        Index("ix_response_events_tenant_id", "tenant_id"),
        Index("ix_response_events_response_id", "response_id"),
        Index("ix_response_events_review_id", "review_id"),
        Index("ix_response_events_actor_user_id", "actor_user_id"),
        Index(
            "ix_response_events_tenant_response_created",
            "tenant_id",
            "response_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    response_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("responses.id", ondelete="CASCADE"),
        nullable=False,
    )
    review_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("reviews.id", ondelete="CASCADE"),
        nullable=False,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    draft_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# 14. subscriptions
# ---------------------------------------------------------------------------


class Subscription(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "subscriptions"
    __table_args__ = (
        UniqueConstraint("tenant_id", name="uq_subscriptions_tenant_id"),
        CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'canceled', 'incomplete')",
            name="status_valid",
        ),
        CheckConstraint(
            "payment_status IN ('trialing', 'paid', 'pending', 'past_due', 'failed', 'canceled', 'refunded')",
            name="payment_status_valid",
        ),
        Index("ix_subscriptions_tenant_id", "tenant_id"),
        Index("ix_subscriptions_status", "status"),
        Index("ix_subscriptions_plan_tier", "plan_tier"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    plan_tier: Mapped[str] = mapped_column(Text, nullable=False, default="starter")
    billing_cycle: Mapped[str] = mapped_column(Text, nullable=False, default="monthly")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="trialing")
    payment_status: Mapped[str] = mapped_column(Text, nullable=False, default="trialing")
    provider_name: Mapped[str] = mapped_column(Text, nullable=False, default="test_gateway")
    currency: Mapped[str] = mapped_column(Text, nullable=False, default="USD")
    monthly_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=4900)
    annual_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=47000)
    business_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    location_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    seat_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    review_sync_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    ai_analysis_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=500)
    monthly_ai_cost_limit_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("50.00")
    )
    monthly_ai_token_limit: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=2_000_000
    )
    evidence_storage_limit_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    report_generation_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    white_label_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    client_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    trial_starts_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    trial_ends_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    current_period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    canceled_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    cancel_at_period_end: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    grace_period_ends_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failed_payment_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    last_payment_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    custom_limits_override: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    external_customer_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    external_subscription_id: Mapped[str | None] = mapped_column(Text, nullable=True)


# ---------------------------------------------------------------------------
# 15. usage_records
# ---------------------------------------------------------------------------


class UsageRecord(TenantOwnedMixin, Base):
    __tablename__ = "usage_records"
    __table_args__ = (
        Index("ix_usage_records_tenant_id", "tenant_id"),
        Index("ix_usage_records_tenant_metric_period", "tenant_id", "metric_name", "period_start"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    metric_name: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[int] = mapped_column(BigInteger, nullable=False)
    unit: Mapped[str] = mapped_column(Text, nullable=False, default="count")
    period_start: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    period_end: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# 16. notifications
# ---------------------------------------------------------------------------


class Notification(TenantOwnedMixin, Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(
            "channel IN ('email', 'webhook', 'in_app')", name="channel_valid"
        ),
        Index("ix_notifications_tenant_id", "tenant_id"),
        Index("ix_notifications_user_id", "user_id"),
        Index("ix_notifications_tenant_created", "tenant_id", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    channel: Mapped[str] = mapped_column(Text, nullable=False, default="in_app")
    recipient: Mapped[str] = mapped_column(Text, nullable=False)
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="queued")
    adapter_mode: Mapped[str] = mapped_column(Text, nullable=False, default="dev_adapter")
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# 17. audit_logs (immutable security & compliance ledger)
# ---------------------------------------------------------------------------


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint("outcome IN ('success', 'denied', 'failure')", name="outcome_valid"),
        Index("ix_audit_logs_tenant_id", "tenant_id"),
        Index("ix_audit_logs_tenant_created", "tenant_id", "created_at"),
        Index("ix_audit_logs_actor_user_id", "actor_user_id"),
        Index("ix_audit_logs_resource", "tenant_id", "resource_type", "resource_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    actor_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(Text, nullable=False)
    resource_type: Mapped[str] = mapped_column(Text, nullable=False)
    resource_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str] = mapped_column(Text, nullable=False, default="success")
    request_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# Phase 3 Sync Run Monitoring (`sync_runs`)
# ---------------------------------------------------------------------------


class SyncRun(TenantOwnedMixin, Base):
    __tablename__ = "sync_runs"
    __table_args__ = (
        CheckConstraint(
            "sync_mode IN ('initial', 'scheduled', 'incremental', 'manual', 'csv_import')",
            name="sync_mode_valid",
        ),
        CheckConstraint(
            "data_origin IN ('google_gbp', 'mock_provider', 'csv_import')",
            name="data_origin_valid",
        ),
        CheckConstraint(
            "status IN ('running', 'succeeded', 'partial_failure', 'failed', "
            "'rate_limited', 'reauth_required')",
            name="status_valid",
        ),
        Index("ix_sync_runs_tenant_id", "tenant_id"),
        Index("ix_sync_runs_integration_id", "integration_id"),
        Index("ix_sync_runs_location_id", "location_id"),
        Index("ix_sync_runs_tenant_started", "tenant_id", "started_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    integration_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("integrations.id", ondelete="SET NULL"),
        nullable=True,
    )
    location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=True,
    )
    sync_mode: Mapped[str] = mapped_column(Text, nullable=False, default="incremental")
    data_origin: Mapped[str] = mapped_column(Text, nullable=False, default="mock_provider")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="running")
    pages_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reviews_created: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reviews_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    replies_synced: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rate_limit_hits: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    next_page_token: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# ---------------------------------------------------------------------------
# Phase 4 AI Evaluation Runs & Quality Gate Persistence (`ai_evaluation_runs`)
# ---------------------------------------------------------------------------


class AiEvaluationRun(Base):
    __tablename__ = "ai_evaluation_runs"
    __table_args__ = (
        Index("ix_ai_evaluation_runs_tenant_id", "tenant_id"),
        Index("ix_ai_evaluation_runs_triggered_by_user_id", "triggered_by_user_id"),
        Index(
            "ix_ai_evaluation_runs_prompt_evaluated",
            "prompt_version",
            "evaluated_at",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=True,
    )
    triggered_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    prompt_version: Mapped[str] = mapped_column(Text, nullable=False)
    policy_catalog_version: Mapped[str] = mapped_column(
        Text, nullable=False, default="google-gbp-policy-2026.1"
    )
    model_name: Mapped[str] = mapped_column(Text, nullable=False)
    adapter_mode: Mapped[str] = mapped_column(Text, nullable=False, default="dev_adapter")
    dataset_version: Mapped[str] = mapped_column(Text, nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    precision: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    recall: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    f1_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    false_positive_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    false_negative_rate: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    category_accuracy: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    expected_calibration_error: Mapped[Decimal] = mapped_column(
        Numeric(5, 4), nullable=False
    )
    brier_score: Mapped[Decimal] = mapped_column(Numeric(5, 4), nullable=False)
    thresholds_json: Mapped[dict[str, Any]] = mapped_column(
        "thresholds", JSONType, nullable=False, default=dict
    )
    category_breakdown_json: Mapped[list[dict[str, Any]]] = mapped_column(
        "category_breakdown", JSONType, nullable=False, default=list
    )
    calibration_bins_json: Mapped[list[dict[str, Any]]] = mapped_column(
        "calibration_bins", JSONType, nullable=False, default=list
    )
    gate_passed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    failed_gates: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    evaluated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# Phase 7 Scheduled Analytics Reporting Summaries (`analytics_report_schedules`)
# ---------------------------------------------------------------------------


class AnalyticsReportSchedule(TenantOwnedMixin, TimestampMixin, Base):
    __tablename__ = "analytics_report_schedules"
    __table_args__ = (
        CheckConstraint(
            "cadence IN ('daily', 'weekly', 'monthly')", name="cadence_valid"
        ),
        CheckConstraint(
            "export_format IN ('pdf', 'csv', 'both')", name="export_format_valid"
        ),
        Index("ix_analytics_report_schedules_tenant_id", "tenant_id"),
        Index("ix_analytics_report_schedules_client_id", "client_id"),
        Index("ix_analytics_report_schedules_location_id", "location_id"),
        Index("ix_analytics_report_schedules_created_by_user_id", "created_by_user_id"),
        Index(
            "ix_analytics_report_schedules_active_next_run",
            "is_active",
            "next_run_at",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    client_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="CASCADE"),
        nullable=True,
    )
    location_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("locations.id", ondelete="CASCADE"),
        nullable=True,
    )
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    cadence: Mapped[str] = mapped_column(Text, nullable=False, default="weekly")
    export_format: Mapped[str] = mapped_column(Text, nullable=False, default="pdf")
    recipients: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    next_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_run_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# ---------------------------------------------------------------------------
# Phase 8 Agency Client Invitations & Explicit Client-Owner Access Grants
# ---------------------------------------------------------------------------


class ClientInvitation(TenantOwnedMixin, TimestampMixin, Base):
    """Invitation issued by an agency to onboard a client business owner/team."""

    __tablename__ = "client_invitations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'accepted', 'revoked', 'expired')",
            name="status_valid",
        ),
        CheckConstraint(
            "invited_role IN ('BUSINESS_OWNER', 'BUSINESS_MANAGER', 'ANALYST')",
            name="invited_role_valid",
        ),
        Index("ix_client_invitations_tenant_id", "tenant_id"),
        Index("ix_client_invitations_client_id", "client_id"),
        Index("ix_client_invitations_invited_by_user_id", "invited_by_user_id"),
        Index("ix_client_invitations_tenant_status", "tenant_id", "status"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    client_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="CASCADE"),
        nullable=False,
    )
    invited_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    invited_email: Mapped[str] = mapped_column(Text, nullable=False)
    invited_role: Mapped[str] = mapped_column(
        Text, nullable=False, default="BUSINESS_OWNER"
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    requested_google_scopes: Mapped[list[str]] = mapped_column(
        JSONType, nullable=False, default=list
    )
    status: Mapped[str] = mapped_column(Text, nullable=False, default="pending")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class ClientAccessGrant(TenantOwnedMixin, TimestampMixin, Base):
    """Explicit client-owner-controlled permissions governing agency access to client Google/data."""

    __tablename__ = "client_access_grants"
    __table_args__ = (
        UniqueConstraint("tenant_id", "client_id", name="uq_client_access_grants_agency_client"),
        Index("ix_client_access_grants_tenant_id", "tenant_id"),
        Index("ix_client_access_grants_client_id", "client_id"),
        Index("ix_client_access_grants_client_tenant_id", "client_tenant_id"),
        Index("ix_client_access_grants_granted_by_user_id", "granted_by_user_id"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    client_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("clients.id", ondelete="CASCADE"),
        nullable=False,
    )
    client_tenant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
    )
    granted_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    allow_read_reviews: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    allow_ai_analysis: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    allow_draft_responses: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    allow_publish_google_replies: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    allow_manage_google_integrations: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    allow_export_reports: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )
    is_revoked: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# ---------------------------------------------------------------------------
# Phase 9 SaaS Billing Plans, Invoices, Verified Webhooks & Idempotency Keys
# ---------------------------------------------------------------------------


class BillingPlan(TimestampMixin, Base):
    """Platform-admin configurable subscription tier catalog (STARTER..ENTERPRISE)."""

    __tablename__ = "billing_plans"
    __table_args__ = (
        UniqueConstraint("code", name="uq_billing_plans_code"),
        Index("ix_billing_plans_code", "code"),
        Index("ix_billing_plans_active_sort", "is_active", "sort_order"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    code: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    monthly_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    annual_price_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    currency: Mapped[str] = mapped_column(Text, nullable=False, default="USD")
    is_custom_pricing: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    trial_days: Mapped[int] = mapped_column(Integer, nullable=False, default=14)
    business_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    location_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    client_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    seat_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    review_sync_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=1000)
    ai_analysis_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    monthly_ai_token_limit: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=500_000
    )
    monthly_ai_cost_limit_usd: Mapped[Decimal] = mapped_column(
        Numeric(10, 2), nullable=False, default=Decimal("25.00")
    )
    evidence_storage_limit_mb: Mapped[int] = mapped_column(Integer, nullable=False, default=250)
    report_generation_limit: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    white_label_enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )


class BillingInvoice(TenantOwnedMixin, TimestampMixin, Base):
    """Tenant-isolated invoice history tied to verified payment provider events."""

    __tablename__ = "billing_invoices"
    __table_args__ = (
        UniqueConstraint("invoice_number", name="uq_billing_invoices_invoice_number"),
        CheckConstraint(
            "status IN ('draft', 'open', 'paid', 'payment_failed', 'void', 'refunded')",
            name="status_valid",
        ),
        Index("ix_billing_invoices_tenant_id", "tenant_id"),
        Index("ix_billing_invoices_subscription_id", "subscription_id"),
        Index("ix_billing_invoices_tenant_issued", "tenant_id", "issued_at"),
        Index(
            "ix_billing_invoices_provider_ext_id",
            "provider_name",
            "external_invoice_id",
        ),
    )

    id: Mapped[UUID] = uuid_pk_column()
    subscription_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("subscriptions.id", ondelete="SET NULL"),
        nullable=True,
    )
    invoice_number: Mapped[str] = mapped_column(Text, nullable=False)
    provider_name: Mapped[str] = mapped_column(Text, nullable=False, default="test_gateway")
    external_invoice_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    billing_reason: Mapped[str] = mapped_column(
        Text, nullable=False, default="subscription_create"
    )
    currency: Mapped[str] = mapped_column(Text, nullable=False, default="USD")
    amount_due_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    amount_paid_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    period_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    period_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )
    paid_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    hosted_invoice_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )


class BillingWebhookEvent(Base):
    """Cryptographically verified payment webhook ledger enforcing strict deduplication."""

    __tablename__ = "billing_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "provider_name",
            "external_event_id",
            name="uq_billing_webhook_events_provider_event",
        ),
        CheckConstraint(
            "processing_status IN ("
            "'received', 'processed', 'duplicate_ignored', 'rejected_signature', 'failed'"
            ")",
            name="processing_status_valid",
        ),
        Index("ix_billing_webhook_events_tenant_id", "tenant_id"),
        Index("ix_billing_webhook_events_provider_type", "provider_name", "event_type"),
        Index("ix_billing_webhook_events_created_at", "created_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    provider_name: Mapped[str] = mapped_column(Text, nullable=False)
    external_event_id: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    payload_sha256: Mapped[str] = mapped_column(Text, nullable=False)
    signature_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    processing_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="received"
    )
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONType, nullable=False, default=dict)
    processed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


class BillingIdempotencyKey(TenantOwnedMixin, Base):
    """Per-tenant API idempotency key store preventing duplicate charges or mutations."""

    __tablename__ = "billing_idempotency_keys"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "operation",
            "idempotency_key",
            name="uq_billing_idempotency_tenant_op_key",
        ),
        Index("ix_billing_idempotency_keys_tenant_id", "tenant_id"),
        Index("ix_billing_idempotency_keys_expires_at", "expires_at"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    operation: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    request_hash: Mapped[str] = mapped_column(Text, nullable=False)
    response_status_code: Mapped[int] = mapped_column(Integer, nullable=False, default=200)
    response_body: Mapped[dict[str, Any]] = mapped_column(
        JSONType, nullable=False, default=dict
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, server_default=func.now()
    )


# ---------------------------------------------------------------------------
# Phase 10 Platform Administration: AI Prompts, Policy Versioning, Support & Alerts
# ---------------------------------------------------------------------------


class AiPromptVersion(TimestampMixin, Base):
    """Versioned AI system prompts managed through Platform Administration."""

    __tablename__ = "ai_prompt_versions"
    __table_args__ = (
        UniqueConstraint("prompt_key", "version", name="uq_ai_prompt_versions_key_ver"),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="status_valid",
        ),
        Index("ix_ai_prompt_versions_created_by_user_id", "created_by_user_id"),
        Index("ix_ai_prompt_versions_key_status", "prompt_key", "status"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    prompt_key: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(Text, nullable=False, default="gemini-2.5-flash")
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    change_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    is_default: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class PolicyRuleVersion(TimestampMixin, Base):
    """Immutable versioned policy rules catalog published by Platform Administration."""

    __tablename__ = "policy_rule_versions"
    __table_args__ = (
        UniqueConstraint(
            "catalog_version",
            "platform",
            "rule_code",
            name="uq_policy_rule_versions_cat_plat_code",
        ),
        CheckConstraint(
            "status IN ('draft', 'published', 'deprecated')",
            name="status_valid",
        ),
        Index("ix_policy_rule_versions_created_by_user_id", "created_by_user_id"),
        Index("ix_policy_rule_versions_catalog_status", "catalog_version", "status"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    catalog_version: Mapped[str] = mapped_column(Text, nullable=False)
    platform: Mapped[str] = mapped_column(Text, nullable=False, default="google_business_profile")
    rule_code: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    policy_excerpt: Mapped[str] = mapped_column(Text, nullable=False)
    official_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(Text, nullable=False, default="draft")
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    published_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SupportTicket(TenantOwnedMixin, TimestampMixin, Base):
    """Tenant-scoped support tickets managed by least-privilege support/admin operators."""

    __tablename__ = "support_tickets"
    __table_args__ = (
        UniqueConstraint("ticket_number", name="uq_support_tickets_number"),
        CheckConstraint(
            "category IN ('billing', 'integration', 'ai_quality', 'security', 'agency', 'general')",
            name="category_valid",
        ),
        CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="priority_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'in_progress', 'waiting_customer', 'resolved', 'closed')",
            name="status_valid",
        ),
        Index("ix_support_tickets_tenant_id", "tenant_id"),
        Index("ix_support_tickets_created_by_user_id", "created_by_user_id"),
        Index("ix_support_tickets_assigned_admin_user_id", "assigned_admin_user_id"),
        Index("ix_support_tickets_status_priority", "status", "priority"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    ticket_number: Mapped[str] = mapped_column(Text, nullable=False)
    created_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    assigned_admin_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    subject: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False, default="general")
    priority: Mapped[str] = mapped_column(Text, nullable=False, default="medium")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    internal_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolution_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class OperationalAlert(TimestampMixin, Base):
    """Operational monitoring alerts for infrastructure, APIs, syncs, latency, queues & costs."""

    __tablename__ = "operational_alerts"
    __table_args__ = (
        CheckConstraint(
            "category IN ("
            "'infrastructure', 'google_api', 'gemini_api', 'sync_failure', "
            "'ai_latency', 'queue_backlog', 'cost_anomaly', 'security'"
            ")",
            name="category_valid",
        ),
        CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="severity_valid",
        ),
        CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="status_valid",
        ),
        Index("ix_operational_alerts_tenant_id", "tenant_id"),
        Index("ix_operational_alerts_acknowledged_by_user_id", "acknowledged_by_user_id"),
        Index("ix_operational_alerts_status_severity", "status", "severity"),
        Index("ix_operational_alerts_code_status", "alert_code", "status"),
    )

    id: Mapped[UUID] = uuid_pk_column()
    tenant_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tenants.id", ondelete="SET NULL"),
        nullable=True,
    )
    acknowledged_by_user_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    alert_code: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(Text, nullable=False, default="warning")
    status: Mapped[str] = mapped_column(Text, nullable=False, default="open")
    title: Mapped[str] = mapped_column(Text, nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    metric_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    threshold_value: Mapped[Decimal | None] = mapped_column(Numeric(14, 4), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONType, nullable=False, default=dict
    )
    acknowledged_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    resolved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# Canonical lists for schema invariants & RLS verification tests
REQUIRED_PHASE2_TABLES: tuple[str, ...] = (
    "users",
    "tenants",
    "tenant_members",
    "clients",
    "locations",
    "integrations",
    "reviews",
    "review_analysis",
    "evidence",
    "policy_rules",
    "reports",
    "report_events",
    "responses",
    "brand_voice_profiles",
    "response_events",
    "subscriptions",
    "usage_records",
    "notifications",
    "audit_logs",
)

STRICT_TENANT_RLS_TABLES: tuple[str, ...] = (
    "tenant_members",
    "clients",
    "locations",
    "integrations",
    "reviews",
    "review_analysis",
    "evidence",
    "evidence_events",
    "reports",
    "report_events",
    "responses",
    "brand_voice_profiles",
    "response_events",
    "subscriptions",
    "usage_records",
    "notifications",
    "sync_runs",
    "analytics_report_schedules",
    "client_invitations",
    "client_access_grants",
    "billing_invoices",
    "billing_idempotency_keys",
    "support_tickets",
)

# Backwards-compatible alias kept for Phase 0 tests
TENANT_RLS_TABLES: tuple[str, ...] = STRICT_TENANT_RLS_TABLES
