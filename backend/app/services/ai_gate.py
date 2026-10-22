"""Guards shared by every route that calls an LLM provider.

- Signup consents: HTTP 403 {"detail": "consent_required"} until a non-staff user holds the
  current terms and cross_border_transfer grants.
- AI-processing consent: HTTP 403 {"detail": "ai_consent_required"} until the user has
  an active ai_processing grant in user_consents.
- Monthly budget kill switch: HTTP 503 once month-to-date tracked spend reaches the budget.
- Atomic credit charge (HTTP 402 when short), refunded when the provider call fails.
- Usage tracking for non-streaming calls, committed so the kill switch can see it.
"""

import logging
import uuid
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.consent import ConsentPurpose
from app.models.credit_transaction import CreditAction, CreditTransaction
from app.models.user import User
from app.services import analytics, llm_tracing
from app.services.consents import active_consent, ensure_signup_consents
from app.services.roles import bypasses_limits
from app.services.usage_service import Provider, UsageService

logger = logging.getLogger(__name__)

SSE_DONE = "data: [DONE]\n\n"

# Credit cost per LLM feature that has no dedicated credit_action enum value. Adding enum
# values needs a Postgres migration, so these debits reuse suggest_content and carry the
# feature name in reference_id ("<feature>:<reference>").
AI_FEATURE_COSTS: dict[str, int] = {
    "mock_interview_grade": 1,
    "mock_interview_ask": 1,
    "mock_interview_tailor": 2,
    "outreach_generate": 1,
    "project_brainstorm": 2,
    "profile_extract": 2,
    "resume_parse": 2,
    "practice_feedback": 1,
    "autofill_jd": 1,
    "linkedin_optimize": 2,
    "negotiation_advice": 2,
    # Study-abroad pillars. advisor_search, outreach_check and citation_check are charged
    # only beyond the free caps and are not LLM calls (spend_credits, not charge_ai_feature).
    "advisor_search": 1,
    "lab_summary": 2,
    "citation_check": 1,
    "outreach_check": 1,
    "sop_coach": 5,
    "recommender_brief": 2,
    "rubric_grade": 1,
}
_FEATURE_ACTION = CreditAction.suggest_content


@dataclass(frozen=True)
class CreditCharge:
    user_id: uuid.UUID
    action: CreditAction
    cost: int
    reference_id: str | None


AI_CONSENT_REQUIRED = "ai_consent_required"


async def ensure_ai_consent(db: AsyncSession, user: User) -> None:
    """Raise HTTP 403 until the user has consented to sending their text to the AI provider.

    The signup consents come first (detail "consent_required"): AI processing implies the
    cross-border transfer that consent covers.
    """
    await ensure_signup_consents(db, user)
    if await active_consent(db, user.id, ConsentPurpose.ai_processing) is None:
        raise HTTPException(status_code=403, detail=AI_CONSENT_REQUIRED)
    llm_tracing.set_user(user.id)


async def ensure_ai_allowed(db: AsyncSession, user: User, provider: Provider = "anthropic") -> None:
    """Consent, then the budget kill switch: the gate for LLM routes that charge later."""
    await ensure_ai_consent(db, user)
    await ensure_ai_budget(db, provider)


async def ensure_ai_budget(db: AsyncSession, provider: Provider = "anthropic") -> None:
    """Raise HTTP 503 when the provider's month-to-date tracked spend has reached its budget."""
    settings = get_settings()
    budget = (
        settings.anthropic_monthly_budget_usd
        if provider == "anthropic"
        else settings.openai_monthly_budget_usd
    )
    spent = await UsageService(db).month_to_date_cost(provider)
    if spent >= budget:
        logger.error(
            "AI kill switch engaged: %s spend $%.2f >= budget $%.2f", provider, spent, budget
        )
        raise HTTPException(
            status_code=503,
            detail={
                "error": "ai_budget_exhausted",
                "message": "AI features are temporarily unavailable. Please try again later.",
            },
        )


