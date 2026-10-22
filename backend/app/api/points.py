"""Contribution points: balance and level, rules quiz, referrals, unlocks, Pro trial, bounties.

Points are earned only through the hooks in app.services.points and are never sold;
/points/convert trades them one way for AI credits.
"""

import secrets
from dataclasses import asdict
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user
from app.database import get_db
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import User, UserTier
from app.rate_limit import limiter
from app.services import discord, points
from app.services.entitlements import UNLOCK_ITEM_TYPES

router = APIRouter(prefix="/points", tags=["points"])

REFERRAL_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
REFERRAL_CODE_LENGTH = 8

QUIZ: list[dict] = [
    {
        "question": "May you include an interviewer's or recruiter's name in a post?",
        "options": ["Yes, it adds credibility", "No, names and contact details are removed"],
        "answer": 1,
    },
    {
        "question": "What happens when a moderator removes your content?",
        "options": [
            "Nothing",
            "The points it earned are reversed and 10 points are deducted",
            "Your account is deleted",
        ],
        "answer": 1,
    },
    {
        "question": "Can points be bought with money?",
        "options": ["Yes", "No, points are only earned by contributing"],
        "answer": 1,
    },
    {
        "question": "What do 5 points buy?",
        "options": [
            "A month of Pro",
            "30 days of access to one locked resume or question detail",
            "10 AI credits",
        ],
        "answer": 1,
    },
    {
        "question": "Whose votes count toward a post's score?",
        "options": [
            "Anyone, including your own votes",
            "Level 1+ members whose accounts are older than 3 days",
        ],
        "answer": 1,
    },
]


class QuizAnswers(BaseModel):
    answers: list[int] = Field(..., min_length=1, max_length=20)


class ReferralBody(BaseModel):
    code: str = Field(..., min_length=4, max_length=16)


class UnlockBody(BaseModel):
    item_type: str = Field(..., pattern="^(resume|interview_question|structured_question)$")
    item_id: str = Field(..., min_length=1, max_length=120)


class ConvertBody(BaseModel):
    credits: int = Field(..., ge=1, le=points.CONVERT_MAX_CREDITS)


def _now() -> datetime:
    return datetime.now(UTC)


def _new_referral_code() -> str:
    return "".join(secrets.choice(REFERRAL_ALPHABET) for _ in range(REFERRAL_CODE_LENGTH))


async def _ensure_referral_code(db: AsyncSession, user: User) -> str | None:
    if user.referral_code:
        return user.referral_code
    for _ in range(3):
        code = _new_referral_code()
        row = (
            await db.execute(
                text(
                    "UPDATE users SET referral_code = :c WHERE id = :uid "
                    "AND referral_code IS NULL "
                    "AND NOT EXISTS (SELECT 1 FROM users WHERE referral_code = :c) "
                    "RETURNING referral_code"
                ),
                {"c": code, "uid": str(user.id)},
            )
        ).first()
        if row is not None:
            user.referral_code = row[0]
            return user.referral_code
    return None


def _pro_trial_state(user: User, level: int) -> dict:
    used = user.pro_trial_used_at is not None
    return {
        "level_required": points.PRO_TRIAL_LEVEL,
        "days": points.PRO_TRIAL_DAYS,
        "credits": points.PRO_TRIAL_CREDITS,
        "used": used,
        "eligible": not used and level >= points.PRO_TRIAL_LEVEL and user.tier == UserTier.free,
    }


