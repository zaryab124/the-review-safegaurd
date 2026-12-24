"""Phase 3 Google Business Profile integration fields, data origin separation, and sync_runs monitoring.

Revision ID: 0003_phase3_gbp_integration
Revises: 0002_phase2_auth_domain
Create Date: 2026-12-24 12:30:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003_phase3_gbp_integration"
down_revision: str | Sequence[str] | None = "0002_phase2_auth_domain"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend `locations` for GBP account/location linkage, verification state, summaries, & watermarks
    op.add_column(
        "locations",
        sa.Column(
            "integration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "integrations.id", ondelete="SET NULL", name="fk_locations_integration_id_integrations"
            ),
            nullable=True,
        ),
    )
    op.add_column("locations", sa.Column("google_account_name", sa.Text(), nullable=True))
    op.add_column("locations", sa.Column("google_location_id", sa.Text(), nullable=True))
    op.add_column(
        "locations",
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.add_column(
        "locations",
        sa.Column(
            "verification_status", sa.Text(), nullable=False, server_default=sa.text("'unknown'")
        ),
    )
    op.add_column(
        "locations",
        sa.Column("data_origin", sa.Text(), nullable=False, server_default=sa.text("'manual'")),
    )
    op.add_column(
        "locations", sa.Column("review_average_rating", sa.Numeric(3, 2), nullable=True)
    )
    op.add_column(
        "locations",
        sa.Column("review_total_count", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "locations", sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column(
        "locations",
        sa.Column("last_incremental_watermark", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_locations_integration_id", "locations", ["integration_id"])
    op.create_index(
        "ix_locations_tenant_google_loc", "locations", ["tenant_id", "google_location_id"]
    )
    op.execute(
        "ALTER TABLE locations ADD CONSTRAINT ck_locations_data_origin_valid "
        "CHECK (data_origin IN ('google_gbp', 'mock_provider', 'csv_import', 'manual'))"
    )

    # 2. Extend `integrations` for reauthorization state, revocation, origin, and error monitoring
    op.add_column(
        "integrations",
        sa.Column(
            "data_origin", sa.Text(), nullable=False, server_default=sa.text("'mock_provider'")
        ),
    )
    op.add_column("integrations", sa.Column("last_error", sa.Text(), nullable=True))
    op.execute("ALTER TABLE integrations DROP CONSTRAINT IF EXISTS ck_integrations_status_valid")
    op.execute(
        """
        ALTER TABLE integrations ADD CONSTRAINT ck_integrations_status_valid CHECK (
          status IN ('connected', 'disconnected', 'error', 'dev_adapter', 'reauth_required', 'revoked')
        )
        """
    )
    op.execute(
        "ALTER TABLE integrations ADD CONSTRAINT ck_integrations_data_origin_valid "
        "CHECK (data_origin IN ('google_gbp', 'mock_provider', 'csv_import', 'manual'))"
    )

    # 3. Extend `reviews` for Google IDs, nullable reviewer name, owner reply & moderation status, data_origin
    op.alter_column("reviews", "reviewer_name", existing_type=sa.Text(), nullable=True)
    op.add_column("reviews", sa.Column("google_review_id", sa.Text(), nullable=True))
    op.add_column("reviews", sa.Column("google_location_id", sa.Text(), nullable=True))
    op.add_column(
        "reviews", sa.Column("external_updated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("reviews", sa.Column("owner_reply_text", sa.Text(), nullable=True))
    op.add_column(
        "reviews", sa.Column("owner_reply_updated_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("reviews", sa.Column("reply_moderation_status", sa.Text(), nullable=True))
    op.add_column(
        "reviews",
        sa.Column("data_origin", sa.Text(), nullable=False, server_default=sa.text("'google_gbp'")),
    )
    op.add_column(
        "reviews", sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_reviews_tenant_origin", "reviews", ["tenant_id", "data_origin"])
    op.create_index(
        "ix_reviews_tenant_google_ids",
        "reviews",
        ["tenant_id", "google_location_id", "google_review_id"],
    )
    op.execute(
        "ALTER TABLE reviews ADD CONSTRAINT ck_reviews_data_origin_valid "
        "CHECK (data_origin IN ('google_gbp', 'mock_provider', 'csv_import', 'manual'))"
    )

    # 4. Create `sync_runs` for background & failed-sync monitoring
    op.create_table(
        "sync_runs",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column(
            "tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE", name="fk_sync_runs_tenant_id_tenants"),
            nullable=False,
        ),
        sa.Column(
            "integration_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "integrations.id",
                ondelete="SET NULL",
                name="fk_sync_runs_integration_id_integrations",
            ),
            nullable=True,
        ),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "locations.id", ondelete="CASCADE", name="fk_sync_runs_location_id_locations"
            ),
            nullable=True,
        ),
        sa.Column(
            "sync_mode", sa.Text(), nullable=False, server_default=sa.text("'incremental'")
        ),
        sa.Column(
            "data_origin", sa.Text(), nullable=False, server_default=sa.text("'mock_provider'")
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'running'")),
        sa.Column("pages_fetched", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reviews_created", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("reviews_updated", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("replies_synced", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("rate_limit_hits", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_page_token", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column(
            "started_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "sync_mode IN ('initial', 'scheduled', 'incremental', 'manual', 'csv_import')",
            name="sync_mode_valid",
        ),
        sa.CheckConstraint(
            "data_origin IN ('google_gbp', 'mock_provider', 'csv_import')",
            name="data_origin_valid",
        ),
        sa.CheckConstraint(
            "status IN ('running', 'succeeded', 'partial_failure', 'failed', "
            "'rate_limited', 'reauth_required')",
            name="status_valid",
        ),
    )
    op.create_index("ix_sync_runs_tenant_id", "sync_runs", ["tenant_id"])
    op.create_index("ix_sync_runs_integration_id", "sync_runs", ["integration_id"])
    op.create_index("ix_sync_runs_location_id", "sync_runs", ["location_id"])
    op.create_index("ix_sync_runs_tenant_started", "sync_runs", ["tenant_id", "started_at"])

    # 5. Enable & FORCE PostgreSQL RLS on `sync_runs` + grant least-privilege access
    op.execute("ALTER TABLE sync_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE sync_runs FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY sync_runs_tenant_isolation_policy ON sync_runs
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

    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reviewguard_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE sync_runs TO reviewguard_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS sync_runs_tenant_isolation_policy ON sync_runs")
    op.execute("ALTER TABLE sync_runs DISABLE ROW LEVEL SECURITY")
    op.drop_table("sync_runs")

    op.execute("ALTER TABLE reviews DROP CONSTRAINT IF EXISTS ck_reviews_data_origin_valid")
    op.drop_index("ix_reviews_tenant_google_ids", table_name="reviews")
    op.drop_index("ix_reviews_tenant_origin", table_name="reviews")
    for col in (
        "last_synced_at",
        "data_origin",
        "reply_moderation_status",
        "owner_reply_updated_at",
        "owner_reply_text",
        "external_updated_at",
        "google_location_id",
        "google_review_id",
    ):
        op.drop_column("reviews", col)

    op.execute("ALTER TABLE integrations DROP CONSTRAINT IF EXISTS ck_integrations_data_origin_valid")
    op.drop_column("integrations", "last_error")
    op.drop_column("integrations", "data_origin")

    op.execute("ALTER TABLE locations DROP CONSTRAINT IF EXISTS ck_locations_data_origin_valid")
    op.drop_index("ix_locations_tenant_google_loc", table_name="locations")
    op.drop_index("ix_locations_integration_id", table_name="locations")
    for col in (
        "last_incremental_watermark",
        "last_synced_at",
        "review_total_count",
        "review_average_rating",
        "data_origin",
        "verification_status",
        "is_verified",
        "google_location_id",
        "google_account_name",
        "integration_id",
    ):
        op.drop_column("locations", col)
