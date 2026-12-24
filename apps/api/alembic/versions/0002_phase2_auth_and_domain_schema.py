"""Phase 2 authentication, granular RBAC, and complete 17-table multi-tenant RLS schema.

Revision ID: 0002_phase2_auth_domain
Revises: 0001_initial_multitenant
Create Date: 2026-12-24 01:45:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_phase2_auth_domain"
down_revision: str | Sequence[str] | None = "0001_initial_multitenant"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STRICT_RLS_NEW_TABLES = (
    "tenant_members",
    "clients",
    "integrations",
    "reviews",
    "review_analysis",
    "evidence",
    "reports",
    "report_events",
    "responses",
    "subscriptions",
    "usage_records",
    "notifications",
)

TIMESTAMPED_NEW_TABLES = (
    "tenant_members",
    "clients",
    "integrations",
    "reviews",
    "review_analysis",
    "evidence",
    "policy_rules",
    "reports",
    "responses",
    "subscriptions",
)


def upgrade() -> None:
    # 1. Helpers for audited SUPER_ADMIN & authenticated user identity inside RLS
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_is_super_admin()
        RETURNS boolean
        LANGUAGE sql
        STABLE
        AS $$
          SELECT coalesce(nullif(current_setting('app.is_super_admin', true), ''), 'false')::boolean;
        $$
        """
    )
    op.execute(
        """
        CREATE OR REPLACE FUNCTION app_current_user_id()
        RETURNS uuid
        LANGUAGE sql
        STABLE
        AS $$
          SELECT nullif(current_setting('app.current_user_id', true), '')::uuid;
        $$
        """
    )

    # 2. Evolve `users` for email/password, verification, Google Sign-In, soft delete
    op.add_column("users", sa.Column("password_hash", sa.Text(), nullable=True))
    op.add_column(
        "users",
        sa.Column("email_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "users", sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "users",
        sa.Column("is_super_admin", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column("users", sa.Column("google_signin_sub", sa.Text(), nullable=True))
    op.add_column("users", sa.Column("avatar_url", sa.Text(), nullable=True))
    op.add_column(
        "users", sa.Column("timezone", sa.Text(), nullable=False, server_default=sa.text("'UTC'"))
    )
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint("uq_users_google_signin_sub", "users", ["google_signin_sub"])
    op.create_index("ix_users_google_signin_sub", "users", ["google_signin_sub"])

    # 3. Evolve `tenants` for all 5 tenant architectures + agency hierarchy + white-label config
    op.add_column(
        "tenants",
        sa.Column(
            "parent_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="SET NULL", name="fk_tenants_parent_tenant_id"),
            nullable=True,
        ),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "white_label_settings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_index("ix_tenants_parent_tenant_id", "tenants", ["parent_tenant_id"])
    op.execute(
        "ALTER TABLE tenants DROP CONSTRAINT IF EXISTS ck_tenants_tenant_type_valid"
    )
    op.execute(
        """
        ALTER TABLE tenants ADD CONSTRAINT ck_tenants_tenant_type_valid CHECK (
          tenant_type IN (
            'individual_business', 'multi_location_business',
            'marketing_agency', 'agency_client', 'platform_admin',
            'business', 'agency', 'enterprise'
          )
        )
        """
    )

    # 4. Auth session & single-use verification/reset token tables
    op.create_table(
        "user_sessions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_user_sessions_user_id_users"),
            nullable=False,
        ),
        sa.Column(
            "active_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="SET NULL", name="fk_user_sessions_active_tenant_id_tenants"
            ),
            nullable=True,
        ),
        sa.Column("refresh_token_hash", sa.Text(), nullable=False),
        sa.Column("auth_method", sa.Text(), nullable=False, server_default=sa.text("'password'")),
        sa.Column("ip_address", sa.Text(), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "last_seen_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("refresh_token_hash", name="uq_user_sessions_refresh_token_hash"),
    )
    op.create_index("ix_user_sessions_user_id", "user_sessions", ["user_id"])
    op.create_index("ix_user_sessions_active_tenant_id", "user_sessions", ["active_tenant_id"])
    op.create_index("ix_user_sessions_expires_at", "user_sessions", ["expires_at"])

    op.create_table(
        "auth_tokens",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_auth_tokens_user_id_users"),
            nullable=True,
        ),
        sa.Column("token_purpose", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("token_hash", name="uq_auth_tokens_token_hash"),
        sa.CheckConstraint(
            "token_purpose IN ('email_verification', 'password_reset', 'oauth_state')",
            name="purpose_valid",
        ),
    )
    op.create_index("ix_auth_tokens_user_id", "auth_tokens", ["user_id"])
    op.create_index(
        "ix_auth_tokens_purpose_expires", "auth_tokens", ["token_purpose", "expires_at"]
    )

    # 5. `tenant_members` with 7 roles + granular permission grants/revocations
    op.create_table(
        "tenant_members",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_tenant_members_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE", name="fk_tenant_members_user_id_users"),
            nullable=False,
        ),
        sa.Column("role", sa.Text(), nullable=False, server_default=sa.text("'SUPPORT_AGENT'")),
        sa.Column(
            "granted_permissions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "revoked_permissions",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "client_scope_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "location_scope_ids",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'active'")),
        sa.Column(
            "invited_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_tenant_members_invited_by_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column("joined_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "user_id", name="uq_tenant_members_tenant_user"),
        sa.CheckConstraint(
            "role IN ('SUPER_ADMIN', 'AGENCY_OWNER', 'AGENCY_MANAGER', "
            "'BUSINESS_OWNER', 'BUSINESS_MANAGER', 'ANALYST', 'SUPPORT_AGENT')",
            name="role_valid",
        ),
        sa.CheckConstraint(
            "status IN ('invited', 'active', 'suspended')",
            name="status_valid",
        ),
    )
    op.create_index("ix_tenant_members_tenant_id", "tenant_members", ["tenant_id"])
    op.create_index("ix_tenant_members_user_id", "tenant_members", ["user_id"])
    op.create_index(
        "ix_tenant_members_invited_by_user_id", "tenant_members", ["invited_by_user_id"]
    )

    # 6. `clients` (agency-managed clients)
    op.create_table(
        "clients",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_clients_tenant_id_tenants"),
            nullable=False,
        ),
        sa.Column(
            "linked_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="SET NULL", name="fk_clients_linked_tenant_id_tenants"
            ),
            nullable=True,
        ),
        sa.Column(
            "account_manager_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_clients_account_manager_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("slug", sa.Text(), nullable=False),
        sa.Column("industry", sa.Text(), nullable=True),
        sa.Column("website_url", sa.Text(), nullable=True),
        sa.Column("contact_email", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'active'")),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_clients_tenant_slug"),
        sa.CheckConstraint(
            "status IN ('active', 'onboarding', 'inactive', 'archived')",
            name="status_valid",
        ),
    )
    op.create_index("ix_clients_tenant_id", "clients", ["tenant_id"])
    op.create_index("ix_clients_linked_tenant_id", "clients", ["linked_tenant_id"])
    op.create_index(
        "ix_clients_account_manager_user_id", "clients", ["account_manager_user_id"]
    )

    # 7. Link `locations` to `clients` (keep business_id nullable for smooth evolution)
    op.add_column(
        "locations",
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clients.id", ondelete="SET NULL", name="fk_locations_client_id_clients"),
            nullable=True,
        ),
    )
    op.alter_column("locations", "business_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True)
    op.create_index("ix_locations_client_id", "locations", ["client_id"])
    op.create_index("ix_locations_tenant_client", "locations", ["tenant_id", "client_id"])

    # 8. `integrations` (encrypted credentials + explicit oauth_purpose)
    op.create_table(
        "integrations",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_integrations_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "clients.id", ondelete="SET NULL", name="fk_integrations_client_id_clients"
            ),
            nullable=True,
        ),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "locations.id", ondelete="SET NULL", name="fk_integrations_location_id_locations"
            ),
            nullable=True,
        ),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("oauth_purpose", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'dev_adapter'")),
        sa.Column("external_account_id", sa.Text(), nullable=True),
        sa.Column(
            "scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("credentials_encrypted", sa.Text(), nullable=True),
        sa.Column(
            "credentials_key_version", sa.Text(), nullable=False, server_default=sa.text("'v1'")
        ),
        sa.Column("token_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "oauth_purpose IN ('google_business_profile', 'yelp', 'trustpilot', "
            "'facebook', 'slack', 'webhook', 'gemini_ai')",
            name="oauth_purpose_valid",
        ),
        sa.CheckConstraint(
            "status IN ('connected', 'disconnected', 'error', 'dev_adapter')",
            name="status_valid",
        ),
    )
    op.create_index("ix_integrations_tenant_id", "integrations", ["tenant_id"])
    op.create_index("ix_integrations_client_id", "integrations", ["client_id"])
    op.create_index("ix_integrations_location_id", "integrations", ["location_id"])
    op.create_index("ix_integrations_tenant_provider", "integrations", ["tenant_id", "provider"])

    # 9. `reviews`
    op.create_table(
        "reviews",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_reviews_tenant_id_tenants"),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clients.id", ondelete="SET NULL", name="fk_reviews_client_id_clients"),
            nullable=True,
        ),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "locations.id", ondelete="CASCADE", name="fk_reviews_location_id_locations"
            ),
            nullable=False,
        ),
        sa.Column(
            "integration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "integrations.id",
                ondelete="SET NULL",
                name="fk_reviews_integration_id_integrations",
            ),
            nullable=True,
        ),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("external_review_id", sa.Text(), nullable=False),
        sa.Column("reviewer_name", sa.Text(), nullable=False),
        sa.Column("reviewer_profile_url", sa.Text(), nullable=True),
        sa.Column("rating", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("language_code", sa.Text(), nullable=False, server_default=sa.text("'en'")),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sentiment", sa.Text(), nullable=False, server_default=sa.text("'neutral'")),
        sa.Column("workflow_status", sa.Text(), nullable=False, server_default=sa.text("'new'")),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "tenant_id", "platform", "external_review_id", name="uq_reviews_external"
        ),
        sa.CheckConstraint("rating >= 1 AND rating <= 5", name="rating_range"),
        sa.CheckConstraint(
            "sentiment IN ('positive', 'neutral', 'negative')", name="sentiment_valid"
        ),
    )
    op.create_index("ix_reviews_tenant_id", "reviews", ["tenant_id"])
    op.create_index("ix_reviews_client_id", "reviews", ["client_id"])
    op.create_index("ix_reviews_location_id", "reviews", ["location_id"])
    op.create_index("ix_reviews_integration_id", "reviews", ["integration_id"])
    op.create_index("ix_reviews_tenant_published", "reviews", ["tenant_id", "published_at"])
    op.create_index("ix_reviews_tenant_status", "reviews", ["tenant_id", "workflow_status"])

    # 10. `review_analysis`
    op.create_table(
        "review_analysis",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_review_analysis_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "reviews.id", ondelete="CASCADE", name="fk_review_analysis_review_id_reviews"
            ),
            nullable=False,
        ),
        sa.Column("model_name", sa.Text(), nullable=False),
        sa.Column(
            "adapter_mode", sa.Text(), nullable=False, server_default=sa.text("'dev_adapter'")
        ),
        sa.Column("suspicion_score", sa.Numeric(4, 3), nullable=False),
        sa.Column("confidence_score", sa.Numeric(4, 3), nullable=False),
        sa.Column("severity", sa.Text(), nullable=False, server_default=sa.text("'low'")),
        sa.Column("primary_category", sa.Text(), nullable=False),
        sa.Column(
            "secondary_categories",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column(
            "signals",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "recommended_next_steps",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "analyzed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "severity IN ('low', 'medium', 'high', 'critical')", name="severity_valid"
        ),
    )
    op.create_index("ix_review_analysis_tenant_id", "review_analysis", ["tenant_id"])
    op.create_index("ix_review_analysis_review_id", "review_analysis", ["review_id"])
    op.create_index(
        "ix_review_analysis_tenant_category", "review_analysis", ["tenant_id", "primary_category"]
    )

    # 11. `evidence`
    op.create_table(
        "evidence",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_evidence_tenant_id_tenants"),
            nullable=False,
        ),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reviews.id", ondelete="CASCADE", name="fk_evidence_review_id_reviews"),
            nullable=False,
        ),
        sa.Column(
            "uploaded_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_evidence_uploaded_by_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column("evidence_type", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("storage_uri", sa.Text(), nullable=True),
        sa.Column("checksum_sha256", sa.Text(), nullable=True),
        sa.Column(
            "verification_status", sa.Text(), nullable=False, server_default=sa.text("'pending'")
        ),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "verification_status IN ('pending', 'verified', 'rejected')",
            name="verification_status_valid",
        ),
    )
    op.create_index("ix_evidence_tenant_id", "evidence", ["tenant_id"])
    op.create_index("ix_evidence_review_id", "evidence", ["review_id"])
    op.create_index("ix_evidence_uploaded_by_user_id", "evidence", ["uploaded_by_user_id"])

    # 12. `policy_rules`
    op.create_table(
        "policy_rules",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_policy_rules_tenant_id_tenants"
            ),
            nullable=True,
        ),
        sa.Column("platform", sa.Text(), nullable=False),
        sa.Column("rule_code", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("policy_excerpt", sa.Text(), nullable=False),
        sa.Column(
            "severity_default", sa.Text(), nullable=False, server_default=sa.text("'medium'")
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", "platform", "rule_code", name="uq_policy_rules_scope_code"),
    )
    op.create_index("ix_policy_rules_tenant_id", "policy_rules", ["tenant_id"])
    op.create_index(
        "ix_policy_rules_platform_category", "policy_rules", ["platform", "category"]
    )

    # 13. `reports`
    op.create_table(
        "reports",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_reports_tenant_id_tenants"),
            nullable=False,
        ),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reviews.id", ondelete="CASCADE", name="fk_reports_review_id_reviews"),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("clients.id", ondelete="SET NULL", name="fk_reports_client_id_clients"),
            nullable=True,
        ),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "locations.id", ondelete="CASCADE", name="fk_reports_location_id_locations"
            ),
            nullable=False,
        ),
        sa.Column(
            "policy_rule_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "policy_rules.id",
                ondelete="SET NULL",
                name="fk_reports_policy_rule_id_policy_rules",
            ),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_reports_created_by_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_reports_approved_by_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("executive_summary", sa.Text(), nullable=False),
        sa.Column("platform_case_id", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'evidence_collecting', 'awaiting_approval', "
            "'under_review', 'submitted', 'resolved', 'dismissed')",
            name="status_valid",
        ),
    )
    op.create_index("ix_reports_tenant_id", "reports", ["tenant_id"])
    op.create_index("ix_reports_review_id", "reports", ["review_id"])
    op.create_index("ix_reports_client_id", "reports", ["client_id"])
    op.create_index("ix_reports_location_id", "reports", ["location_id"])
    op.create_index("ix_reports_policy_rule_id", "reports", ["policy_rule_id"])
    op.create_index("ix_reports_created_by_user_id", "reports", ["created_by_user_id"])
    op.create_index("ix_reports_approved_by_user_id", "reports", ["approved_by_user_id"])
    op.create_index("ix_reports_tenant_status", "reports", ["tenant_id", "status"])

    # 14. `report_events`
    op.create_table(
        "report_events",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_report_events_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "reports.id", ondelete="CASCADE", name="fk_report_events_report_id_reports"
            ),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_report_events_actor_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("from_status", sa.Text(), nullable=True),
        sa.Column("to_status", sa.Text(), nullable=True),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_report_events_tenant_id", "report_events", ["tenant_id"])
    op.create_index("ix_report_events_report_id", "report_events", ["report_id"])
    op.create_index("ix_report_events_actor_user_id", "report_events", ["actor_user_id"])
    op.create_index(
        "ix_report_events_tenant_created", "report_events", ["tenant_id", "created_at"]
    )

    # 15. `responses`
    op.create_table(
        "responses",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_responses_tenant_id_tenants"),
            nullable=False,
        ),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("reviews.id", ondelete="CASCADE", name="fk_responses_review_id_reviews"),
            nullable=False,
        ),
        sa.Column(
            "author_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_responses_author_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column(
            "approved_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id", ondelete="SET NULL", name="fk_responses_approved_by_user_id_users"
            ),
            nullable=True,
        ),
        sa.Column("tone", sa.Text(), nullable=False, server_default=sa.text("'professional'")),
        sa.Column("draft_body", sa.Text(), nullable=False),
        sa.Column("published_body", sa.Text(), nullable=True),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'approved', 'published', 'archived')", name="status_valid"
        ),
    )
    op.create_index("ix_responses_tenant_id", "responses", ["tenant_id"])
    op.create_index("ix_responses_review_id", "responses", ["review_id"])
    op.create_index("ix_responses_author_user_id", "responses", ["author_user_id"])
    op.create_index("ix_responses_approved_by_user_id", "responses", ["approved_by_user_id"])

    # 16. `subscriptions`
    op.create_table(
        "subscriptions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_subscriptions_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column("plan_tier", sa.Text(), nullable=False, server_default=sa.text("'starter'")),
        sa.Column("billing_cycle", sa.Text(), nullable=False, server_default=sa.text("'monthly'")),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'trialing'")),
        sa.Column("monthly_price_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("location_limit", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("seat_limit", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("ai_analysis_limit", sa.Integer(), nullable=False, server_default="500"),
        sa.Column("current_period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("current_period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column("external_customer_id", sa.Text(), nullable=True),
        sa.Column("external_subscription_id", sa.Text(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint("tenant_id", name="uq_subscriptions_tenant_id"),
        sa.CheckConstraint(
            "status IN ('trialing', 'active', 'past_due', 'canceled')", name="status_valid"
        ),
    )
    op.create_index("ix_subscriptions_tenant_id", "subscriptions", ["tenant_id"])
    op.create_index("ix_subscriptions_status", "subscriptions", ["status"])

    # 17. `usage_records`
    op.create_table(
        "usage_records",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_usage_records_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column("metric_name", sa.Text(), nullable=False),
        sa.Column("quantity", sa.BigInteger(), nullable=False),
        sa.Column("unit", sa.Text(), nullable=False, server_default=sa.text("'count'")),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "recorded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_usage_records_tenant_id", "usage_records", ["tenant_id"])
    op.create_index(
        "ix_usage_records_tenant_metric_period",
        "usage_records",
        ["tenant_id", "metric_name", "period_start"],
    )

    # 18. `notifications`
    op.create_table(
        "notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id", ondelete="CASCADE", name="fk_notifications_tenant_id_tenants"
            ),
            nullable=False,
        ),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="SET NULL", name="fk_notifications_user_id_users"),
            nullable=True,
        ),
        sa.Column("channel", sa.Text(), nullable=False, server_default=sa.text("'in_app'")),
        sa.Column("recipient", sa.Text(), nullable=False),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'queued'")),
        sa.Column(
            "adapter_mode", sa.Text(), nullable=False, server_default=sa.text("'dev_adapter'")
        ),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.CheckConstraint("channel IN ('email', 'webhook', 'in_app')", name="channel_valid"),
    )
    op.create_index("ix_notifications_tenant_id", "notifications", ["tenant_id"])
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    op.create_index(
        "ix_notifications_tenant_created", "notifications", ["tenant_id", "created_at"]
    )

    # 19. Enhance `audit_logs` (outcome, user_agent, nullable tenant_id for pre-tenant auth logs)
    op.alter_column(
        "audit_logs", "tenant_id", existing_type=postgresql.UUID(as_uuid=True), nullable=True
    )
    op.alter_column(
        "audit_logs",
        "resource_id",
        existing_type=postgresql.UUID(as_uuid=True),
        type_=sa.Text(),
        postgresql_using="resource_id::text",
        nullable=True,
    )
    op.add_column(
        "audit_logs",
        sa.Column("outcome", sa.Text(), nullable=False, server_default=sa.text("'success'")),
    )
    op.add_column("audit_logs", sa.Column("user_agent", sa.Text(), nullable=True))
    op.create_index("ix_audit_logs_tenant_id", "audit_logs", ["tenant_id"])
    op.execute(
        "ALTER TABLE audit_logs ADD CONSTRAINT ck_audit_logs_outcome_valid "
        "CHECK (outcome IN ('success', 'denied', 'failure'))"
    )

    # 20. Attach updated_at triggers on new timestamped tables
    for table_name in TIMESTAMPED_NEW_TABLES:
        op.execute(
            f"""
            CREATE TRIGGER trg_{table_name}_updated_at
            BEFORE UPDATE ON {table_name}
            FOR EACH ROW
            EXECUTE FUNCTION set_updated_at()
            """
        )

    # 21. Enable & FORCE PostgreSQL Row-Level Security on ALL tenant-owned tables
    op.execute("DROP POLICY IF EXISTS tenants_isolation_policy ON tenants")
    op.execute(
        """
        CREATE POLICY tenants_select_policy ON tenants
          FOR SELECT
          USING (
            (SELECT app_is_super_admin())
            OR id = (SELECT app_current_tenant_id())
            OR EXISTS (
              SELECT 1 FROM tenant_members tm
              WHERE tm.tenant_id = tenants.id
                AND tm.user_id = (SELECT app_current_user_id())
                AND tm.status = 'active'
            )
          )
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_insert_policy ON tenants
          FOR INSERT
          WITH CHECK (
            (SELECT app_is_super_admin())
            OR (SELECT app_current_user_id()) IS NOT NULL
          )
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_modify_policy ON tenants
          FOR UPDATE
          USING (
            (SELECT app_is_super_admin())
            OR id = (SELECT app_current_tenant_id())
          )
          WITH CHECK (
            (SELECT app_is_super_admin())
            OR id = (SELECT app_current_tenant_id())
          )
        """
    )
    op.execute(
        """
        CREATE POLICY tenants_delete_policy ON tenants
          FOR DELETE
          USING (
            (SELECT app_is_super_admin())
            OR id = (SELECT app_current_tenant_id())
          )
        """
    )

    # `tenant_members`: users can read their own memberships during login/switching;
    # tenant writes strictly enforce active tenant_id
    op.execute("ALTER TABLE tenant_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tenant_members FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tenant_members_select_policy ON tenant_members
          FOR SELECT
          USING (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
            OR user_id = (SELECT app_current_user_id())
          )
        """
    )
    op.execute(
        """
        CREATE POLICY tenant_members_write_policy ON tenant_members
          FOR ALL
          USING (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
          )
          WITH CHECK (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )

    for table_name in STRICT_RLS_NEW_TABLES:
        if table_name == "tenant_members":
            continue
        op.execute(f"ALTER TABLE {table_name} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table_name} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table_name}_tenant_isolation_policy ON {table_name}
              FOR ALL
              USING (
                (SELECT app_is_super_admin())
                OR tenant_id = (SELECT app_current_tenant_id())
              )
              WITH CHECK (
                (SELECT app_is_super_admin())
                OR tenant_id = (SELECT app_current_tenant_id())
              )
            """
        )

    # Policy rules: tenants can read global system rules (tenant_id IS NULL) and manage their own
    op.execute("ALTER TABLE policy_rules ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE policy_rules FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY policy_rules_select_policy ON policy_rules
          FOR SELECT
          USING (
            (SELECT app_is_super_admin())
            OR tenant_id IS NULL
            OR tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )
    op.execute(
        """
        CREATE POLICY policy_rules_write_policy ON policy_rules
          FOR ALL
          USING (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
          )
          WITH CHECK (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )

    # Audit logs: tenant sees own tenant logs; SUPER_ADMIN sees platform-wide logs; inserts permitted
    op.execute("DROP POLICY IF EXISTS audit_logs_tenant_isolation_policy ON audit_logs")
    op.execute(
        """
        CREATE POLICY audit_logs_select_policy ON audit_logs
          FOR SELECT
          USING (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )
    op.execute(
        """
        CREATE POLICY audit_logs_insert_policy ON audit_logs
          FOR INSERT
          WITH CHECK (
            (SELECT app_is_super_admin())
            OR tenant_id IS NULL
            OR tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )

    # 22. Least-privilege runtime grants for `reviewguard_app`
    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reviewguard_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE
              user_sessions, auth_tokens, tenant_members, clients, integrations,
              reviews, review_analysis, evidence, policy_rules, reports,
              responses, subscriptions, usage_records, notifications
            TO reviewguard_app;
            GRANT SELECT, INSERT ON TABLE report_events, audit_logs TO reviewguard_app;
            GRANT EXECUTE ON FUNCTION app_is_super_admin(), app_current_user_id() TO reviewguard_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS audit_logs_insert_policy ON audit_logs")
    op.execute("DROP POLICY IF EXISTS audit_logs_select_policy ON audit_logs")
    op.execute("DROP POLICY IF EXISTS policy_rules_write_policy ON policy_rules")
    op.execute("DROP POLICY IF EXISTS policy_rules_select_policy ON policy_rules")

    for table_name in reversed(STRICT_RLS_NEW_TABLES):
        if table_name == "tenant_members":
            op.execute("DROP POLICY IF EXISTS tenant_members_write_policy ON tenant_members")
            op.execute("DROP POLICY IF EXISTS tenant_members_select_policy ON tenant_members")
        else:
            op.execute(
                f"DROP POLICY IF EXISTS {table_name}_tenant_isolation_policy ON {table_name}"
            )
        op.execute(f"ALTER TABLE {table_name} DISABLE ROW LEVEL SECURITY")

    op.execute("DROP POLICY IF EXISTS tenants_delete_policy ON tenants")
    op.execute("DROP POLICY IF EXISTS tenants_modify_policy ON tenants")
    op.execute("DROP POLICY IF EXISTS tenants_insert_policy ON tenants")
    op.execute("DROP POLICY IF EXISTS tenants_select_policy ON tenants")

    for table_name in reversed(TIMESTAMPED_NEW_TABLES):
        op.execute(f"DROP TRIGGER IF EXISTS trg_{table_name}_updated_at ON {table_name}")

    for table_name in (
        "notifications",
        "usage_records",
        "subscriptions",
        "responses",
        "report_events",
        "reports",
        "policy_rules",
        "evidence",
        "review_analysis",
        "reviews",
        "integrations",
        "clients",
        "tenant_members",
        "auth_tokens",
        "user_sessions",
    ):
        op.drop_table(table_name)

    op.drop_index("ix_locations_tenant_client", table_name="locations")
    op.drop_index("ix_locations_client_id", table_name="locations")
    op.drop_column("locations", "client_id")
    op.drop_index("ix_tenants_parent_tenant_id", table_name="tenants")
    op.drop_column("tenants", "white_label_settings")
    op.drop_column("tenants", "parent_tenant_id")
    op.drop_index("ix_users_google_signin_sub", table_name="users")
    op.drop_constraint("uq_users_google_signin_sub", "users", type_="unique")
    for col in (
        "deleted_at",
        "timezone",
        "avatar_url",
        "google_signin_sub",
        "is_super_admin",
        "email_verified_at",
        "email_verified",
        "password_hash",
    ):
        op.drop_column("users", col)

    op.execute("DROP FUNCTION IF EXISTS app_current_user_id()")
    op.execute("DROP FUNCTION IF EXISTS app_is_super_admin()")