@router.get("/me")
async def my_points(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await points.settle_visible_posts(db, user.id)
    code = await _ensure_referral_code(db, user)
    await db.commit()
    await db.refresh(user)
    history = (
        await db.execute(
            text(
                "SELECT delta, reason, ref_type, created_at FROM points_transactions "
                "WHERE user_id = :uid ORDER BY created_at DESC LIMIT 20"
            ),
            {"uid": str(user.id)},
        )
    ).all()
    quiz_done = (
        await db.execute(
            text("SELECT 1 FROM points_transactions WHERE user_id = :uid AND reason = :r LIMIT 1"),
            {"uid": str(user.id), "r": points.Reason.rules_quiz.value},
        )
    ).first() is not None
    prog = points.progress(user)
    return {
        "balance": int(user.points_balance or 0),
        "lifetime": int(user.points_lifetime or 0),
        "level": prog.level,
        "level_name": prog.name,
        "lifetime_level": prog.lifetime_level,
        "decayed": prog.decayed,
        "next_level_name": prog.next_level_name,
        "points_to_next": prog.points_to_next,
        "thresholds": list(points.LEVEL_THRESHOLDS),
        "level_names": list(points.LEVEL_NAMES),
        "streak_days": int(user.streak_days or 0),
        "last_contribution_at": user.last_contribution_at,
        "decay_days": points.DECAY_DAYS,
        "unlock_cost": points.UNLOCK_COST,
        "unlock_days": points.UNLOCK_DAYS,
        "points_per_credit": points.POINTS_PER_CREDIT,
        "convert_max_credits": points.CONVERT_MAX_CREDITS,
        "can_vote": points.can_vote(user),
        "can_review": points.can_review(user),
        "earns_points": not points.is_pathwise_account(user),
        "quiz_done": quiz_done,
        "referral_code": code,
        "referred": user.referred_by_user_id is not None,
        "pro_trial": _pro_trial_state(user, prog.level),
        "history": [
            {"delta": d, "reason": r, "ref_type": t, "created_at": c} for d, r, t, c in history
        ],
    }


@router.get("/quiz")
async def get_quiz(_: User = Depends(get_current_user)) -> dict:
    return {
        "points": points.POINTS[points.Reason.rules_quiz],
        "questions": [{"question": q["question"], "options": q["options"]} for q in QUIZ],
    }


@router.post("/quiz")
@limiter.limit("10/hour")
async def submit_quiz(
    request: Request,
    body: QuizAnswers,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    wrong = [
        idx
        for idx, q in enumerate(QUIZ)
        if idx >= len(body.answers) or body.answers[idx] != q["answer"]
    ]
    if wrong:
        return {"passed": False, "wrong": wrong, "awarded": 0}
    awarded = await points.award(db, user.id, points.Reason.rules_quiz, "quiz", "rules")
    await db.commit()
    return {"passed": True, "wrong": [], "awarded": awarded}


@router.post("/referral")
@limiter.limit("10/hour")
async def redeem_referral(
    request: Request,
    body: ReferralBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if user.referred_by_user_id is not None:
        raise HTTPException(409, "A referral code is already linked to your account.")
    referrer = (
        await db.execute(
            text("SELECT id FROM users WHERE referral_code = :c"),
            {"c": body.code.strip().upper()},
        )
    ).first()
    if referrer is None or str(referrer[0]) == str(user.id):
        raise HTTPException(404, "Referral code not found.")
    await db.execute(
        text(
            "UPDATE users SET referred_by_user_id = :rid WHERE id = :uid "
            "AND referred_by_user_id IS NULL"
        ),
        {"rid": str(referrer[0]), "uid": str(user.id)},
    )
    await db.commit()
    return {"linked": True}


@router.post("/unlock")
@limiter.limit("30/hour")
async def unlock_item(
    request: Request,
    body: UnlockBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    if body.item_type not in UNLOCK_ITEM_TYPES.values():
        raise HTTPException(400, "This item cannot be unlocked with points.")
    try:
        expires = await points.spend_unlock(db, user, body.item_type, body.item_id)
    except points.InsufficientPointsError as exc:
        await db.rollback()
        raise HTTPException(
            402, f"Unlocking costs {points.UNLOCK_COST} points; contribute to earn more."
        ) from exc
    await db.commit()
    await db.refresh(user)
    return {
        "item_type": body.item_type,
        "item_id": body.item_id,
        "expires_at": expires,
        "balance": int(user.points_balance or 0),
    }


@router.post("/convert")
@limiter.limit("30/hour")
async def convert_points(
    request: Request,
    body: ConvertBody,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        conversion = await points.convert_to_credits(db, user, body.credits)
    except points.InsufficientPointsError as exc:
        await db.rollback()
        raise HTTPException(
            402,
            f"Each AI credit costs {points.POINTS_PER_CREDIT} points; contribute to earn more.",
        ) from exc
    await db.commit()
    return asdict(conversion)


@router.post("/pro-trial")
async def start_pro_trial(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    state = _pro_trial_state(user, points.user_level(user))
    if not state["eligible"]:
        raise HTTPException(
            403,
            f"The {points.PRO_TRIAL_DAYS}-day Pro trial opens once at Level "
            f"{points.PRO_TRIAL_LEVEL} for free accounts.",
        )
    now = _now()
    claimed = (
        await db.execute(
            text(
                "UPDATE users SET pro_trial_used_at = :now, tier = 'pro', tier_expires_at = :exp, "
                "credits_remaining = credits_remaining + :credits "
                "WHERE id = :uid AND pro_trial_used_at IS NULL AND tier = 'free' RETURNING id"
            ),
            {
                "now": now,
                "exp": now + timedelta(days=points.PRO_TRIAL_DAYS),
                "credits": points.PRO_TRIAL_CREDITS,
                "uid": str(user.id),
            },
        )
    ).first()
    if claimed is None:
        raise HTTPException(409, "The Pro trial has already been used.")
    db.add(
        CreditTransaction(
            user_id=user.id,
            delta=points.PRO_TRIAL_CREDITS,
            action=CreditAction.admin_grant,
            reference_id="pro_trial",
        )
    )
    await db.commit()
    discord.schedule_sync(user.id)
    return {
        "tier": UserTier.pro.value,
        "expires_at": now + timedelta(days=points.PRO_TRIAL_DAYS),
        "credits": points.PRO_TRIAL_CREDITS,
    }


@router.get("/bounties")
async def bounties(
    limit: int = Query(30, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return {
        "threshold": points.BOUNTY_QUESTION_THRESHOLD,
        "multiplier": points.BOUNTY_MULTIPLIER,
        "companies": await points.bounty_companies(db, limit),
    }
