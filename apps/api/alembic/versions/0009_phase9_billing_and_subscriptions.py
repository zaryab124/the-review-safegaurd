"""Phase 9 SaaS Billing, Configurable Plans, Invoices, Verified Webhooks & Idempotency Keys.

Revision ID: 0009_phase9_billing_and_subscriptions
Revises: 0008_phase8_agency_and_whitelabel
Create Date: 2026-12-24 22:00:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009_phase9_billing_and_subscriptions"
down_revision: str | Sequence[str] | None = "0008_phase8_agency_and_whitelabel"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend `subscriptions` with Phase 9 lifecycle, payment status & quota columns
    op.add_column(
        "subscriptions",
        sa.Column(
            "payment_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'trialing'"),
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "provider_name",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'test_gateway'"),
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "currency", sa.Text(), nullable=False, server_default=sa.text("'USD'")
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "annual_price_cents",
            sa.BigInteger(),
            nullable=False,
            server_default="47000",
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column("business_limit", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "review_sync_limit", sa.Integer(), nullable=False, server_default="1000"
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "evidence_storage_limit_mb",
            sa.Integer(),
            nullable=False,
            server_default="250",
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "report_generation_limit",
            sa.Integer(),
            nullable=False,
            server_default="20",
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column("trial_starts_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "subscriptions",
        sa.Column("trial_ends_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "subscriptions",
        sa.Column("canceled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "cancel_at_period_end",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column("grace_period_ends_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "failed_payment_count", sa.Integer(), nullable=False, server_default="0"
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column("last_payment_error", sa.Text(), nullable=True),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "custom_limits_override",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.create_index("ix_subscriptions_plan_tier", "subscriptions", ["plan_tier"])
    op.create_check_constraint(
        "ck_subscriptions_payment_status_valid",
        "subscriptions",
        "payment_status IN ('trialing', 'paid', 'pending', 'past_due', 'failed', 'canceled', 'refunded')",
    )

    # 2. Platform-admin configurable plan catalog (`billing_plans`)
    op.create_table(
        "billing_plans",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("generate_uuidv7()"),
        ),
        sa.Column("code", sa.Text(), nullable=False, unique=True),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "monthly_price_cents", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.Column(
            "annual_price_cents", sa.BigInteger(), nullable=False, server_default="0"
        ),
        sa.Column(
            "currency", sa.Text(), nullable=False, server_default=sa.text("'USD'")
        ),
        sa.Column(
            "is_custom_pricing",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("trial_days", sa.Integer(), nullable=False, server_default="14"),
        sa.Column("business_limit", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("location_limit", sa.Integer(), nullable=False, server_default="2"),
        sa.Column("client_limit", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("seat_limit", sa.Integer(), nullable=False, server_default="5"),
        sa.Column(
            "review_sync_limit", sa.Integer(), nullable=False, server_default="1000"
        ),
        sa.Column(
            "ai_analysis_limit", sa.Integer(), nullable=False, server_default="250"
        ),
        sa.Column(
            "monthly_ai_token_limit",
            sa.BigInteger(),
            nullable=False,
            server_default="500000",
        ),
        sa.Column(
            "monthly_ai_cost_limit_usd",
            sa.Numeric(10, 2),
            nullable=False,
            server_default="25.00",
        ),
        sa.Column(
            "evidence_storage_limit_mb",
            sa.Integer(),
            nullable=False,
            server_default="250",
        ),
        sa.Column(
            "report_generation_limit",
            sa.Integer(),
            nullable=False,
            server_default="20",
        ),
        sa.Column(
            "white_label_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")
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
    )
    op.create_index("ix_billing_plans_code", "billing_plans", ["code"])
    op.create_index(
        "ix_billing_plans_active_sort", "billing_plans", ["is_active", "sort_order"]
    )

    # Seed the 5 canonical subscription tiers
    op.execute(
        """
        INSERT INTO billing_plans (
            code, display_name, description, sort_order,
            monthly_price_cents, annual_price_cents, currency, is_custom_pricing, trial_days,
            business_limit, location_limit, client_limit, seat_limit,
            review_sync_limit, ai_analysis_limit, monthly_ai_token_limit,
            monthly_ai_cost_limit_usd, evidence_storage_limit_mb, report_generation_limit,
            white_label_enabled
        ) VALUES
        ('starter', 'Starter', 'One business and up to two monitored locations.', 1,
         4900, 47000, 'USD', false, 14, 1, 2, 1, 3, 1000, 250, 500000, 25.00, 250, 20, false),
        ('growth', 'Growth', 'Three businesses and up to ten monitored locations.', 2,
         14900, 143000, 'USD', false, 14, 3, 10, 3, 10, 10000, 1500, 3000000, 100.00, 2048, 150, false),
        ('professional', 'Professional', 'Ten businesses and up to thirty monitored locations.', 3,
         34900, 335000, 'USD', false, 14, 10, 30, 10, 25, 50000, 5000, 10000000, 250.00, 10240, 500, false),
        ('agency', 'Agency', 'Thirty managed clients, one hundred locations, and full white-labeling.', 4,
         69900, 671000, 'USD', false, 14, 30, 100, 30, 50, 200000, 15000, 30000000, 600.00, 51200, 2500, true),
        ('enterprise', 'Enterprise', 'Custom limits, dedicated SLAs, and negotiated pricing.', 5,
         0, 0, 'USD', true, 30, 100, 500, 100, 200, 1000000, 100000, 200000000, 2500.00, 204800, 25000, true)
        ON CONFLICT (code) DO NOTHING;
        """
    )

    # 3. Tenant-isolated invoice ledger (`billing_invoices`)
    op.create_table(
        "billing_invoices",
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
                name="fk_billing_invoices_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "subscription_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "subscriptions.id",
                ondelete="SET NULL",
                name="fk_billing_invoices_subscription_id_subscriptions",
            ),
            nullable=True,
        ),
        sa.Column("invoice_number", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "provider_name",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'test_gateway'"),
        ),
        sa.Column("external_invoice_id", sa.Text(), nullable=True),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default=sa.text("'open'")
        ),
        sa.Column(
            "billing_reason",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'subscription_create'"),
        ),
        sa.Column(
            "currency", sa.Text(), nullable=False, server_default=sa.text("'USD'")
        ),
        sa.Column("amount_due_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("amount_paid_cents", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("period_start", sa.DateTime(timezone=True), nullable=True),
        sa.Column("period_end", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "issued_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("failure_reason", sa.Text(), nullable=True),
        sa.Column("hosted_invoice_url", sa.Text(), nullable=True),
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
            "status IN ('draft', 'open', 'paid', 'payment_failed', 'void', 'refunded')",
            name="ck_billing_invoices_status_valid",
        ),
    )
    op.create_index("ix_billing_invoices_tenant_id", "billing_invoices", ["tenant_id"])
    op.create_index(
        "ix_billing_invoices_subscription_id", "billing_invoices", ["subscription_id"]
    )
    op.create_index(
        "ix_billing_invoices_tenant_issued",
        "billing_invoices",
        ["tenant_id", "issued_at"],
    )
    op.create_index(
        "ix_billing_invoices_provider_ext_id",
        "billing_invoices",
        ["provider_name", "external_invoice_id"],
    )

    # 4. Signed webhook audit & deduplication log (`billing_webhook_events`)
    op.create_table(
        "billing_webhook_events",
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
                name="fk_billing_webhook_events_tenant_id_tenants",
            ),
            nullable=True,
        ),
        sa.Column("provider_name", sa.Text(), nullable=False),
        sa.Column("external_event_id", sa.Text(), nullable=False),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("payload_sha256", sa.Text(), nullable=False),
        sa.Column(
            "signature_verified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "processing_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'received'"),
        ),
        sa.Column("error_detail", sa.Text(), nullable=True),
        sa.Column(
            "payload",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "provider_name",
            "external_event_id",
            name="uq_billing_webhook_events_provider_event",
        ),
        sa.CheckConstraint(
            "processing_status IN ('received', 'processed', 'duplicate_ignored', 'rejected_signature', 'failed')",
            name="ck_billing_webhook_events_processing_status_valid",
        ),
    )
    op.create_index(
        "ix_billing_webhook_events_tenant_id", "billing_webhook_events", ["tenant_id"]
    )
    op.create_index(
        "ix_billing_webhook_events_provider_type",
        "billing_webhook_events",
        ["provider_name", "event_type"],
    )
    op.create_index(
        "ix_billing_webhook_events_created_at", "billing_webhook_events", ["created_at"]
    )

    # 5. Tenant-scoped idempotency keys (`billing_idempotency_keys`)
    op.create_table(
        "billing_idempotency_keys",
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
                name="fk_billing_idempotency_keys_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column("operation", sa.Text(), nullable=False),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("request_hash", sa.Text(), nullable=False),
        sa.Column(
            "response_status_code", sa.Integer(), nullable=False, server_default="200"
        ),
        sa.Column(
            "response_body",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "operation",
            "idempotency_key",
            name="uq_billing_idempotency_tenant_op_key",
        ),
    )
    op.create_index(
        "ix_billing_idempotency_keys_tenant_id",
        "billing_idempotency_keys",
        ["tenant_id"],
    )
    op.create_index(
        "ix_billing_idempotency_keys_expires_at",
        "billing_idempotency_keys",
        ["expires_at"],
    )

    # 6. Enable & FORCE PostgreSQL Row-Level Security on strict tenant billing tables
    for tbl in ("billing_invoices", "billing_idempotency_keys"):
        op.execute(f'ALTER TABLE "{tbl}" ENABLE ROW LEVEL SECURITY;')
        op.execute(f'ALTER TABLE "{tbl}" FORCE ROW LEVEL SECURITY;')
        op.execute(
            f"""
            CREATE POLICY "{tbl}_tenant_isolation" ON "{tbl}"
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

    op.execute('ALTER TABLE "billing_webhook_events" ENABLE ROW LEVEL SECURITY;')
    op.execute('ALTER TABLE "billing_webhook_events" FORCE ROW LEVEL SECURITY;')
    op.execute(
        """
        CREATE POLICY "billing_webhook_events_tenant_read" ON "billing_webhook_events"
        FOR SELECT
        USING (
            (SELECT app_is_super_admin())
            OR (tenant_id IS NOT NULL AND tenant_id = (SELECT app_current_tenant_id()))
        );
        """
    )
    op.execute(
        """
        CREATE POLICY "billing_webhook_events_system_write" ON "billing_webhook_events"
        FOR INSERT
        WITH CHECK (true);
        """
    )


def downgrade() -> None:
    op.drop_table("billing_idempotency_keys")
    op.drop_table("billing_webhook_events")
    op.drop_table("billing_invoices")
    op.drop_table("billing_plans")
    op.drop_constraint("ck_subscriptions_payment_status_valid", "subscriptions", type_="check")
    op.drop_index("ix_subscriptions_plan_tier", table_name="subscriptions")
    for col in (
        "custom_limits_override",
        "last_payment_error",
        "failed_payment_count",
        "grace_period_ends_at",
        "cancel_at_period_end",
        "canceled_at",
        "trial_ends_at",
        "trial_starts_at",
        "report_generation_limit",
        "evidence_storage_limit_mb",
        "review_sync_limit",
        "business_limit",
        "annual_price_cents",
        "currency",
        "provider_name",
        "payment_status",
    ):
        op.drop_column("subscriptions", col)
