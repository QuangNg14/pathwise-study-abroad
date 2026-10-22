import enum
import uuid

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy import Enum as SAEnum
from sqlalchemy import String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base
from app.models.user import CareerTrack


class KBEntryType(str, enum.Enum):
    project = "project"
    experience = "experience"
    certification = "certification"
    skill_cluster = "skill_cluster"
    fellowship = "fellowship"
    open_source = "open_source"
    campus_activity = "campus_activity"
    project_idea = "project_idea"
    interview_question = "interview_question"
    company_insight = "company_insight"
    oa_question = "oa_question"


class KBDifficulty(str, enum.Enum):
    weekend = "weekend"
    one_week = "one_week"
    one_month = "one_month"


class PathwiseKBEntry(Base):
    """
    Curated Pathwise knowledge base.
    Embeddings power similarity search for the 'suggest from KB' feature.
    Seeded and managed by admins; not user-editable.
    """

    __tablename__ = "pathwise_kb_entries"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    career_track: Mapped[CareerTrack] = mapped_column(
        SAEnum(CareerTrack, name="career_track", create_type=False),
        nullable=False,
        index=True,
    )
    entry_type: Mapped[KBEntryType] = mapped_column(
        SAEnum(KBEntryType, name="kb_entry_type", create_type=False),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(String, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    why_it_matters: Mapped[str] = mapped_column(Text, nullable=False)

    target_roles: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    tech_stack: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)

    difficulty: Mapped[KBDifficulty] = mapped_column(
        SAEnum(KBDifficulty, name="kb_difficulty", create_type=False),
        nullable=False,
    )

    # Year-level applicability: list of ints [1,2,3,4,5] where 1=freshman, 5=masters.
    # Empty list means applicable to all year levels.
    year_levels: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    # Recruiting / application deadline window, e.g. "September-October"
    deadline_window: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Impact tier: 1=highest, 2=good, 3=starter. Null for non-project types.
    tier_rank: Mapped[int | None] = mapped_column(sa.SmallInteger(), nullable=True)

    # pgvector column — 1536 dims matches text-embedding-3-small and claude embeddings
    # Nullable until the entry is indexed; seeding scripts populate this field.
    embedding: Mapped[list | None] = mapped_column(Vector(1536), nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default="pending"
    )
