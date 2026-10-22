"""Contribution points: the ledger, levels and the 5-point content unlock.

Every award is one row in points_transactions keyed UNIQUE(user_id, reason, ref_type, ref_id),
so replaying a hook (admin re-review, webhook retry, double click) never double-pays. The
functions here run inside the caller's transaction and never commit; a per-user advisory lock
serialises concurrent awards so the cap checks and the users totals stay consistent.

Levels come from points_lifetime (spending never lowers a level). Levels 3 and 4 drop one
effective level after DECAY_DAYS without an approved contribution. Accounts holding a Pathwise
role never earn points. Points cannot be bought; they convert one way into AI credits at
POINTS_PER_CREDIT points per credit (convert_to_credits).
"""

import enum
import math
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import User
from app.models.user_role import Role
from app.services.publication import published_sql
from app.services.roles import loaded_roles


class Reason(str, enum.Enum):
    rules_quiz = "rules_quiz"
    contribution_approved = "contribution_approved"
    resume_approved = "resume_approved"
    verification_bonus = "verification_bonus"
    confirm_received = "confirm_received"
    confirm_given = "confirm_given"
    post_visible = "post_visible"
    helpful_answer = "helpful_answer"
    upvote_received = "upvote_received"
    review_match = "review_match"
    referral_contribution = "referral_contribution"
    referral_paid = "referral_paid"
    streak_7 = "streak_7"
    clawback = "clawback"
    removal_penalty = "removal_penalty"
    unlock = "unlock"
    convert_credits = "convert_credits"


POINTS: dict[Reason, int] = {
    Reason.rules_quiz: 20,
    Reason.contribution_approved: 30,
    Reason.resume_approved: 50,
    Reason.verification_bonus: 20,
    Reason.confirm_received: 5,
    Reason.confirm_given: 2,
    Reason.post_visible: 2,
    Reason.helpful_answer: 10,
    Reason.upvote_received: 1,
    Reason.review_match: 2,
    Reason.referral_contribution: 30,
    Reason.referral_paid: 50,
    Reason.streak_7: 5,
}

REMOVAL_PENALTY = 10
UNLOCK_COST = 5
UNLOCK_DAYS = 30
# Equal to UNLOCK_COST on purpose: one AI credit and one unlock are worth the same points.
POINTS_PER_CREDIT = 5
CONVERT_MAX_CREDITS = 1000

DAILY_COUNT_CAPS: dict[Reason, int] = {
    Reason.post_visible: 5,
    Reason.upvote_received: 10,
    Reason.review_match: 20,
}
MONTHLY_COUNT_CAPS: dict[Reason, int] = {
    Reason.referral_contribution: 10,
    Reason.referral_paid: 10,
}
HELPFUL_PER_THREAD = 3
CONFIRMS_PER_ITEM = 3

# Activity that is not a reviewed contribution shares one daily budget.
ACTIVITY_REASONS = frozenset(
    {Reason.post_visible, Reason.upvote_received, Reason.streak_7, Reason.confirm_given}
)
ACTIVITY_DAILY_CAP = 40

# Reasons that count as an approved contribution for the level decay rule.
CONTRIBUTION_REASONS = frozenset(
    {Reason.contribution_approved, Reason.resume_approved, Reason.verification_bonus}
)

BOUNTY_MULTIPLIER = 2.0
BOUNTY_QUESTION_THRESHOLD = 5
FRESH_MULTIPLIER = 1.5
FRESH_DAYS = 60

LEVEL_THRESHOLDS = (0, 50, 200, 500, 1000)
LEVEL_NAMES = ("Free", "Contributor", "Insider", "Expert", "Legend")
MAX_LEVEL = len(LEVEL_THRESHOLDS) - 1
DECAY_MIN_LEVEL = 3
DECAY_DAYS = 90
VOTE_MIN_LEVEL = 1
VOTE_MIN_ACCOUNT_AGE = timedelta(days=3)
AUTO_PUBLISH_LEVEL = 2
PRO_TRIAL_LEVEL = 4
PRO_TRIAL_DAYS = 7
PRO_TRIAL_CREDITS = 50
REVIEW_MIN_LEVEL = 3
REVIEW_ITEM_TYPES = ("discussion_post", "contribution")
REVIEW_DECISIONS = ("approve", "reject")
REPORT_WEIGHT_LEVEL = 3
REPORT_WEIGHT = 3

