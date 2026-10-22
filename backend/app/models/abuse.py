import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class AbuseBan(Base):
    """One row per banned subject ("ip:<addr>" or "user:<clerk_id>"); see app.services.abuse."""

    __tablename__ = "abuse_bans"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    subject: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    reason: Mapped[str] = mapped_column(String(200), nullable=False)
    # Automatic bans issued so far; picks the next rung of the escalation ladder.
    strikes: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    banned_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    permanent: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default="false"
    )
    last_path: Mapped[str | None] = mapped_column(String(300), nullable=True)
    last_user_agent: Mapped[str | None] = mapped_column(String(300), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, onupdate=func.now()
    )

    def is_active(self, now: datetime) -> bool:
        return self.permanent or (self.banned_until is not None and self.banned_until > now)
