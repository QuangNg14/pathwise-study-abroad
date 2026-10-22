import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Role(str, enum.Enum):
    admin = "admin"
    # Reviews crowdsourced resume / interview-question contributions.
    content_moderator = "content_moderator"
    # Curates scraped datasets (archive, dedupe, relabel).
    data_moderator = "data_moderator"
    # Authors playbook content for one pillar; scope holds the pillar slug.
    pillar_expert = "pillar_expert"
    # Clearly badged Pathwise staff and mentor accounts (seeded discussions); never earn points.
    pathwise_team = "pathwise_team"
    pathwise_mentor = "pathwise_mentor"


class UserRole(Base):
    __tablename__ = "user_roles"
    __table_args__ = (UniqueConstraint("user_id", "role", "scope"),)

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(40), nullable=False)
    # Empty string means the grant applies everywhere; NULL would defeat the unique constraint.
    scope: Mapped[str] = mapped_column(String(80), nullable=False, default="", server_default="")
    granted_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