PATHWISE_ROLE_VALUES = (Role.pathwise_team.value, Role.pathwise_mentor.value)


class InsufficientPointsError(Exception):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def _day_start(now: datetime) -> datetime:
    return datetime.combine(now.date(), time.min, tzinfo=UTC)


def _month_start(now: datetime) -> datetime:
    return _day_start(now).replace(day=1)


def lifetime_level(points_lifetime: int) -> int:
    level = 0
    for idx, threshold in enumerate(LEVEL_THRESHOLDS):
        if points_lifetime >= threshold:
            level = idx
    return level


def effective_level(
    points_lifetime: int, last_contribution_at: datetime | None, now: datetime | None = None
) -> int:
    level = lifetime_level(points_lifetime)
    if level < DECAY_MIN_LEVEL:
        return level
    now = now or _now()
    if last_contribution_at is None or now - last_contribution_at > timedelta(days=DECAY_DAYS):
        return level - 1
    return level


def user_level(user: User | None, now: datetime | None = None) -> int:
    """Effective level; accounts flagged has_contributed before points existed keep L1."""
    if user is None:
        return 0
    level = effective_level(
        int(getattr(user, "points_lifetime", 0) or 0),
        getattr(user, "last_contribution_at", None),
        now,
    )
    if getattr(user, "has_contributed", False):
        level = max(level, 1)
    return level


def is_pathwise_account(user: User | None) -> bool:
    if user is None:
        return False
    return any(r.role in PATHWISE_ROLE_VALUES for r in loaded_roles(user))


def vote_weight(level: int) -> int:
    return max(1, level)


def can_vote(user: User | None, now: datetime | None = None) -> bool:
    """L1+ and the account is older than VOTE_MIN_ACCOUNT_AGE."""
    if user is None or user_level(user, now) < VOTE_MIN_LEVEL:
        return False
    created = getattr(user, "created_at", None)
    if created is None:
        return False
    return (now or _now()) - created >= VOTE_MIN_ACCOUNT_AGE


def can_review(user: User | None, now: datetime | None = None) -> bool:
    """Community review queue: effective (decayed) Level 3+, never Pathwise accounts."""
    if user is None or is_pathwise_account(user):
        return False
    return user_level(user, now) >= REVIEW_MIN_LEVEL


def report_weight(user: User | None, now: datetime | None = None) -> int:
    return REPORT_WEIGHT if user_level(user, now) >= REPORT_WEIGHT_LEVEL else 1


def apply_multiplier(base: int, multiplier: float) -> int:
    return int(math.floor(base * multiplier + 0.5))


def contribution_multiplier(is_bounty: bool, interview_date: date | None, today: date) -> float:
    multiplier = BOUNTY_MULTIPLIER if is_bounty else 1.0
    if interview_date is not None and 0 <= (today - interview_date).days <= FRESH_DAYS:
        multiplier *= FRESH_MULTIPLIER
    return multiplier


def capped_delta(delta: int, used_today: int, cap: int = ACTIVITY_DAILY_CAP) -> int:
    return max(0, min(delta, cap - used_today))


@dataclass(frozen=True)
class LevelProgress:
    level: int
    name: str
    lifetime_level: int
    decayed: bool
    next_level: int | None
    next_level_name: str | None
    points_to_next: int | None


