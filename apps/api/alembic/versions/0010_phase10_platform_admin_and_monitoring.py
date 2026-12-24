"""Phase 10 Platform Administration: AI Prompts, Policy Versioning, Support Tickets & Operational Alerts.

Revision ID: 0010_phase10_platform_admin_and_monitoring
Revises: 0009_phase9_billing_and_subscriptions
Create Date: 2026-12-24 23:00:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0010_phase10_platform_admin_and_monitoring"
down_revision: str | Sequence[str] | None = "0009_phase9_billing_and_subscriptions"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. AI Prompt Versions (`ai_prompt_versions`)
    op.create_table(
        "ai_prompt_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column("prompt_key", sa.Text(), nullable=False),
        sa.Column("version", sa.Text(), nullable=False),
        sa.Column(
            "model_name",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'gemini-2.5-flash'"),
        ),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column(
            "change_notes", sa.Text(), nullable=False, server_default=sa.text("''")
        ),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default=sa.text("'draft'")
        ),
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_ai_prompt_versions_created_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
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
            "prompt_key", "version", name="uq_ai_prompt_versions_key_ver"
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'active', 'archived')",
            name="ck_ai_prompt_versions_status_valid",
        ),
    )
    op.create_index(
        "ix_ai_prompt_versions_created_by_user_id",
        "ai_prompt_versions",
        ["created_by_user_id"],
    )
    op.create_index(
        "ix_ai_prompt_versions_key_status",
        "ai_prompt_versions",
        ["prompt_key", "status"],
    )

    # 2. Policy Rule Versions (`policy_rule_versions`)
    op.create_table(
        "policy_rule_versions",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column("catalog_version", sa.Text(), nullable=False),
        sa.Column(
            "platform",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'google_business_profile'"),
        ),
        sa.Column("rule_code", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("policy_excerpt", sa.Text(), nullable=False),
        sa.Column("official_url", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default=sa.text("'draft'")
        ),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_policy_rule_versions_created_by_user_id_users",
            ),
            nullable=True,
        ),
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
        sa.UniqueConstraint(
            "catalog_version",
            "platform",
            "rule_code",
            name="uq_policy_rule_versions_cat_plat_code",
        ),
        sa.CheckConstraint(
            "status IN ('draft', 'published', 'deprecated')",
            name="ck_policy_rule_versions_status_valid",
        ),
    )
    op.create_index(
        "ix_policy_rule_versions_created_by_user_id",
        "policy_rule_versions",
        ["created_by_user_id"],
    )
    op.create_index(
        "ix_policy_rule_versions_catalog_status",
        "policy_rule_versions",
        ["catalog_version", "status"],
    )

    # 3. Tenant-Isolated Support Tickets (`support_tickets`)
    op.create_table(
        "support_tickets",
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
                name="fk_support_tickets_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column("ticket_number", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "created_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_support_tickets_created_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column(
            "assigned_admin_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_support_tickets_assigned_admin_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("subject", sa.Text(), nullable=False),
        sa.Column(
            "category",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'general'"),
        ),
        sa.Column(
            "priority",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'medium'"),
        ),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default=sa.text("'open'")
        ),
        sa.Column("summary", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("resolution_summary", sa.Text(), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
            "category IN ('billing', 'integration', 'ai_quality', 'security', 'agency', 'general')",
            name="ck_support_tickets_category_valid",
        ),
        sa.CheckConstraint(
            "priority IN ('low', 'medium', 'high', 'critical')",
            name="ck_support_tickets_priority_valid",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'in_progress', 'waiting_customer', 'resolved', 'closed')",
            name="ck_support_tickets_status_valid",
        ),
    )
    op.create_index("ix_support_tickets_tenant_id", "support_tickets", ["tenant_id"])
    op.create_index(
        "ix_support_tickets_created_by_user_id",
        "support_tickets",
        ["created_by_user_id"],
    )
    op.create_index(
        "ix_support_tickets_assigned_admin_user_id",
        "support_tickets",
        ["assigned_admin_user_id"],
    )
    op.create_index(
        "ix_support_tickets_status_priority", "support_tickets", ["status", "priority"]
    )

    # 4. Operational Alerts (`operational_alerts`)
    op.create_table(
        "operational_alerts",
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
                ondelete="SET NULL",
                name="fk_operational_alerts_tenant_id_tenants",
            ),
            nullable=True,
        ),
        sa.Column(
            "acknowledged_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_operational_alerts_acknowledged_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("alert_code", sa.Text(), nullable=False),
        sa.Column("category", sa.Text(), nullable=False),
        sa.Column(
            "severity",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'warning'"),
        ),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default=sa.text("'open'")
        ),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("metric_value", sa.Numeric(14, 4), nullable=True),
        sa.Column("threshold_value", sa.Numeric(14, 4), nullable=True),
        sa.Column(
            "metadata",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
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
            "category IN ('infrastructure', 'google_api', 'gemini_api', 'sync_failure', "
            "'ai_latency', 'queue_backlog', 'cost_anomaly', 'security')",
            name="ck_operational_alerts_category_valid",
        ),
        sa.CheckConstraint(
            "severity IN ('info', 'warning', 'critical')",
            name="ck_operational_alerts_severity_valid",
        ),
        sa.CheckConstraint(
            "status IN ('open', 'acknowledged', 'resolved')",
            name="ck_operational_alerts_status_valid",
        ),
    )
    op.create_index(
        "ix_operational_alerts_tenant_id", "operational_alerts", ["tenant_id"]
    )
    op.create_index(
        "ix_operational_alerts_acknowledged_by_user_id",
        "operational_alerts",
        ["acknowledged_by_user_id"],
    )
    op.create_index(
        "ix_operational_alerts_status_severity",
        "operational_alerts",
        ["status", "severity"],
    )
    op.create_index(
        "ix_operational_alerts_code_status",
        "operational_alerts",
        ["alert_code", "status"],
    )

    # 5. Enforce Row-Level Security on support_tickets and operational_alerts
    op.execute('ALTER TABLE "support_tickets" ENABLE ROW LEVEL SECURITY;')
    op.execute('ALTER TABLE "support_tickets" FORCE ROW LEVEL SECURITY;')
    op.execute(
        """
        CREATE POLICY "support_tickets_tenant_isolation" ON "support_tickets"
        USING (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
        )
        WITH CHECK (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
        );
        """
    )

    op.execute('ALTER TABLE "operational_alerts" ENABLE ROW LEVEL SECURITY;')
    op.execute('ALTER TABLE "operational_alerts" FORCE ROW LEVEL SECURITY;')
    op.execute(
        """
        CREATE POLICY "operational_alerts_super_admin_only" ON "operational_alerts"
        USING ((SELECT app_is_super_admin()))
        WITH CHECK ((SELECT app_is_super_admin()));
        """
    )


def downgrade() -> None:
    op.drop_table("operational_alerts")
    op.drop_table("support_tickets")
    op.drop_table("policy_rule_versions")
    op.drop_table("ai_prompt_versions")