async def spend_credits(
    db: AsyncSession,
    user: User,
    action: CreditAction,
    cost: int,
    reference_id: str | None = None,
) -> CreditCharge:
    """Atomically deduct credits, write the audit row and commit.

    Raises HTTP 402 if the user has insufficient credits. The conditional UPDATE keeps the
    balance from going negative under concurrent requests. Staff are never charged.
    """
    if bypasses_limits(user):
        return CreditCharge(user_id=user.id, action=action, cost=0, reference_id=reference_id)
    result = await db.execute(
        update(User)
        .where(User.id == user.id, User.credits_remaining >= cost)
        .values(credits_remaining=User.credits_remaining - cost)
        .returning(User.credits_remaining)
    )
    row = result.fetchone()
    if row is None:
        raise HTTPException(
            status_code=402,
            detail={
                "error": "insufficient_credits",
                "message": "You have run out of credits. Purchase more to continue.",
                "credits_remaining": user.credits_remaining,
            },
        )
    user.credits_remaining = row[0]
    db.add(
        CreditTransaction(user_id=user.id, delta=-cost, action=action, reference_id=reference_id)
    )
    # Committed before the provider call so no row lock is held while the LLM responds.
    await db.commit()
    feature = (reference_id or "").split(":", 1)[0]
    analytics.capture(
        user.clerk_id,
        "ai_call",
        {"action": action.value, "feature": feature if feature in AI_FEATURE_COSTS else None},
    )
    return CreditCharge(user_id=user.id, action=action, cost=cost, reference_id=reference_id)


async def charge_ai_feature(
    db: AsyncSession,
    user: User,
    feature: str,
    reference: str | None = None,
    provider: Provider = "anthropic",
) -> CreditCharge:
    """Consent, budget kill switch, then the credit charge for one LLM call of ``feature``."""
    await ensure_ai_allowed(db, user, provider)
    reference_id = f"{feature}:{reference}" if reference else feature
    return await spend_credits(db, user, _FEATURE_ACTION, AI_FEATURE_COSTS[feature], reference_id)


async def refund_credits(db: AsyncSession, charge: CreditCharge) -> None:
    """Return a charge after a failed provider call, recorded as a compensating audit row."""
    if charge.cost == 0:
        return
    try:
        await db.execute(
            update(User)
            .where(User.id == charge.user_id)
            .values(credits_remaining=User.credits_remaining + charge.cost)
        )
        db.add(
            CreditTransaction(
                user_id=charge.user_id,
                delta=charge.cost,
                action=charge.action,
                reference_id=f"refund:{charge.reference_id or ''}",
            )
        )
        await db.commit()
    except Exception:
        logger.error(
            "Failed to refund %d credits to user %s",
            charge.cost,
            charge.user_id,
            exc_info=True,
        )


@asynccontextmanager
async def refund_on_error(db: AsyncSession, charge: CreditCharge) -> AsyncIterator[None]:
    try:
        yield
    except Exception:
        await refund_credits(db, charge)
        raise


async def refund_unless_completed(
    stream: AsyncGenerator[str, None], db: AsyncSession, charge: CreditCharge
) -> AsyncGenerator[str, None]:
    """Pass an SSE stream through, refunding if it fails or ends without the DONE event.

    A client disconnect closes the generator with GeneratorExit, which is not refunded
    because the provider tokens were already spent.
    """
    completed = False
    try:
        async for chunk in stream:
            completed = completed or chunk == SSE_DONE
            yield chunk
    except Exception:
        await refund_credits(db, charge)
        raise
    if not completed:
        await refund_credits(db, charge)


async def track_anthropic_usage(db: AsyncSession, message: Any) -> None:
    """Record a non-streaming Claude response's token usage and commit it."""
    try:
        await UsageService(db).track_anthropic(
            tokens_in=message.usage.input_tokens,
            tokens_out=message.usage.output_tokens,
        )
        await db.commit()
    except Exception:
        logger.warning("Failed to record Anthropic usage", exc_info=True)
