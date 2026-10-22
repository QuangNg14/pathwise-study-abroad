"""Mail transport, behind one seam.

Everything above this module builds a subject and two bodies and hands them
over; nothing above it knows whether the bytes leave through Gmail's SMTP or an
ESP's HTTP API. That is the point: the sending provider is an operational choice
that will change as the list grows, and it should not be a change to the digest
builder, the subscriber service or the API.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
import time
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Protocol

import httpx

logger = logging.getLogger(__name__)


class TransportError(RuntimeError):
    """Raised for a configuration problem, never for a single bad address."""


@dataclass(frozen=True)
class SendResult:
    """Per-recipient outcome.

    Returned rather than raised because a rejected address is an expected event
    once a list is real, not an exceptional one. A single bounce must not abort
    a run that is 400 addresses in.
    """

    ok: bool
    error: str | None = None


class EmailTransport(Protocol):
    def send(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        unsubscribe_url: str | None = None,
        unsubscribe_mailto: str | None = None,
    ) -> SendResult: ...


def _unsubscribe_headers(url: str | None, mailto: str | None) -> dict[str, str]:
    """RFC 8058 one-click unsubscribe headers; none for transactional mail."""
    if not url:
        return {}
    unsub = [f"<{url}>"]
    if mailto:
        unsub.append(f"<mailto:{mailto}>")
    return {
        "List-Unsubscribe": ", ".join(unsub),
        "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
    }


class SmtpTransport:
    """Plain SMTP with STARTTLS.

    Sends one message per recipient rather than one message with everyone in
    BCC. Bulk mail needs a per-recipient unsubscribe link, and BCC also leaks
    the whole list to anyone who opens the raw headers.
    """

    def __init__(
        self,
        *,
        host: str,
        port: int,
        user: str,
        password: str,
        from_email: str,
        from_name: str = "Pathwise Prep",
        use_starttls: bool = True,
        timeout: int = 30,
    ) -> None:
        if not user or not password:
            raise TransportError(
                "SMTP_USER and SMTP_PASSWORD must be set to send mail. See backend/.env.example."
            )
        self.host = host
        self.port = port
        self.user = user
        self.password = password
        self.from_email = from_email or user
        self.from_name = from_name
        self.use_starttls = use_starttls
        self.timeout = timeout

    def _message(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        unsubscribe_url: str | None,
        unsubscribe_mailto: str | None,
    ) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = formataddr((self.from_name, self.from_email))
        msg["To"] = to
        msg["Message-ID"] = make_msgid(domain=self.from_email.partition("@")[2] or None)
        # RFC 8058 one-click unsubscribe. Gmail and Yahoo have required this of
        # bulk senders since February 2024, and its absence is one of the
        # fastest ways to have a sending domain treated as spam.
        for name, value in _unsubscribe_headers(unsubscribe_url, unsubscribe_mailto).items():
            msg[name] = value
        msg["Auto-Submitted"] = "auto-generated"

        # Text first: a multipart/alternative is ordered least-rich to
        # most-rich, and clients render the last part they understand.
        msg.set_content(text)
        msg.add_alternative(html, subtype="html")
        return msg

    def send(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        unsubscribe_url: str | None = None,
        unsubscribe_mailto: str | None = None,
    ) -> SendResult:
        msg = self._message(
            to=to,
            subject=subject,
            html=html,
            text=text,
            unsubscribe_url=unsubscribe_url,
            unsubscribe_mailto=unsubscribe_mailto,
        )
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as server:
                if self.use_starttls:
                    server.starttls(context=ssl.create_default_context())
                server.login(self.user, self.password)
                server.send_message(msg)
            return SendResult(ok=True)
        except (smtplib.SMTPException, OSError, ssl.SSLError) as exc:
            # The address that failed is logged, not the body, and the caller
            # records the failure against the issue rather than retrying blindly.
            logger.warning("send to %s failed: %s: %s", to, type(exc).__name__, exc)
            return SendResult(ok=False, error=f"{type(exc).__name__}: {exc}")


class ResendTransport:
    """Resend HTTP API (https://resend.com/docs/api-reference/emails/send-email).

    401/403 mean a bad key or an unverified sending domain, which would fail every
    recipient, so they raise TransportError; anything else is a per-recipient result.
    """

    API_URL = "https://api.resend.com/emails"
    MAX_ATTEMPTS = 3

    def __init__(
        self,
        *,
        api_key: str,
        from_email: str,
        from_name: str = "Pathwise Prep",
        timeout: float = 15.0,
        client: httpx.Client | None = None,
    ) -> None:
        if not from_email:
            raise TransportError("EMAIL_FROM must be set when RESEND_API_KEY is set.")
        self.api_key = api_key
        # EMAIL_FROM may already be a full "Name <address>" mailbox.
        self.sender = from_email if "<" in from_email else formataddr((from_name, from_email))
        self.timeout = timeout
        self._client = client

    def send(
        self,
        *,
        to: str,
        subject: str,
        html: str,
        text: str,
        unsubscribe_url: str | None = None,
        unsubscribe_mailto: str | None = None,
    ) -> SendResult:
        payload: dict[str, object] = {
            "from": self.sender,
            "to": [to],
            "subject": subject,
            "html": html,
            "text": text,
        }
        headers = _unsubscribe_headers(unsubscribe_url, unsubscribe_mailto)
        if headers:
            payload["headers"] = headers
        client = self._client or httpx.Client(timeout=self.timeout)
        try:
            for attempt in range(1, self.MAX_ATTEMPTS + 1):
                try:
                    resp = client.post(
                        self.API_URL,
                        json=payload,
                        headers={"Authorization": f"Bearer {self.api_key}"},
                    )
                except httpx.HTTPError as exc:
                    logger.warning("send to %s failed: %s", to, type(exc).__name__)
                    return SendResult(ok=False, error=type(exc).__name__)
                if resp.status_code < 300:
                    return SendResult(ok=True)
                if resp.status_code in (401, 403):
                    raise TransportError(
                        f"Resend rejected the request (HTTP {resp.status_code}): check "
                        "RESEND_API_KEY and that the EMAIL_FROM domain is verified."
                    )
                if resp.status_code == 429 and attempt < self.MAX_ATTEMPTS:
                    time.sleep(min(float(resp.headers.get("retry-after") or 1), 5.0))
                    continue
                error = f"HTTP {resp.status_code}: {resp.text[:200]}"
                logger.warning("send to %s failed: %s", to, error)
                return SendResult(ok=False, error=error)
            return SendResult(ok=False, error="rate limited")
        finally:
            if self._client is None:
                client.close()


def get_transport(settings: object) -> EmailTransport:
    """Build the configured transport: Resend when RESEND_API_KEY is set, else SMTP."""
    from_name = getattr(settings, "newsletter_from_name", "Pathwise Prep")
    resend_key = getattr(settings, "resend_api_key", "")
    if resend_key:
        return ResendTransport(
            api_key=resend_key,
            from_email=(
                getattr(settings, "email_from", "")
                or getattr(settings, "newsletter_from_email", "")
            ),
            from_name=from_name,
        )
    return SmtpTransport(
        host=getattr(settings, "smtp_host", "smtp.gmail.com"),
        port=int(getattr(settings, "smtp_port", 587)),
        user=getattr(settings, "smtp_user", ""),
        password=getattr(settings, "smtp_password", ""),
        from_email=(
            getattr(settings, "newsletter_from_email", "") or getattr(settings, "smtp_user", "")
        ),
        from_name=getattr(settings, "newsletter_from_name", "Pathwise Prep"),
    )
