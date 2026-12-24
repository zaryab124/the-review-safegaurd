"""Phase 5 AI Evidence and Reporting Center schema, 11-state workflow, and evidence_events RLS.

Revision ID: 0005_phase5_evidence_and_reporting
Revises: 0004_phase4_ai_intelligence
Create Date: 2026-12-24 16:00:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0005_phase5_evidence_and_reporting"
down_revision: str | Sequence[str] | None = "0004_phase4_ai_intelligence"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend `evidence` with file metadata, malware scan verdicts, source/date, role, and report link
    op.add_column(
        "evidence",
        sa.Column(
            "report_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "reports.id",
                ondelete="SET NULL",
                name="fk_evidence_report_id_reports",
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "evidence",
        sa.Column(
            "evidence_role",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'supporting'"),
        ),
    )
    op.add_column(
        "evidence",
        sa.Column(
            "source_label",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'business_owner'"),
        ),
    )
    op.add_column(
        "evidence",
        sa.Column("evidence_date", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column("evidence", sa.Column("reference_code", sa.Text(), nullable=True))
    op.add_column("evidence", sa.Column("original_filename", sa.Text(), nullable=True))
    op.add_column("evidence", sa.Column("content_type", sa.Text(), nullable=True))
    op.add_column("evidence", sa.Column("file_size_bytes", sa.BigInteger(), nullable=True))
    op.add_column(
        "evidence",
        sa.Column(
            "malware_scan_status",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'not_applicable'"),
        ),
    )
    op.add_column("evidence", sa.Column("malware_scan_details", sa.Text(), nullable=True))
    op.create_index("ix_evidence_report_id", "evidence", ["report_id"])
    op.create_index(
        "ix_evidence_tenant_review_role",
        "evidence",
        ["tenant_id", "review_id", "evidence_role"],
    )
    op.execute(
        "ALTER TABLE evidence ADD CONSTRAINT ck_evidence_evidence_role_valid "
        "CHECK (evidence_role IN ('supporting', 'outcome'))"
    )
    op.execute(
        "ALTER TABLE evidence ADD CONSTRAINT ck_evidence_malware_scan_status_valid "
        "CHECK (malware_scan_status IN ('clean', 'pending', 'quarantined', 'rejected', 'not_applicable'))"
    )

    # 2. Create `evidence_events` append-only evidence audit trail with strict PostgreSQL RLS
    op.create_table(
        "evidence_events",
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
                name="fk_evidence_events_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "evidence_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "evidence.id",
                ondelete="CASCADE",
                name="fk_evidence_events_evidence_id_evidence",
            ),
            nullable=False,
        ),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "reviews.id",
                ondelete="CASCADE",
                name="fk_evidence_events_review_id_reviews",
            ),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_evidence_events_actor_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("event_type", sa.Text(), nullable=False),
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
    op.create_index("ix_evidence_events_tenant_id", "evidence_events", ["tenant_id"])
    op.create_index("ix_evidence_events_evidence_id", "evidence_events", ["evidence_id"])
    op.create_index("ix_evidence_events_review_id", "evidence_events", ["review_id"])
    op.create_index("ix_evidence_events_actor_user_id", "evidence_events", ["actor_user_id"])
    op.create_index(
        "ix_evidence_events_tenant_evidence_created",
        "evidence_events",
        ["tenant_id", "evidence_id", "created_at"],
    )
    op.create_index(
        "ix_evidence_events_tenant_review_created",
        "evidence_events",
        ["tenant_id", "review_id", "created_at"],
    )

    op.execute("ALTER TABLE evidence_events ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE evidence_events FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY evidence_events_tenant_isolation_policy ON evidence_events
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
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE evidence_events TO reviewguard_app;
          END IF;
        END $$
        """
    )

    # 3. Extend `reports` for 11-field structured draft, 11-state workflow, human approval & outcomes
    op.add_column(
        "reports",
        sa.Column(
            "review_analysis_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "review_analysis.id",
                ondelete="SET NULL",
                name="fk_reports_review_analysis_id_review_analysis",
            ),
            nullable=True,
        ),
    )
    op.add_column("reports", sa.Column("business_name", sa.Text(), nullable=True))
    op.add_column("reports", sa.Column("google_location_label", sa.Text(), nullable=True))
    op.add_column("reports", sa.Column("suspected_policy_category", sa.Text(), nullable=True))
    op.add_column(
        "reports",
        sa.Column(
            "relevant_google_policy",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
    )
    op.add_column(
        "reports", sa.Column("exact_content_supporting_concern", sa.Text(), nullable=True)
    )
    op.add_column("reports", sa.Column("violation_explanation", sa.Text(), nullable=True))
    op.add_column(
        "reports",
        sa.Column(
            "missing_information",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column("reports", sa.Column("recommended_reporting_action", sa.Text(), nullable=True))
    op.add_column(
        "reports",
        sa.Column("draft_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "reports",
        sa.Column(
            "rejected_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_reports_rejected_by_user_id_users",
            ),
            nullable=True,
        ),
    )
    op.add_column("reports", sa.Column("rejected_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reports", sa.Column("rejection_reason", sa.Text(), nullable=True))
    op.add_column(
        "reports",
        sa.Column(
            "submitted_by_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_reports_submitted_by_user_id_users",
            ),
            nullable=True,
        ),
    )
    op.add_column(
        "reports",
        sa.Column("submitted_externally_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "reports",
        sa.Column(
            "human_submission_confirmed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column("reports", sa.Column("google_response_summary", sa.Text(), nullable=True))
    op.add_column(
        "reports", sa.Column("google_response_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("reports", sa.Column("appealed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reports", sa.Column("appeal_notes", sa.Text(), nullable=True))
    op.add_column("reports", sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True))

    op.create_index("ix_reports_review_analysis_id", "reports", ["review_analysis_id"])
    op.create_index("ix_reports_rejected_by_user_id", "reports", ["rejected_by_user_id"])
    op.create_index("ix_reports_submitted_by_user_id", "reports", ["submitted_by_user_id"])

    op.execute("ALTER TABLE reports DROP CONSTRAINT IF EXISTS ck_reports_status_valid")
    op.execute(
        """
        ALTER TABLE reports ADD CONSTRAINT ck_reports_status_valid CHECK (
          status IN (
            'DETECTED', 'INVESTIGATING', 'NEEDS_EVIDENCE', 'READY_FOR_APPROVAL',
            'APPROVED', 'SUBMITTED_EXTERNALLY', 'UNDER_REVIEW', 'REMOVED',
            'NOT_REMOVED', 'APPEALED', 'CLOSED',
            'draft', 'evidence_collecting', 'awaiting_approval',
            'under_review', 'submitted', 'resolved', 'dismissed'
          )
        )
        """
    )


def downgrade() -> None:
    op.execute("ALTER TABLE reports DROP CONSTRAINT IF EXISTS ck_reports_status_valid")
    op.execute(
        """
        ALTER TABLE reports ADD CONSTRAINT ck_reports_status_valid CHECK (
          status IN (
            'draft', 'evidence_collecting', 'awaiting_approval',
            'under_review', 'submitted', 'resolved', 'dismissed'
          )
        )
        """
    )
    op.drop_index("ix_reports_submitted_by_user_id", table_name="reports")
    op.drop_index("ix_reports_rejected_by_user_id", table_name="reports")
    op.drop_index("ix_reports_review_analysis_id", table_name="reports")
    for col in (
        "closed_at",
        "appeal_notes",
        "appealed_at",
        "google_response_at",
        "google_response_summary",
        "human_submission_confirmed",
        "submitted_externally_at",
        "submitted_by_user_id",
        "rejection_reason",
        "rejected_at",
        "rejected_by_user_id",
        "draft_version",
        "recommended_reporting_action",
        "missing_information",
        "violation_explanation",
        "exact_content_supporting_concern",
        "relevant_google_policy",
        "suspected_policy_category",
        "google_location_label",
        "business_name",
        "review_analysis_id",
    ):
        op.drop_column("reports", col)

    op.execute("DROP POLICY IF EXISTS evidence_events_tenant_isolation_policy ON evidence_events")
    op.execute("ALTER TABLE evidence_events DISABLE ROW LEVEL SECURITY")
    op.drop_table("evidence_events")

    op.execute("ALTER TABLE evidence DROP CONSTRAINT IF EXISTS ck_evidence_malware_scan_status_valid")
    op.execute("ALTER TABLE evidence DROP CONSTRAINT IF EXISTS ck_evidence_evidence_role_valid")
    op.drop_index("ix_evidence_tenant_review_role", table_name="evidence")
    op.drop_index("ix_evidence_report_id", table_name="evidence")
    for col in (
        "malware_scan_details",
        "malware_scan_status",
        "file_size_bytes",
        "content_type",
        "original_filename",
        "reference_code",
        "evidence_date",
        "source_label",
        "evidence_role",
        "report_id",
    ):
        op.drop_column("evidence", col)