def progress(user: User | None, now: datetime | None = None) -> LevelProgress:
    lifetime = int(getattr(user, "points_lifetime", 0) or 0) if user else 0
    level = user_level(user, now)
    base = lifetime_level(lifetime)
    nxt = base + 1 if base < MAX_LEVEL else None
    return LevelProgress(
        level=level,
        name=LEVEL_NAMES[level],
        lifetime_level=base,
        decayed=level < base,
        next_level=nxt,
        next_level_name=LEVEL_NAMES[nxt] if nxt is not None else None,
        points_to_next=LEVEL_THRESHOLDS[nxt] - lifetime if nxt is not None else None,
    )


# ── Ledger writes ─────────────────────────────────────────────────────────────


async def _lock_user(db: AsyncSession, user_id: uuid.UUID | str) -> None:
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"points:{user_id}"})


async def _is_pathwise(db: AsyncSession, user_id: uuid.UUID | str) -> bool:
    row = await db.execute(
        text("SELECT 1 FROM user_roles WHERE user_id = :uid AND role = ANY(:roles) LIMIT 1"),
        {"uid": str(user_id), "roles": list(PATHWISE_ROLE_VALUES)},
    )
    return row.first() is not None


async def _count_since(
    db: AsyncSession, user_id: uuid.UUID | str, reason: Reason, since: datetime
) -> int:
    used = (
        await db.execute(
            text(
                "SELECT COUNT(*) FROM points_transactions WHERE user_id = :uid "
                "AND reason = :reason AND created_at >= :since"
            ),
            {"uid": str(user_id), "reason": reason.value, "since": since},
        )
    ).scalar()
    return int(used or 0)


async def _activity_today(db: AsyncSession, user_id: uuid.UUID | str, now: datetime) -> int:
    used = (
        await db.execute(
            text(
                "SELECT COALESCE(SUM(delta), 0) FROM points_transactions WHERE user_id = :uid "
                "AND reason = ANY(:reasons) AND created_at >= :since"
            ),
            {
                "uid": str(user_id),
                "reasons": [r.value for r in ACTIVITY_REASONS],
                "since": _day_start(now),
            },
        )
    ).scalar()
    return int(used or 0)


async def _insert_ledger(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    delta: int,
    reason: str,
    ref_type: str,
    ref_id: str,
    now: datetime,
) -> bool:
    row = await db.execute(
        text(
            "INSERT INTO points_transactions "
            "(user_id, delta, reason, ref_type, ref_id, created_at) "
            "VALUES (:uid, :delta, :reason, :ref_type, :ref_id, :now) "
            "ON CONFLICT ON CONSTRAINT points_transactions_award_key DO NOTHING RETURNING id"
        ),
        {
            "uid": str(user_id),
            "delta": delta,
            "reason": reason,
            "ref_type": ref_type,
            "ref_id": ref_id,
            "now": now,
        },
    )
    return row.first() is not None


async def award(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    reason: Reason,
    ref_type: str = "",
    ref_id: str = "",
    *,
    multiplier: float = 1.0,
    now: datetime | None = None,
) -> int:
    """Award ``reason`` once per (ref_type, ref_id); returns the points actually granted."""
    now = now or _now()
    await _lock_user(db, user_id)
    if await _is_pathwise(db, user_id):
        return 0
    delta = apply_multiplier(POINTS[reason], multiplier)
    if reason in DAILY_COUNT_CAPS:
        if await _count_since(db, user_id, reason, _day_start(now)) >= DAILY_COUNT_CAPS[reason]:
            return 0
    if reason in MONTHLY_COUNT_CAPS:
        if await _count_since(db, user_id, reason, _month_start(now)) >= MONTHLY_COUNT_CAPS[reason]:
            return 0
    if reason in ACTIVITY_REASONS:
        delta = capped_delta(delta, await _activity_today(db, user_id, now))
    if delta <= 0:
        return 0
    if not await _insert_ledger(db, user_id, delta, reason.value, ref_type, str(ref_id), now):
        return 0
    await db.execute(
        text(
            "UPDATE users SET points_balance = points_balance + :d, "
            "points_lifetime = points_lifetime + :d, "
            "has_contributed = has_contributed OR points_lifetime + :d >= :l1, "
            "last_contribution_at = CASE WHEN :contrib THEN :now ELSE last_contribution_at END "
            "WHERE id = :uid"
        ),
        {
            "d": delta,
            "l1": LEVEL_THRESHOLDS[1],
            "contrib": reason in CONTRIBUTION_REASONS,
            "now": now,
            "uid": str(user_id),
        },
    )
    return delta


