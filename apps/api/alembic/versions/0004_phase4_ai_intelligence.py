"""Phase 4 AI Review Intelligence Engine fields, tenant cost limits, and ai_evaluation_runs.

Revision ID: 0004_phase4_ai_intelligence
Revises: 0003_phase3_gbp_integration
Create Date: 2026-12-24 14:00:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase4_ai_intelligence"
down_revision: str | Sequence[str] | None = "0003_phase3_gbp_integration"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend `review_analysis` for 6-stage outputs, 3 independent scores, caching, history & tokens
    op.add_column(
        "review_analysis",
        sa.Column(
            "prompt_version",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'rg-intel-v1.1.0'"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "policy_catalog_version",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'google-gbp-policy-2026.1'"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "sentiment",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'neutral'"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "violation_likelihood",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "evidence_strength",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "model_confidence",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "recommended_action",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'HUMAN_REVIEW'"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "policy_references",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "supporting_evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "evidence_provenance",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "missing_evidence",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "stage_outputs",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "input_fingerprint",
            sa.Text(),
            nullable=False,
            server_default=sa.text("''"),
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column("prompt_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "review_analysis",
        sa.Column("completion_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "review_analysis",
        sa.Column("total_tokens", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "estimated_cost_usd",
            sa.Numeric(10, 6),
            nullable=False,
            server_default="0.000000",
        ),
    )
    op.add_column(
        "review_analysis",
        sa.Column("is_latest", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.add_column(
        "review_analysis",
        sa.Column(
            "auto_report_gate_passed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )

    op.create_index(
        "ix_review_analysis_cache_lookup",
        "review_analysis",
        ["tenant_id", "review_id", "input_fingerprint", "prompt_version"],
    )
    op.create_index(
        "ix_review_analysis_tenant_review_latest",
        "review_analysis",
        ["tenant_id", "review_id", "is_latest"],
    )
    op.execute(
        "ALTER TABLE review_analysis ADD CONSTRAINT ck_review_analysis_sentiment_valid "
        "CHECK (sentiment IN ('positive', 'neutral', 'negative', 'mixed'))"
    )
    op.execute(
        "ALTER TABLE review_analysis ADD CONSTRAINT ck_review_analysis_violation_likelihood_range "
        "CHECK (violation_likelihood >= 0 AND violation_likelihood <= 100)"
    )
    op.execute(
        "ALTER TABLE review_analysis ADD CONSTRAINT ck_review_analysis_evidence_strength_range "
        "CHECK (evidence_strength >= 0 AND evidence_strength <= 100)"
    )
    op.execute(
        "ALTER TABLE review_analysis ADD CONSTRAINT ck_review_analysis_model_confidence_range "
        "CHECK (model_confidence >= 0 AND model_confidence <= 100)"
    )
    op.execute(
        """
        ALTER TABLE review_analysis ADD CONSTRAINT ck_review_analysis_recommended_action_valid
        CHECK (
          recommended_action IN (
            'HUMAN_REVIEW',
            'REQUEST_MORE_EVIDENCE',
            'PREPARE_REPORT',
            'RESPOND_TO_REVIEW',
            'NO_ACTION',
            'ESCALATE_FOR_MANUAL_INVESTIGATION'
          )
        )
        """
    )

    # 2. Extend `subscriptions` with monthly AI cost & token limits per tenant
    op.add_column(
        "subscriptions",
        sa.Column(
            "monthly_ai_cost_limit_usd",
            sa.Numeric(10, 2),
            nullable=False,
            server_default="50.00",
        ),
    )
    op.add_column(
        "subscriptions",
        sa.Column(
            "monthly_ai_token_limit",
            sa.BigInteger(),
            nullable=False,
            server_default="2000000",
        ),
    )

    # 3. Create `ai_evaluation_runs` for versioned evaluation quality gating
    op.create_table(
        "ai_evaluation_runs",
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
                name="fk_ai_evaluation_runs_tenant_id_tenants",
            ),
            nullable=True,
        ),
        sa.Column(
            "triggered_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_ai_evaluation_runs_triggered_by_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column(
            "policy_catalog_version",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'google-gbp-policy-2026.1'"),
        ),
        sa.Column("model_name", sa.Text(), nullable=False),
        sa.Column(
            "adapter_mode",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'dev_adapter'"),
        ),
        sa.Column("dataset_version", sa.Text(), nullable=False),
        sa.Column("sample_count", sa.Integer(), nullable=False),
        sa.Column("precision", sa.Numeric(5, 4), nullable=False),
        sa.Column("recall", sa.Numeric(5, 4), nullable=False),
        sa.Column("f1_score", sa.Numeric(5, 4), nullable=False),
        sa.Column("false_positive_rate", sa.Numeric(5, 4), nullable=False),
        sa.Column("false_negative_rate", sa.Numeric(5, 4), nullable=False),
        sa.Column("category_accuracy", sa.Numeric(5, 4), nullable=False),
        sa.Column("expected_calibration_error", sa.Numeric(5, 4), nullable=False),
        sa.Column("brier_score", sa.Numeric(5, 4), nullable=False),
        sa.Column(
            "thresholds",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "category_breakdown",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "calibration_bins",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "gate_passed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column(
            "failed_gates",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column(
            "evaluated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("now()"),
        ),
    )
    op.create_index("ix_ai_evaluation_runs_tenant_id", "ai_evaluation_runs", ["tenant_id"])
    op.create_index(
        "ix_ai_evaluation_runs_triggered_by_user_id",
        "ai_evaluation_runs",
        ["triggered_by_user_id"],
    )
    op.create_index(
        "ix_ai_evaluation_runs_prompt_evaluated",
        "ai_evaluation_runs",
        ["prompt_version", "evaluated_at"],
    )

    # 4. Enable & FORCE PostgreSQL RLS on `ai_evaluation_runs` + least-privilege grants
    op.execute("ALTER TABLE ai_evaluation_runs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_evaluation_runs FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY ai_evaluation_runs_read_policy ON ai_evaluation_runs
          FOR SELECT
          USING (
            tenant_id IS NULL
            OR (SELECT app_is_super_admin())
            OR tenant_id = (SELECT app_current_tenant_id())
          )
        """
    )
    op.execute(
        """
        CREATE POLICY ai_evaluation_runs_write_policy ON ai_evaluation_runs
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
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE ai_evaluation_runs TO reviewguard_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP POLICY IF EXISTS ai_evaluation_runs_write_policy ON ai_evaluation_runs")
    op.execute("DROP POLICY IF EXISTS ai_evaluation_runs_read_policy ON ai_evaluation_runs")
    op.execute("ALTER TABLE ai_evaluation_runs DISABLE ROW LEVEL SECURITY")
    op.drop_table("ai_evaluation_runs")

    op.drop_column("subscriptions", "monthly_ai_token_limit")
    op.drop_column("subscriptions", "monthly_ai_cost_limit_usd")

    for constraint in (
        "ck_review_analysis_recommended_action_valid",
        "ck_review_analysis_model_confidence_range",
        "ck_review_analysis_evidence_strength_range",
        "ck_review_analysis_violation_likelihood_range",
        "ck_review_analysis_sentiment_valid",
    ):
        op.execute(f"ALTER TABLE review_analysis DROP CONSTRAINT IF EXISTS {constraint}")

    op.drop_index("ix_review_analysis_tenant_review_latest", table_name="review_analysis")
    op.drop_index("ix_review_analysis_cache_lookup", table_name="review_analysis")
    for col in (
        "auto_report_gate_passed",
        "is_latest",
        "estimated_cost_usd",
        "total_tokens",
        "completion_tokens",
        "prompt_tokens",
        "input_fingerprint",
        "stage_outputs",
        "missing_evidence",
        "evidence_provenance",
        "supporting_evidence",
        "policy_references",
        "recommended_action",
        "model_confidence",
        "evidence_strength",
        "violation_likelihood",
        "sentiment",
        "policy_catalog_version",
        "prompt_version",
    ):
        op.drop_column("review_analysis", col)
