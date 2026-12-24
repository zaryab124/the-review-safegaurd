"""Phase 7 Scheduled Analytics Reporting Summaries (`analytics_report_schedules`) with RLS.

Revision ID: 0007_phase7_analytics_schedules
Revises: 0006_phase6_response_studio
Create Date: 2026-12-24 19:30:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0007_phase7_analytics_schedules"
down_revision: str | Sequence[str] | None = "0006_phase6_response_studio"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "analytics_report_schedules",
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
                "tenants.id",
                ondelete="CASCADE",
                name="fk_analytics_report_schedules_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "clients.id",
                ondelete="CASCADE",
                name="fk_analytics_report_schedules_client_id_clients",
            ),
            nullable=True,
        ),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "locations.id",
                ondelete="CASCADE",
                name="fk_analytics_report_schedules_location_id_locations",
            ),
            nullable=True,
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_analytics_report_schedules_created_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("cadence", sa.Text(), nullable=False, server_default=sa.text("'weekly'")),
        sa.Column(
            "export_format", sa.Text(), nullable=False, server_default=sa.text("'pdf'")
        ),
        sa.Column(
            "recipients",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("next_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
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
            "cadence IN ('daily', 'weekly', 'monthly')",
            name="cadence_valid",
        ),
        sa.CheckConstraint(
            "export_format IN ('pdf', 'csv', 'both')",
            name="export_format_valid",
        ),
    )

    op.create_index(
        "ix_analytics_report_schedules_tenant_id",
        "analytics_report_schedules",
        ["tenant_id"],
    )
    op.create_index(
        "ix_analytics_report_schedules_client_id",
        "analytics_report_schedules",
        ["client_id"],
    )
    op.create_index(
        "ix_analytics_report_schedules_location_id",
        "analytics_report_schedules",
        ["location_id"],
    )
    op.create_index(
        "ix_analytics_report_schedules_created_by_user_id",
        "analytics_report_schedules",
        ["created_by_user_id"],
    )
    op.create_index(
        "ix_analytics_report_schedules_active_next_run",
        "analytics_report_schedules",
        ["is_active", "next_run_at"],
    )

    op.execute("ALTER TABLE analytics_report_schedules ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE analytics_report_schedules FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY analytics_report_schedules_tenant_isolation_policy ON analytics_report_schedules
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
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE analytics_report_schedules TO reviewguard_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute(
        "DROP POLICY IF EXISTS analytics_report_schedules_tenant_isolation_policy "
        "ON analytics_report_schedules"
    )
    op.execute("ALTER TABLE analytics_report_schedules DISABLE ROW LEVEL SECURITY")
    op.drop_table("analytics_report_schedules")