async def clawback(
    db: AsyncSession,
    user_id: uuid.UUID | str,
    reason: Reason,
    ref_type: str,
    ref_id: str,
    *,
    penalty: bool = True,
    now: datetime | None = None,
) -> int:
    """Reverse an award (and apply the removal penalty); returns the points removed."""
    now = now or _now()
    await _lock_user(db, user_id)
    original = (
        await db.execute(
            text(
                "SELECT delta FROM points_transactions WHERE user_id = :uid AND reason = :reason "
                "AND ref_type = :ref_type AND ref_id = :ref_id"
            ),
            {"uid": str(user_id), "reason": reason.value, "ref_type": ref_type, "ref_id": ref_id},
        )
    ).scalar()
    key = f"{reason.value}:{ref_id}"
    if not isinstance(original, int) or original <= 0:
        return 0
    removed = 0
    if await _insert_ledger(db, user_id, -int(original), Reason.clawback.value, ref_type, key, now):
        removed += int(original)
    if penalty and await _insert_ledger(
        db, user_id, -REMOVAL_PENALTY, Reason.removal_penalty.value, ref_type, key, now
    ):
        removed += REMOVAL_PENALTY
    if removed:
        await db.execute(
            text(
                "UPDATE users SET points_balance = GREATEST(0, points_balance - :d), "
                "points_lifetime = GREATEST(0, points_lifetime - :d) WHERE id = :uid"
            ),
            {"d": removed, "uid": str(user_id)},
        )
    return removed


async def clawback_post(
    db: AsyncSession, author_id: uuid.UUID | str, post_id: str, now: datetime | None = None
) -> int:
    """A moderator removed a discussion post: reverse its awards and apply one penalty."""
    now = now or _now()
    removed = 0
    earned = (
        await db.execute(
            text(
                "SELECT reason, ref_id FROM points_transactions WHERE user_id = :uid "
                "AND ref_type = 'discussion_post' AND delta > 0 "
                "AND (ref_id = :pid OR ref_id LIKE :prefix)"
            ),
            {"uid": str(author_id), "pid": str(post_id), "prefix": f"{post_id}:%"},
        )
    ).all()
    for reason, ref_id in earned:
        removed += await clawback(
            db, author_id, Reason(reason), "discussion_post", ref_id, penalty=False, now=now
        )
    if await _insert_ledger(
        db,
        author_id,
        -REMOVAL_PENALTY,
        Reason.removal_penalty.value,
        "discussion_post",
        str(post_id),
        now,
    ):
        removed += REMOVAL_PENALTY
        await db.execute(
            text(
                "UPDATE users SET points_balance = GREATEST(0, points_balance - :d), "
                "points_lifetime = GREATEST(0, points_lifetime - :d) WHERE id = :uid"
            ),
            {"d": REMOVAL_PENALTY, "uid": str(author_id)},
        )
    return removed


async def has_unlock(
    db: AsyncSession, user: User | None, item_type: str, item_id: str, now: datetime | None = None
) -> bool:
    if user is None:
        return False
    found = (
        await db.execute(
            text(
                "SELECT EXISTS (SELECT 1 FROM content_unlocks WHERE user_id = :uid "
                "AND item_type = :t AND item_id = :i AND expires_at > :now)"
            ),
            {"uid": str(user.id), "t": item_type, "i": str(item_id), "now": now or _now()},
        )
    ).scalar()
    return found is True


