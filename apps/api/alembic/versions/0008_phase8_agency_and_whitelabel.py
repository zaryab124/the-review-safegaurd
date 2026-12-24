"""Phase 8 Agency Management, Client Invitations, Client Access Grants, and White-Label Eligibility.

Revision ID: 0008_phase8_agency_and_whitelabel
Revises: 0007_phase7_analytics_schedules
Create Date: 2026-12-24 21:00:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008_phase8_agency_and_whitelabel"
down_revision: str | Sequence[str] | None = "0007_phase7_analytics_schedules"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend `subscriptions` with white-label plan eligibility & client_limit
    op.add_column(
        "subscriptions",
        sa.Column(
            "white_label_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "client_limit",
            sa.Integer(),
            nullable=False,
            server_default="1",
        ),
    )

    # 2. Create `client_invitations` (agency -> client owner onboarding)
    op.create_table(
        "client_invitations",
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
                name="fk_client_invitations_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "clients.id",
                ondelete="CASCADE",
                name="fk_client_invitations_client_id_clients",
            ),
            nullable=False,
        ),
        sa.Column(
            "invited_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_client_invitations_invited_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("invited_email", sa.Text(), nullable=False),
        sa.Column(
            "invited_role",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'BUSINESS_OWNER'"),
        ),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "requested_google_scopes",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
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
            "status IN ('pending', 'accepted', 'revoked', 'expired')",
            name="status_valid",
        ),
        sa.CheckConstraint(
            "invited_role IN ('BUSINESS_OWNER', 'BUSINESS_MANAGER', 'ANALYST')",
            name="invited_role_valid",
        ),
    )
    op.create_index("ix_client_invitations_tenant_id", "client_invitations", ["tenant_id"])
    op.create_index("ix_client_invitations_client_id", "client_invitations", ["client_id"])
    op.create_index(
        "ix_client_invitations_invited_by_user_id",
        "client_invitations",
        ["invited_by_user_id"],
    )
    op.create_index(
        "ix_client_invitations_tenant_status",
        "client_invitations",
        ["tenant_id", "status"],
    )

    # 3. Create `client_access_grants` (client-owner controlled agency consent boundaries)
    op.create_table(
        "client_access_grants",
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
                name="fk_client_access_grants_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "client_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "clients.id",
                ondelete="CASCADE",
                name="fk_client_access_grants_client_id_clients",
            ),
            nullable=False,
        ),
        sa.Column(
            "client_tenant_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "tenants.id",
                ondelete="CASCADE",
                name="fk_client_access_grants_client_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "granted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_client_access_grants_granted_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column(
            "allow_read_reviews", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "allow_ai_analysis", sa.Boolean(), nullable=False, server_default=sa.text("true")
        ),
        sa.Column(
            "allow_draft_responses",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "allow_publish_google_replies",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "allow_manage_google_integrations",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "allow_export_reports",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "is_revoked", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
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
            "tenant_id", "client_id", name="uq_client_access_grants_agency_client"
        ),
    )
    op.create_index("ix_client_access_grants_tenant_id", "client_access_grants", ["tenant_id"])
    op.create_index("ix_client_access_grants_client_id", "client_access_grants", ["client_id"])
    op.create_index(
        "ix_client_access_grants_client_tenant_id",
        "client_access_grants",
        ["client_tenant_id"],
    )
    op.create_index(
        "ix_client_access_grants_granted_by_user_id",
        "client_access_grants",
        ["granted_by_user_id"],
    )

    # 4. Enable & FORCE PostgreSQL RLS + InitPlan-cached policies + least-privilege grants
    op.execute("ALTER TABLE client_invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE client_invitations FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY client_invitations_tenant_isolation_policy ON client_invitations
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

    # For client_access_grants: BOTH the agency tenant AND the sovereign client tenant can read
    # their shared grant, while writes are strictly controlled by client_tenant_id or super_admin!
    op.execute("ALTER TABLE client_access_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE client_access_grants FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY client_access_grants_read_policy ON client_access_grants
          FOR SELECT
          USING (
            (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
            OR client_tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )
    op.execute(
        """
        CREATE POLICY client_access_grants_write_policy ON client_access_grants
          FOR ALL
          USING (
            (SELECT app_is_super_admin())
            OR client_tenant_id = (SELECT app_current_tenant_id())
          )
          WITH CHECK (
            (SELECT app_is_super_admin())
            OR client_tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'reviewguard_app') THEN
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE client_invitations, client_access_grants TO reviewguard_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS client_access_grants_write_policy ON client_access_grants")
    op.execute("DROP POLICY IF EXISTS client_access_grants_read_policy ON client_access_grants")
    op.execute("ALTER TABLE client_access_grants DISABLE ROW LEVEL SECURITY")
    op.drop_table("client_access_grants")

    op.execute("DROP POLICY IF EXISTS client_invitations_tenant_isolation_policy ON client_invitations")
    op.execute("ALTER TABLE client_invitations DISABLE ROW LEVEL SECURITY")
    op.drop_table("client_invitations")

    op.drop_column("subscriptions", "client_limit")
    op.drop_column("subscriptions", "white_label_enabled")
