"""
PlatformUsage — daily aggregated counters for all external service calls.

One row per calendar date. On each AI call or R2 operation the relevant
counter is incremented via an atomic UPDATE ... SET col = col + N.

Costs are estimated from token counts using the pricing constants below.
"""

import uuid
from datetime import date

from sqlalchemy import BigInteger, Date, Float, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base

# ── Pricing constants (USD per 1M tokens) ─────────────────────────────────────
# claude-haiku-4-5-20251001
HAIKU_INPUT_PRICE_PER_M = 0.80
HAIKU_OUTPUT_PRICE_PER_M = 4.00
# text-embedding-3-small
EMBED_PRICE_PER_M = 0.02


def estimate_anthropic_cost(tokens_in: int, tokens_out: int) -> float:
    return (tokens_in * HAIKU_INPUT_PRICE_PER_M + tokens_out * HAIKU_OUTPUT_PRICE_PER_M) / 1_000_000


def estimate_openai_cost(tokens: int) -> float:
    return tokens * EMBED_PRICE_PER_M / 1_000_000


class PlatformUsage(Base):
    __tablename__ = "platform_usage"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    # One row per calendar day
    usage_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # ── Anthropic (claude-haiku-4-5) ──────────────────────────────────────────
    anthropic_tokens_in: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    anthropic_tokens_out: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    anthropic_requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Estimated cost in USD
    anthropic_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # ── OpenAI (text-embedding-3-small) ───────────────────────────────────────
    openai_tokens: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    openai_requests: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    openai_cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)

    # ── Cloudflare R2 ─────────────────────────────────────────────────────────
    # Class A = write operations (PUT, POST, LIST) — costs $4.50/M after free tier
    r2_class_a_ops: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    # Class B = read operations (GET, HEAD) — costs $0.36/M after free tier
    r2_class_b_ops: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)
    # Approximate bytes stored (sampled, not exact)
    r2_bytes_stored: Mapped[int] = mapped_column(BigInteger, default=0, nullable=False)

    # ── Clerk ─────────────────────────────────────────────────────────────────
    # New user sign-ups on this date (proxy for MAU growth)
    clerk_new_users: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    __table_args__ = (UniqueConstraint("usage_date", name="uq_platform_usage_date"),)
