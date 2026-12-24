"""Phase 6 AI Response Studio: brand_voice_profiles, response_events, and extended responses.

Revision ID: 0006_phase6_response_studio
Revises: 0005_phase5_evidence_and_reporting
Create Date: 2026-12-24 18:00:00+00:00
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_phase6_response_studio"
down_revision: str | Sequence[str] | None = "0005_phase5_evidence_and_reporting"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Extend `responses` for 9 categories, 3 length variants, privacy scans, human intervention & GBP sync
    op.add_column(
        "responses",
        sa.Column(
            "response_category",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'POSITIVE_REVIEW'"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "selected_length",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'medium'"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column("language_code", sa.Text(), nullable=False, server_default=sa.text("'en'")),
    )
    op.add_column("responses", sa.Column("short_variant", sa.Text(), nullable=True))
    op.add_column("responses", sa.Column("medium_variant", sa.Text(), nullable=True))
    op.add_column("responses", sa.Column("detailed_variant", sa.Text(), nullable=True))
    op.add_column(
        "responses",
        sa.Column("draft_version", sa.Integer(), nullable=False, server_default="1"),
    )
    op.add_column(
        "responses",
        sa.Column(
            "requires_human_intervention",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "sensitivity_flags",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "intervention_reasons",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "privacy_risk_detected",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "privacy_findings",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "avoided_words_found",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column("uniqueness_score", sa.Integer(), nullable=False, server_default="100"),
    )
    op.add_column(
        "responses",
        sa.Column(
            "human_reviewed_sensitive",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "responses",
        sa.Column(
            "google_reply_synced",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column("responses", sa.Column("google_moderation_status", sa.Text(), nullable=True))
    op.add_column("responses", sa.Column("model_name", sa.Text(), nullable=True))
    op.add_column(
        "responses",
        sa.Column(
            "adapter_mode",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'dev_adapter'"),
        ),
    )
    op.add_column(
        "responses", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True)
    )

    op.create_index("ix_responses_tenant_status", "responses", ["tenant_id", "status"])
    op.create_index(
        "ix_responses_tenant_review_created",
        "responses",
        ["tenant_id", "review_id", "created_at"],
    )
    op.execute(
        "ALTER TABLE responses ADD CONSTRAINT ck_responses_selected_length_valid "
        "CHECK (selected_length IN ('short', 'medium', 'detailed'))"
    )

    # 2. Create `brand_voice_profiles` with strict PostgreSQL RLS
    op.create_table(
        "brand_voice_profiles",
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
                name="fk_brand_voice_profiles_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "location_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "locations.id",
                ondelete="CASCADE",
                name="fk_brand_voice_profiles_location_id_locations",
            ),
            nullable=True,
        ),
        sa.Column("brand_personality", sa.Text(), nullable=False),
        sa.Column(
            "preferred_language",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'auto'"),
        ),
        sa.Column("communication_style", sa.Text(), nullable=False),
        sa.Column(
            "default_tone",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'professional'"),
        ),
        sa.Column(
            "words_to_avoid",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("customer_service_guidelines", sa.Text(), nullable=False),
        sa.Column(
            "support_contact_instruction",
            sa.Text(),
            nullable=False,
            server_default=sa.text("'reach out to our customer care team directly'"),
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
            "tenant_id", "location_id", name="uq_brand_voice_tenant_location"
        ),
        sa.CheckConstraint(
            "default_tone IN ('formal', 'friendly', 'empathetic', 'professional')",
            name="default_tone_valid",
        ),
    )
    op.create_index(
        "ix_brand_voice_profiles_tenant_id", "brand_voice_profiles", ["tenant_id"]
    )
    op.create_index(
        "ix_brand_voice_profiles_location_id", "brand_voice_profiles", ["location_id"]
    )

    # 3. Create `response_events` append-only history table with strict PostgreSQL RLS
    op.create_table(
        "response_events",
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
                name="fk_response_events_tenant_id_tenants",
            ),
            nullable=False,
        ),
        sa.Column(
            "response_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "responses.id",
                ondelete="CASCADE",
                name="fk_response_events_response_id_responses",
            ),
            nullable=False,
        ),
        sa.Column(
            "review_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "reviews.id",
                ondelete="CASCADE",
                name="fk_response_events_review_id_reviews",
            ),
            nullable=False,
        ),
        sa.Column(
            "actor_user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey(
                "users.id",
                ondelete="SET NULL",
                name="fk_response_events_actor_user_id_users",
            ),
            nullable=True,
        ),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("draft_version", sa.Integer(), nullable=False, server_default="1"),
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
    op.create_index("ix_response_events_tenant_id", "response_events", ["tenant_id"])
    op.create_index("ix_response_events_response_id", "response_events", ["response_id"])
    op.create_index("ix_response_events_review_id", "response_events", ["review_id"])
    op.create_index(
        "ix_response_events_actor_user_id", "response_events", ["actor_user_id"]
    )
    op.create_index(
        "ix_response_events_tenant_response_created",
        "response_events",
        ["tenant_id", "response_id", "created_at"],
    )

    # 4. Enable & FORCE PostgreSQL RLS + InitPlan-cached policies + least-privilege grants
    for tbl in ("brand_voice_profiles", "response_events"):
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {tbl}_tenant_isolation_policy ON {tbl}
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
            GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE brand_voice_profiles, response_events TO reviewguard_app;
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    for tbl in ("response_events", "brand_voice_profiles"):
        op.execute(f"DROP POLICY IF EXISTS {tbl}_tenant_isolation_policy ON {tbl}")
        op.execute(f"ALTER TABLE {tbl} DISABLE ROW LEVEL SECURITY")
        op.drop_table(tbl)

    op.execute("ALTER TABLE responses DROP CONSTRAINT IF EXISTS ck_responses_selected_length_valid")
    op.drop_index("ix_responses_tenant_review_created", table_name="responses")
    op.drop_index("ix_responses_tenant_status", table_name="responses")
    for col in (
        "approved_at",
        "adapter_mode",
        "model_name",
        "google_moderation_status",
        "google_reply_synced",
        "human_reviewed_sensitive",
        "uniqueness_score",
        "avoided_words_found",
        "privacy_findings",
        "privacy_risk_detected",
        "intervention_reasons",
        "sensitivity_flags",
        "requires_human_intervention",
        "draft_version",
        "detailed_variant",
        "medium_variant",
        "short_variant",
        "language_code",
        "selected_length",
        "response_category",
    ):
        op.drop_column("responses", col)
