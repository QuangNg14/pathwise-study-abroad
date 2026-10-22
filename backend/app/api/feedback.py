"""Public feedback intake; review lives under /admin/feedback."""

import re
from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.clerk import get_current_user_optional
from app.database import get_db
from app.models.feedback import Feedback
from app.models.user import User
from app.rate_limit import limiter
from app.services.consents import hash_ip
from app.utils.client_ip import client_ip

router = APIRouter()

# C0 controls except tab and newline, plus DEL and C1 controls.
_CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

FeedbackCategoryName = Literal["bug", "idea", "content", "other", "sales"]


def strip_control_chars(value: str) -> str:
    return _CONTROL_CHARS.sub("", value.replace("\r\n", "\n").replace("\r", "\n"))


class FeedbackCreate(BaseModel):
    category: FeedbackCategoryName
    message: str = Field(min_length=10, max_length=4000)
    email: str | None = Field(default=None, max_length=320)
    page_url: str | None = Field(default=None, max_length=500)
    locale: str | None = Field(default=None, max_length=20)
    # Honeypot: hidden in the form, so only bots fill it.
    website: str | None = Field(default=None, max_length=500)

    @field_validator("message", mode="before")
    @classmethod
    def _clean_message(cls, value: object) -> object:
        return strip_control_chars(value).strip() if isinstance(value, str) else value

    @field_validator("email", "page_url", "locale", mode="before")
    @classmethod
    def _clean_optional(cls, value: object) -> object:
        if isinstance(value, str):
            value = strip_control_chars(value).strip()
            return value or None
        return value

    @field_validator("email")
    @classmethod
    def _valid_email(cls, value: str | None) -> str | None:
        if value is not None and not _EMAIL_RE.match(value):
            raise ValueError("invalid email address")
        return value


class FeedbackReceived(BaseModel):
    status: Literal["received"] = "received"


@router.post("", status_code=201, response_model=FeedbackReceived)
@limiter.limit("5/hour")
async def submit_feedback(
    request: Request,
    body: FeedbackCreate,
    db: AsyncSession = Depends(get_db),
    user: User | None = Depends(get_current_user_optional),
) -> FeedbackReceived:
    """Store a feedback message; a filled honeypot gets the same 201 but nothing is stored."""
    if body.website:
        return FeedbackReceived()
    user_agent = request.headers.get("user-agent")
    db.add(
        Feedback(
            user_id=user.id if user else None,
            email=body.email,
            category=body.category,
            message=body.message,
            page_url=body.page_url,
            locale=body.locale,
            user_agent=strip_control_chars(user_agent)[:400] if user_agent else None,
            ip_hash=hash_ip(client_ip(request)),
        )
    )
    await db.commit()
    return FeedbackReceived()