async def spend_unlock(
    db: AsyncSession, user: User, item_type: str, item_id: str, now: datetime | None = None
) -> datetime:
    """Spend UNLOCK_COST points to open one locked item for UNLOCK_DAYS; returns the expiry.

    Re-unlocking an item that is still open is free and returns the current expiry.
    """
    now = now or _now()
    await _lock_user(db, user.id)
    current = (
        await db.execute(
            text(
                "SELECT expires_at FROM content_unlocks WHERE user_id = :uid "
                "AND item_type = :t AND item_id = :i AND expires_at > :now"
            ),
            {"uid": str(user.id), "t": item_type, "i": str(item_id), "now": now},
        )
    ).scalar()
    if isinstance(current, datetime):
        return current
    charged = (
        await db.execute(
            text(
                "UPDATE users SET points_balance = points_balance - :cost "
                "WHERE id = :uid AND points_balance >= :cost RETURNING points_balance"
            ),
            {"cost": UNLOCK_COST, "uid": str(user.id)},
        )
    ).first()
    if charged is None:
        raise InsufficientPointsError()
    ref = f"{item_id}:{now:%Y%m%d}"
    await _insert_ledger(db, user.id, -UNLOCK_COST, Reason.unlock.value, item_type, ref, now)
    expires = now + timedelta(days=UNLOCK_DAYS)
    await db.execute(
        text(
            "INSERT INTO content_unlocks (user_id, item_type, item_id, expires_at, created_at) "
            "VALUES (:uid, :t, :i, :exp, :now) "
            "ON CONFLICT ON CONSTRAINT content_unlocks_item_key "
            "DO UPDATE SET expires_at = EXCLUDED.expires_at, created_at = EXCLUDED.created_at"
        ),
        {"uid": str(user.id), "t": item_type, "i": str(item_id), "exp": expires, "now": now},
    )
    return expires


async def spend(
    db: AsyncSession,
    user: User,
    cost: int,
    ref_type: str,
    ref_id: str,
    now: datetime | None = None,
) -> int:
    """Charge ``cost`` points for a permanent purchase; returns the new balance.

    The caller holds the user lock (_lock_user) and records what was bought.
    """
    now = now or _now()
    charged = (
        await db.execute(
            text(
                "UPDATE users SET points_balance = points_balance - :cost "
                "WHERE id = :uid AND points_balance >= :cost RETURNING points_balance"
            ),
            {"cost": cost, "uid": str(user.id)},
        )
    ).first()
    if charged is None:
        raise InsufficientPointsError()
    await _insert_ledger(db, user.id, -cost, Reason.unlock.value, ref_type, str(ref_id), now)
    return int(charged[0])


@dataclass(frozen=True)
class CreditConversion:
    credits: int
    points_spent: int
    points_balance: int
    credits_remaining: int


async def convert_to_credits(
    db: AsyncSession, user: User, credits: int, now: datetime | None = None
) -> CreditConversion:
    """Trade ``credits * POINTS_PER_CREDIT`` points for ``credits`` AI credits, one way.

    Only points_balance drops, so the level (from points_lifetime) never changes. The
    conditional UPDATE never overdraws, so concurrent conversions cannot overspend.
    """
    if credits < 1:
        raise ValueError("credits must be positive")
    now = now or _now()
    cost = credits * POINTS_PER_CREDIT
    await _lock_user(db, user.id)
    row = (
        await db.execute(
            text(
                "UPDATE users SET points_balance = points_balance - :cost, "
                "credits_remaining = credits_remaining + :credits "
                "WHERE id = :uid AND points_balance >= :cost "
                "RETURNING points_balance, credits_remaining"
            ),
            {"cost": cost, "credits": credits, "uid": str(user.id)},
        )
    ).first()
    if row is None:
        raise InsufficientPointsError()
    ref = uuid.uuid4().hex
    await _insert_ledger(db, user.id, -cost, Reason.convert_credits.value, "credits", ref, now)
    # credit_action has no conversion value (adding one needs a migration), so this follows the
    # Pro trial: admin_grant with a reference naming the source.
    db.add(
        CreditTransaction(
            user_id=user.id,
            delta=credits,
            action=CreditAction.admin_grant,
            reference_id=f"points_conversion:{ref}",
        )
    )
    return CreditConversion(credits, cost, int(row[0]), int(row[1]))


