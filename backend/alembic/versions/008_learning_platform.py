"""Learning platform: tracks, modules, lessons, progress, practice, stories, guides

Revision ID: 008
Revises: 007
Create Date: 2026-05-25

Adds:
  - learning_tracks, learning_modules, learning_lessons (with pgvector embedding)
  - user_progress, practice_problems, practice_submissions
  - success_stories, company_guides
  - New enum: difficulty_level
"""

from collections.abc import Sequence
from typing import Union

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects.postgresql import UUID

from alembic import op

revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(sa.text("CREATE TYPE difficulty_level AS ENUM ('easy', 'medium', 'hard')"))

    # ── learning_tracks ──
    op.execute(sa.text("""
        CREATE TABLE learning_tracks (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            slug VARCHAR(100) UNIQUE NOT NULL,
            title VARCHAR(200) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            icon VARCHAR(50),
            "order" INTEGER NOT NULL DEFAULT 0,
            career_track career_track NOT NULL,
            is_active BOOLEAN NOT NULL DEFAULT true,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    op.create_index("ix_learning_tracks_career_track", "learning_tracks", ["career_track"])

    # ── learning_modules ──
    op.execute(sa.text("""
        CREATE TABLE learning_modules (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            track_id UUID NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
            title VARCHAR(200) NOT NULL,
            slug VARCHAR(100) NOT NULL,
            description TEXT,
            "order" INTEGER NOT NULL DEFAULT 0,
            is_free BOOLEAN NOT NULL DEFAULT false,
            estimated_minutes INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(track_id, slug)
        )
    """))
    op.create_index("ix_learning_modules_track_id", "learning_modules", ["track_id"])

    # ── learning_lessons ──
    op.execute(sa.text("""
        CREATE TABLE learning_lessons (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            module_id UUID NOT NULL REFERENCES learning_modules(id) ON DELETE CASCADE,
            title VARCHAR(200) NOT NULL,
            slug VARCHAR(100) NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            "order" INTEGER NOT NULL DEFAULT 0,
            is_free BOOLEAN NOT NULL DEFAULT false,
            estimated_minutes INTEGER,
            embedding vector(1536),
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(module_id, slug)
        )
    """))
    op.create_index("ix_learning_lessons_module_id", "learning_lessons", ["module_id"])
    op.execute(sa.text(
        "CREATE INDEX IF NOT EXISTS ix_learning_lessons_embedding "
        "ON learning_lessons USING ivfflat (embedding vector_cosine_ops) WITH (lists = 50)"
    ))

    # ── user_progress ──
    op.execute(sa.text("""
        CREATE TABLE user_progress (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            lesson_id UUID NOT NULL REFERENCES learning_lessons(id) ON DELETE CASCADE,
            completed BOOLEAN NOT NULL DEFAULT false,
            completed_at TIMESTAMPTZ,
            UNIQUE(user_id, lesson_id)
        )
    """))
    op.create_index("ix_user_progress_user_id", "user_progress", ["user_id"])

    # ── practice_problems ──
    op.execute(sa.text("""
        CREATE TABLE practice_problems (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            track_id UUID NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
            title VARCHAR(200) NOT NULL,
            description TEXT NOT NULL DEFAULT '',
            difficulty difficulty_level NOT NULL,
            category VARCHAR(100),
            hints JSONB NOT NULL DEFAULT '[]',
            solution_guide TEXT,
            is_free BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    op.create_index("ix_practice_problems_track_id", "practice_problems", ["track_id"])
    op.create_index("ix_practice_problems_difficulty", "practice_problems", ["difficulty"])

    # ── practice_submissions ──
    op.execute(sa.text("""
        CREATE TABLE practice_submissions (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            problem_id UUID NOT NULL REFERENCES practice_problems(id) ON DELETE CASCADE,
            answer TEXT NOT NULL,
            ai_feedback TEXT,
            score INTEGER,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    op.create_index("ix_practice_submissions_user_id", "practice_submissions", ["user_id"])
    op.create_index("ix_practice_submissions_problem_id", "practice_submissions", ["problem_id"])
    op.create_index(
        "ix_practice_submissions_user_problem",
        "practice_submissions",
        ["user_id", "problem_id"],
    )

    # ── success_stories ──
    op.execute(sa.text("""
        CREATE TABLE success_stories (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            company VARCHAR(120) NOT NULL,
            role VARCHAR(200),
            level VARCHAR(50),
            outcome VARCHAR(50),
            body_text TEXT NOT NULL DEFAULT '',
            compensation JSONB,
            tips TEXT,
            is_published BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
    """))
    op.create_index("ix_success_stories_company", "success_stories", ["company"])
    op.create_index("ix_success_stories_published", "success_stories", ["is_published"])
    op.create_index("ix_success_stories_user_id", "success_stories", ["user_id"])

    # ── company_guides ──
    op.execute(sa.text("""
        CREATE TABLE company_guides (
            id UUID PRIMARY KEY DEFAULT uuid_generate_v4(),
            company VARCHAR(120) NOT NULL,
            track_id UUID NOT NULL REFERENCES learning_tracks(id) ON DELETE CASCADE,
            title VARCHAR(200) NOT NULL,
            content TEXT NOT NULL DEFAULT '',
            sections JSONB NOT NULL DEFAULT '[]',
            is_free BOOLEAN NOT NULL DEFAULT false,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            UNIQUE(company, track_id)
        )
    """))
    op.create_index("ix_company_guides_company", "company_guides", ["company"])


def downgrade() -> None:
    op.drop_index("ix_company_guides_company")
    op.drop_table("company_guides")

    op.drop_index("ix_success_stories_user_id")
    op.drop_index("ix_success_stories_published")
    op.drop_index("ix_success_stories_company")
    op.drop_table("success_stories")

    op.drop_index("ix_practice_submissions_user_problem")
    op.drop_index("ix_practice_submissions_problem_id")
    op.drop_index("ix_practice_submissions_user_id")
    op.drop_table("practice_submissions")

    op.drop_index("ix_practice_problems_difficulty")
    op.drop_index("ix_practice_problems_track_id")
    op.drop_table("practice_problems")

    op.drop_index("ix_user_progress_user_id")
    op.drop_table("user_progress")

    op.execute(sa.text("DROP INDEX IF EXISTS ix_learning_lessons_embedding"))
    op.drop_index("ix_learning_lessons_module_id")
    op.drop_table("learning_lessons")

    op.drop_index("ix_learning_modules_track_id")
    op.drop_table("learning_modules")

    op.drop_index("ix_learning_tracks_career_track")
    op.drop_table("learning_tracks")

    op.execute(sa.text("DROP TYPE IF EXISTS difficulty_level"))
