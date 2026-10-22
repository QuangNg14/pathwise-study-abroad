"""Discussion helpers shared by the discussions API and moderation."""

import hashlib
import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.discussion import PostStatus
from app.models.user_role import Role
from app.services import points

BADGES = {
    Role.pathwise_team.value: "Pathwise Prep Team",
    Role.pathwise_mentor.value: "Pathwise Prep Team",
}


def member_label(author_id: object) -> str:
    """Stable pseudonym for an ordinary member; real names are never shown in discussions."""
    if author_id is None:
        return "Deleted member"
    return f"Member {hashlib.sha256(str(author_id).encode()).hexdigest()[:4]}"


def author_view(
    author_id: object,
    badge_role: str | None,
    profile_name: str | None,
    level: int,
) -> dict:
    badge = BADGES.get(badge_role or "")
    if badge:
        name = profile_name or badge
    else:
        name = member_label(author_id)
    return {
        "name": name,
        "badge": badge,
        "level": None if badge else level,
        "level_name": None if badge else points.LEVEL_NAMES[level],
    }


async def remove_post(db: AsyncSession, post_id: str) -> bool:
    """Moderator removal: hide the post, claw back its points and settle review votes."""
    try:
        pid = uuid.UUID(str(post_id))
    except ValueError:
        return False
    row = (
        await db.execute(
            text(
                "UPDATE discussion_posts SET status = :removed, updated_at = now() "
                "WHERE id = :id AND status <> :removed RETURNING author_id"
            ),
            {"removed": PostStatus.removed.value, "id": str(pid)},
        )
    ).first()
    if row is None:
        return False
    if row[0] is not None:
        await points.clawback_post(db, row[0], str(pid))
    await points.resolve_reviews(db, "discussion_post", str(pid), "reject")
    return True