def next_streak(last_active_on: date | None, streak_days: int, today: date) -> int:
    if last_active_on == today:
        return streak_days
    if last_active_on == today - timedelta(days=1):
        return streak_days + 1
    return 1


async def record_activity(db: AsyncSession, user: User, now: datetime | None = None) -> int:
    """Advance the daily streak; every 7th consecutive day awards streak_7. Returns points."""
    now = now or _now()
    today = now.date()
    if user.last_active_on == today:
        return 0
    streak = next_streak(user.last_active_on, int(user.streak_days or 0), today)
    await db.execute(
        text("UPDATE users SET streak_days = :s, last_active_on = :d WHERE id = :uid"),
        {"s": streak, "d": today, "uid": str(user.id)},
    )
    user.streak_days = streak
    user.last_active_on = today
    if streak % 7 == 0:
        return await award(db, user.id, Reason.streak_7, "streak", today.isoformat(), now=now)
    return 0


async def settle_visible_posts(
    db: AsyncSession, user_id: uuid.UUID | str, now: datetime | None = None
) -> int:
    """Pay post_visible for the caller's posts still visible after 24h (lazy, idempotent)."""
    now = now or _now()
    rows = (
        await db.execute(
            text(
                "SELECT p.id FROM discussion_posts p WHERE p.author_id = :uid "
                "AND p.status = 'visible' AND p.created_at <= :cutoff AND NOT EXISTS ("
                "SELECT 1 FROM points_transactions t WHERE t.user_id = :uid "
                "AND t.reason = 'post_visible' AND t.ref_type = 'discussion_post' "
                "AND t.ref_id = p.id::text) ORDER BY p.created_at LIMIT :n"
            ),
            {
                "uid": str(user_id),
                "cutoff": now - timedelta(hours=24),
                "n": DAILY_COUNT_CAPS[Reason.post_visible],
            },
        )
    ).all()
    total = 0
    for (post_id,) in rows:
        total += await award(
            db, user_id, Reason.post_visible, "discussion_post", str(post_id), now=now
        )
    return total


# ── Bounties and contribution awards ─────────────────────────────────────────


async def bounty_companies(db: AsyncSession, limit: int = 30) -> list[dict]:
    """Companies with fewer than BOUNTY_QUESTION_THRESHOLD approved questions (fewest first)."""
    rows = (
        await db.execute(
            text(
                "SELECT MIN(company) AS company, COUNT(*) AS n FROM interview_questions "
                "WHERE COALESCE(is_archived, false) = false AND COALESCE(company, '') <> '' "
                f"AND {published_sql()} "
                "GROUP BY lower(company) HAVING COUNT(*) < :t ORDER BY n, company LIMIT :lim"
            ),
            {"t": BOUNTY_QUESTION_THRESHOLD, "lim": limit},
        )
    ).all()
    return [
        {"company": company, "approved_questions": int(n), "multiplier": BOUNTY_MULTIPLIER}
        for company, n in rows
    ]


async def is_bounty_company(db: AsyncSession, company: str | None) -> bool:
    if not company or not company.strip():
        return False
    n = (
        await db.execute(
            text(
                "SELECT COUNT(*) FROM interview_questions WHERE lower(company) = lower(:c) "
                f"AND COALESCE(is_archived, false) = false AND {published_sql()}"
            ),
            {"c": company.strip()},
        )
    ).scalar()
    return int(n or 0) < BOUNTY_QUESTION_THRESHOLD


def _parse_date(value: object) -> date | None:
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value:
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


