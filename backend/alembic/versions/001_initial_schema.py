"""Initial schema

Revision ID: 001
Revises:
Create Date: 2026-03-15

Tables: users, user_profiles, resumes, resume_snapshots, pathwise_kb_entries
Extensions: uuid-ossp, vector (pgvector)
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import ENUM as PgEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID

from alembic import op

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Declare enums with create_type=False — we emit CREATE TYPE manually below
# so we control ordering and avoid SA trying to create them twice.
user_tier_enum = PgEnum("free", "pro", "team", name="user_tier", create_type=False)
career_track_enum = PgEnum(
    "swe_data", "finance", "undetected", name="career_track", create_type=False
)
template_id_enum = PgEnum(
    "jakes", "sb2nov", "engineeringresumes", name="template_id", create_type=False
)
kb_entry_type_enum = PgEnum(
    "project",
    "experience",
    "certification",
    "skill_cluster",
    name="kb_entry_type",
    create_type=False,
)
kb_difficulty_enum = PgEnum(
    "weekend", "one_week", "one_month", name="kb_difficulty", create_type=False
)


def upgrade() -> None:
    # ── Extensions ────────────────────────────────────────────────────────────
    op.execute('CREATE EXTENSION IF NOT EXISTS "uuid-ossp"')
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    # ── Enum types ────────────────────────────────────────────────────────────
    op.execute("CREATE TYPE user_tier AS ENUM ('free', 'pro', 'team')")
    op.execute("CREATE TYPE career_track AS ENUM ('swe_data', 'finance', 'undetected')")
    op.execute("CREATE TYPE template_id AS ENUM ('jakes', 'sb2nov', 'engineeringresumes')")
    op.execute(
        "CREATE TYPE kb_entry_type AS ENUM "
        "('project', 'experience', 'certification', 'skill_cluster')"
    )
    op.execute("CREATE TYPE kb_difficulty AS ENUM ('weekend', 'one_week', 'one_month')")

    # ── users ─────────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("clerk_id", sa.String(), nullable=False),
        sa.Column("email", sa.String(), nullable=False),
        sa.Column("tier", user_tier_enum, nullable=False, server_default="free"),
        sa.Column("stripe_customer_id", sa.String(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.UniqueConstraint("clerk_id", name="uq_users_clerk_id"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_index("ix_users_clerk_id", "users", ["clerk_id"])

    # ── user_profiles ─────────────────────────────────────────────────────────
    op.create_table(
        "user_profiles",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("full_name", sa.String(), nullable=True),
        sa.Column("current_role", sa.String(), nullable=True),
        sa.Column("years_experience", sa.Integer(), nullable=True),
        sa.Column("career_track", career_track_enum, nullable=False, server_default="undetected"),
        sa.Column("target_roles", JSONB(), nullable=False, server_default="[]"),
        sa.Column("target_companies", JSONB(), nullable=False, server_default="[]"),
        sa.Column("education", JSONB(), nullable=False, server_default="[]"),
        sa.Column("skills", JSONB(), nullable=False, server_default="[]"),
        sa.Column("background_summary", sa.String(), nullable=True),
        sa.Column("extracted_experiences", JSONB(), nullable=False, server_default="[]"),
        sa.Column("inferred_strengths", JSONB(), nullable=False, server_default="[]"),
        sa.Column("inferred_gaps", JSONB(), nullable=False, server_default="[]"),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE", name="fk_user_profiles_user_id"
        ),
        sa.UniqueConstraint("user_id", name="uq_user_profiles_user_id"),
    )

    # ── resumes ───────────────────────────────────────────────────────────────
    op.create_table(
        "resumes",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("user_id", UUID(as_uuid=True), nullable=False),
        sa.Column("title", sa.String(), nullable=False, server_default="Untitled Resume"),
        sa.Column("career_track", career_track_enum, nullable=False),
        sa.Column("template_id", template_id_enum, nullable=False, server_default="jakes"),
        sa.Column("target_jd", sa.Text(), nullable=True),
        sa.Column("sections", JSONB(), nullable=False, server_default="[]"),
        sa.Column("ats_score", sa.Integer(), nullable=True),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["user_id"], ["users.id"], ondelete="CASCADE", name="fk_resumes_user_id"
        ),
    )
    op.create_index("ix_resumes_user_id", "resumes", ["user_id"])

    # updated_at auto-update trigger
    op.execute("""
        CREATE OR REPLACE FUNCTION update_updated_at_column()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = now();
            RETURN NEW;
        END;
        $$ language 'plpgsql';
    """)
    op.execute("""
        CREATE TRIGGER resumes_updated_at
        BEFORE UPDATE ON resumes
        FOR EACH ROW EXECUTE FUNCTION update_updated_at_column();
    """)

    # ── resume_snapshots ──────────────────────────────────────────────────────
    op.create_table(
        "resume_snapshots",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("resume_id", UUID(as_uuid=True), nullable=False),
        sa.Column("label", sa.String(), nullable=False),
        sa.Column("sections_snapshot", JSONB(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["resume_id"],
            ["resumes.id"],
            ondelete="CASCADE",
            name="fk_resume_snapshots_resume_id",
        ),
    )
    op.create_index("ix_resume_snapshots_resume_id", "resume_snapshots", ["resume_id"])

    # ── pathwise_kb_entries ───────────────────────────────────────────────────
    op.create_table(
        "pathwise_kb_entries",
        sa.Column(
            "id",
            UUID(as_uuid=True),
            primary_key=True,
            server_default=sa.text("uuid_generate_v4()"),
        ),
        sa.Column("career_track", career_track_enum, nullable=False),
        sa.Column("entry_type", kb_entry_type_enum, nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("why_it_matters", sa.Text(), nullable=False),
        sa.Column("target_roles", JSONB(), nullable=False, server_default="[]"),
        sa.Column("tech_stack", JSONB(), nullable=False, server_default="[]"),
        sa.Column("difficulty", kb_difficulty_enum, nullable=False),
    )
    op.create_index("ix_pathwise_kb_entries_career_track", "pathwise_kb_entries", ["career_track"])

    # Add vector column after table creation (pgvector syntax)
    op.execute("ALTER TABLE pathwise_kb_entries ADD COLUMN embedding vector(1536)")

    # IVFFlat index for approximate nearest-neighbor search.
    # Set lists = 100 for up to ~1M rows. Rebuild with higher lists as KB grows.
    # NOTE: Index creation requires at least 1 row — run after seeding KB data.
    # op.execute(
    #     "CREATE INDEX ON pathwise_kb_entries "
    #     "USING ivfflat (embedding vector_cosine_ops) WITH (lists = 100)"
    # )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS resumes_updated_at ON resumes")
    op.execute("DROP FUNCTION IF EXISTS update_updated_at_column")

    op.drop_table("pathwise_kb_entries")
    op.drop_table("resume_snapshots")
    op.drop_table("resumes")
    op.drop_table("user_profiles")
    op.drop_table("users")

    op.execute("DROP TYPE IF EXISTS kb_difficulty")
    op.execute("DROP TYPE IF EXISTS kb_entry_type")
    op.execute("DROP TYPE IF EXISTS template_id")
    op.execute("DROP TYPE IF EXISTS career_track")
    op.execute("DROP TYPE IF EXISTS user_tier")
