"""Community review queue for Level 3+ members.

Reviewers see pending discussion posts and question contributions (never resumes or submitter
identities) and vote approve or reject. Votes are advisory: a moderator's decision resolves the
item, and reviewers whose vote matched earn review_match points (app.services.points).
"""

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user, require_role
from app.database import get_db
from app.models.user import User
from app.models.user_role import Role
from app.services import points
from app.services.discussions import member_label

router = APIRouter(prefix="/review", tags=["review"])

require_moderator = require_role(Role.content_moderator)


class ReviewBody(BaseModel):
    decision: str = Field(..., pattern="^(approve|reject)$")


def _require_reviewer(user: User) -> None:
    if not points.can_review(user):
        raise HTTPException(403, f"The review queue opens at Level {points.REVIEW_MIN_LEVEL}.")


async def _pending_item(db: AsyncSession, item_type: str, item_id: str) -> tuple | None:
    """(author_id,) for a pending item, or None when it is not awaiting review."""
    if item_type == "discussion_post":
        query = (
            "SELECT author_id FROM discussion_posts "
            "WHERE CAST(id AS text) = :id AND status = 'pending'"
        )
    elif item_type == "contribution":
        query = (
            "SELECT user_id FROM resume_contributions WHERE CAST(id AS text) = :id "
            "AND kind = 'questions' AND status IN ('pending', 'verified')"
        )
    else:
        return None
    row = (await db.execute(text(query), {"id": item_id})).first()
    return tuple(row) if row is not None else None


@router.get("/queue")
async def review_queue(
    limit: int = Query(30, ge=1, le=100),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_reviewer(user)
    uid = str(user.id)
    posts = (
        await db.execute(
            text(
                "SELECT p.id, t.title, t.target_type, t.target_id, p.body, p.created_at, "
                "v.decision FROM discussion_posts p "
                "JOIN discussion_threads t ON t.id = p.thread_id "
                "LEFT JOIN review_votes v ON v.item_type = 'discussion_post' "
                "AND v.item_id = CAST(p.id AS text) AND v.reviewer_id = :uid "
                "WHERE p.status = 'pending' AND p.author_id IS DISTINCT FROM :uid "
                "ORDER BY p.created_at LIMIT :lim"
            ),
            {"uid": uid, "lim": limit},
        )
    ).all()
    contributions = (
        await db.execute(
            text(
                "SELECT c.id, c.claimed_company, c.verification, c.created_at, v.decision "
                "FROM resume_contributions c "
                "LEFT JOIN review_votes v ON v.item_type = 'contribution' "
                "AND v.item_id = CAST(c.id AS text) AND v.reviewer_id = :uid "
                "WHERE c.kind = 'questions' AND c.status IN ('pending', 'verified') "
                "AND c.user_id IS DISTINCT FROM :uid ORDER BY c.created_at LIMIT :lim"
            ),
            {"uid": uid, "lim": limit},
        )
    ).all()
    items = [
        {
            "item_type": "discussion_post",
            "item_id": str(r[0]),
            "title": r[1],
            "target_type": r[2],
            "target_id": r[3],
            "body": r[4],
            "created_at": r[5],
            "my_decision": r[6],
        }
        for r in posts
    ]
    for r in contributions:
        ver = r[2] if isinstance(r[2], dict) else {}
        items.append(
            {
                "item_type": "contribution",
                "item_id": str(r[0]),
                "title": f"Interview questions: {r[1] or 'Unknown company'}",
                "target_type": "company",
                "target_id": r[1],
                "body": ver.get("submitted_questions") or "",
                "role": ver.get("role"),
                "interview_date": ver.get("interview_date"),
                "pending_reason": ver.get("pending_reason"),
                "created_at": r[3],
                "my_decision": r[4],
            }
        )
    return {"items": items, "min_level": points.REVIEW_MIN_LEVEL}


@router.post("/{item_type}/{item_id}")
async def cast_review(
    item_type: str,
    item_id: str,
    body: ReviewBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    _require_reviewer(user)
    if item_type not in points.REVIEW_ITEM_TYPES:
        raise HTTPException(404, "Unknown review item type.")
    item = await _pending_item(db, item_type, item_id)
    if item is None:
        raise HTTPException(404, "Item is not awaiting review.")
    if item[0] is not None and str(item[0]) == str(user.id):
        raise HTTPException(403, "You cannot review your own submission.")
    if not await points.cast_review(db, user.id, item_type, item_id, body.decision):
        raise HTTPException(409, "This item has already been resolved.")
    await db.commit()
    return {"item_type": item_type, "item_id": item_id, "decision": body.decision}


@router.get("/accuracy")
async def reviewer_accuracy(
    limit: int = Query(100, ge=1, le=500),
    _: User = Depends(require_moderator),
    db: AsyncSession = Depends(get_db),
) -> dict:
    rows = (
        await db.execute(
            text(
                "SELECT v.reviewer_id, u.email, COUNT(*) AS votes, "
                "COUNT(v.outcome) AS resolved, "
                "COUNT(*) FILTER (WHERE v.matched) AS matched "
                "FROM review_votes v LEFT JOIN users u ON u.id = v.reviewer_id "
                "GROUP BY v.reviewer_id, u.email ORDER BY votes DESC LIMIT :lim"
            ),
            {"lim": limit},
        )
    ).all()
    return {
        "items": [
            {
                "reviewer_id": str(r[0]),
                "reviewer": member_label(r[0]),
                "email": r[1],
                "votes": int(r[2]),
                "resolved": int(r[3]),
                "matched": int(r[4]),
                "accuracy": round(int(r[4]) / int(r[3]), 3) if int(r[3]) else None,
            }
            for r in rows
        ]
    }