async def award_contribution(
    db: AsyncSession,
    contribution_id: str,
    user_id: uuid.UUID | str,
    kind: str,
    company: str | None,
    verification: dict | None,
    now: datetime | None = None,
) -> int:
    """Points for an approved resume / question contribution, plus referral credit."""
    now = now or _now()
    verification = verification or {}
    ref_id = str(contribution_id)
    total = 0
    if kind == "resume":
        # One award per distinct resume file; falls back to the contribution id.
        ref_id = str(verification.get("resume_sha256") or contribution_id)
        total += await award(db, user_id, Reason.resume_approved, "resume", ref_id, now=now)
    else:
        multiplier = contribution_multiplier(
            await is_bounty_company(db, company),
            _parse_date(verification.get("interview_date")),
            now.date(),
        )
        total += await award(
            db,
            user_id,
            Reason.contribution_approved,
            "contribution",
            ref_id,
            multiplier=multiplier,
            now=now,
        )
    if verification.get("email_proof"):
        total += await award(
            db, user_id, Reason.verification_bonus, "contribution", str(contribution_id), now=now
        )
    referrer = (
        await db.execute(
            text("SELECT referred_by_user_id FROM users WHERE id = :uid"), {"uid": str(user_id)}
        )
    ).scalar()
    if isinstance(referrer, uuid.UUID | str) and referrer:
        await award(db, referrer, Reason.referral_contribution, "referral", str(user_id), now=now)
    return total


async def clawback_contribution(
    db: AsyncSession,
    contribution_id: str,
    user_id: uuid.UUID | str,
    kind: str,
    verification: dict | None,
    now: datetime | None = None,
) -> int:
    """Reverse an approved contribution's awards with one removal penalty."""
    verification = verification or {}
    removed = 0
    if kind == "resume":
        ref = str(verification.get("resume_sha256") or contribution_id)
        removed += await clawback(
            db, user_id, Reason.resume_approved, "resume", ref, penalty=True, now=now
        )
    else:
        removed += await clawback(
            db,
            user_id,
            Reason.contribution_approved,
            "contribution",
            str(contribution_id),
            penalty=True,
            now=now,
        )
    removed += await clawback(
        db,
        user_id,
        Reason.verification_bonus,
        "contribution",
        str(contribution_id),
        penalty=False,
        now=now,
    )
    return removed


async def cast_review(
    db: AsyncSession,
    reviewer_id: uuid.UUID | str,
    item_type: str,
    item_id: str,
    decision: str,
    now: datetime | None = None,
) -> bool:
    """Record or change a reviewer's decision; False once the item has been resolved."""
    if item_type not in REVIEW_ITEM_TYPES or decision not in REVIEW_DECISIONS:
        raise ValueError("invalid review")
    row = (
        await db.execute(
            text(
                "INSERT INTO review_votes (reviewer_id, item_type, item_id, decision, created_at) "
                "VALUES (:uid, :t, :id, :d, :now) "
                "ON CONFLICT (reviewer_id, item_type, item_id) DO UPDATE "
                "SET decision = EXCLUDED.decision, created_at = EXCLUDED.created_at "
                "WHERE review_votes.outcome IS NULL RETURNING id"
            ),
            {
                "uid": str(reviewer_id),
                "t": item_type,
                "id": str(item_id),
                "d": decision,
                "now": now or _now(),
            },
        )
    ).first()
    return row is not None


async def resolve_reviews(
    db: AsyncSession, item_type: str, item_id: str, outcome: str, now: datetime | None = None
) -> int:
    """Settle open review votes on an item; matching reviewers earn review_match once each."""
    now = now or _now()
    rows = (
        await db.execute(
            text(
                "UPDATE review_votes SET outcome = :o, matched = (decision = :o), "
                "resolved_at = :now WHERE item_type = :t AND item_id = :id AND outcome IS NULL "
                "RETURNING reviewer_id, matched"
            ),
            {"o": outcome, "now": now, "t": item_type, "id": str(item_id)},
        )
    ).all()
    total = 0
    for reviewer_id, matched in rows:
        if matched:
            total += await award(
                db, reviewer_id, Reason.review_match, "review", f"{item_type}:{item_id}", now=now
            )
    return total
