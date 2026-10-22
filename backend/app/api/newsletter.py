"""Public newsletter endpoints: subscribe, confirm, unsubscribe.

Unauthenticated by design, like ``v6_library``. These are reached from a footer
form and from links inside email, where there is no session to speak of, so all
three actions are authorised by possession of a token rather than by a login.
"""

from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.database import get_db
from app.rate_limit import limiter
from app.services.newsletter import (
    confirm_url,
    get_transport,
    looks_like_email,
    service,
    unsubscribe_url,
)
from app.services.newsletter.transport import TransportError

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/newsletter", tags=["newsletter"])
settings = get_settings()

# Identical for every outcome. A response that varied by whether the address was
# already subscribed would turn this endpoint into a way to test whether a given
# person is on the list.
_ACCEPTED = "Check your inbox to confirm your subscription."


class SubscribeRequest(BaseModel):
    email: str = Field(..., max_length=320)
    source: str | None = Field(default=None, max_length=60)
    career_track: str | None = Field(default=None, max_length=30)


class SubscribeResponse(BaseModel):
    status: str = "ok"
    message: str = _ACCEPTED


def _page(title: str, body: str, *, ok: bool = True) -> HTMLResponse:
    """A small standalone page for the mail-client side of the flow.

    Self-contained and dependency-free: it is opened from an email, possibly in
    a client's in-app browser with no session and no JavaScript.
    """
    accent = "#0f766e" if ok else "#b91c1c"
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · Pathwise Prep</title></head>
<body style="margin:0;min-height:100vh;display:flex;align-items:center;
             justify-content:center;background:#f5f5f4;
             font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;">
  <div style="max-width:420px;padding:40px 32px;background:#fff;border-radius:14px;
              box-shadow:0 1px 3px rgba(0,0,0,.08);text-align:center;">
    <div style="font-size:22px;font-weight:700;letter-spacing:-0.02em;color:#1c1917;">
      Pathwise <span style="color:{accent};">Prep</span>
    </div>
    <h1 style="font-size:18px;margin:20px 0 8px;color:#1c1917;">{title}</h1>
    <p style="font-size:14px;line-height:1.6;color:#57534e;margin:0;">{body}</p>
    <a href="{settings.public_site_url.rstrip("/")}/applications"
       style="display:inline-block;margin-top:24px;background:{accent};color:#fff;
              text-decoration:none;font-size:14px;font-weight:600;
              padding:10px 18px;border-radius:7px;">Go to Pathwise Prep</a>
  </div>
</body></html>"""
    )


@router.post("/subscribe", response_model=SubscribeResponse)
@limiter.limit("5/minute")
async def subscribe(
    request: Request,
    body: SubscribeRequest,
    db: AsyncSession = Depends(get_db),
) -> SubscribeResponse:
    """Record a pending subscription and email a confirmation link.

    Rate limited per IP: without it this endpoint is a way to have our domain
    send unsolicited mail to arbitrary addresses, which is both abusive and the
    quickest route to being blacklisted.
    """
    address = body.email.strip().lower()
    if not looks_like_email(address):
        # Still a 200. A validation error that distinguishes "malformed" from
        # "unavailable" is fine, but there is nothing here worth a different
        # response shape, and the client shows one message either way.
        return SubscribeResponse(
            message="That address does not look right. Check it and try again."
        )

    outcome = await service.subscribe(
        db,
        email=address,
        source=body.source,
        career_track=body.career_track,
    )
    if outcome is None:
        return SubscribeResponse()

    await db.commit()

    if outcome.should_send:
        await send_confirmation_email(address, outcome.subscriber)

    return SubscribeResponse()


async def send_confirmation_email(address: str, subscriber) -> None:
    """Email the double opt-in link. Also used when a signed-in user grants marketing consent."""
    link = confirm_url(settings.public_api_url, subscriber.confirm_token or "")
    subject = "Confirm your Pathwise Prep subscription"
    text = (
        "Confirm your subscription to the Pathwise Prep weekly digest:\n\n"
        f"{link}\n\n"
        "If you did not sign up, ignore this message and nothing further will "
        "be sent to this address."
    )
    html = (
        f"<p>Confirm your subscription to the Pathwise Prep weekly digest.</p>"
        f'<p><a href="{link}">Confirm my subscription</a></p>'
        f'<p style="color:#57534e;font-size:13px;">If you did not sign up, ignore this '
        f"message and nothing further will be sent to this address.</p>"
    )
    # smtplib is blocking, so it goes to a thread. Sending inline would stall
    # the event loop for every other request for the length of an SMTP
    # handshake. A delivery failure is logged, not raised: the subscription
    # is already recorded and an operator can re-send.
    try:
        transport = get_transport(settings)
        result = await asyncio.to_thread(
            transport.send,
            to=address,
            subject=subject,
            html=html,
            text=text,
            unsubscribe_url=unsubscribe_url(settings.public_api_url, subscriber.unsubscribe_token),
        )
        if not result.ok:
            logger.warning("confirmation email to %s failed: %s", address, result.error)
    except TransportError as exc:
        logger.warning("confirmation email to %s not sent: %s", address, exc)


@router.get("/confirm", response_class=HTMLResponse)
async def confirm(token: str = Query(""), db: AsyncSession = Depends(get_db)) -> HTMLResponse:
    row = await service.confirm(db, token)
    if row is None:
        await db.commit()
        return _page(
            "Link expired",
            "That confirmation link is no longer valid. Subscribe again and a fresh "
            "one will be sent.",
            ok=False,
        )
    await db.commit()
    return _page(
        "You are subscribed",
        "You will get the Pathwise Prep weekly digest, with the newest roles and "
        "resources. Every email has a one-click unsubscribe.",
    )


@router.get("/unsubscribe", response_class=HTMLResponse)
async def unsubscribe(token: str = Query(""), db: AsyncSession = Depends(get_db)) -> HTMLResponse:
    row = await service.unsubscribe_by_token(db, token)
    await db.commit()
    if row is None:
        # Not an error page: a stale link is the common case for someone who has
        # already left, and telling them so is friendlier than a failure.
        return _page(
            "Already unsubscribed",
            "This address is not on the Pathwise Prep mailing list, "
            "so there is nothing left to do.",
        )
    return _page(
        "You are unsubscribed",
        "You will not receive further Pathwise Prep emails. You can subscribe again at any time.",
    )


@router.post("/unsubscribe")
@limiter.limit("20/minute")
async def unsubscribe_one_click(
    request: Request, token: str = Query(""), db: AsyncSession = Depends(get_db)
) -> dict:
    """The RFC 8058 one-click target.

    Mail clients POST here themselves when someone uses the unsubscribe control
    in their inbox, so the response is JSON rather than a page: no human sees it.
    The token rides in the query string because the POST body is the client's
    own ``List-Unsubscribe=One-Click`` value and is not ours to redefine.
    """
    await service.unsubscribe_by_token(db, token)
    await db.commit()
    return {"status": "ok"}
