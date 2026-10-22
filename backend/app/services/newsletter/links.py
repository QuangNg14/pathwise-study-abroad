"""Absolute URLs for the opt-in flow. Pure, so the shapes are testable.

Both take the API's base URL, not the frontend's. In development those are
different ports (3000 and 8000) and in production different hostnames, so the
caller passes ``settings.public_api_url``; a link built from the frontend URL
would land on Next.js and 404.

The base carries any path prefix the deployment puts in front of the API. The
app itself mounts routers at the root (``/newsletter/confirm``), but
``frontend/vercel.json`` rewrites ``/api/:path*`` to the backend host, so a
deployed ``PUBLIC_API_URL`` is expected to include that ``/api``. Keeping the
prefix in configuration rather than in this module means a gateway change does
not silently break every unsubscribe link already sitting in someone's inbox.
"""

from __future__ import annotations

from urllib.parse import urlencode


def _base(api_url: str) -> str:
    return (api_url or "").rstrip("/")


def confirm_url(api_url: str, token: str) -> str:
    """A confirmation arrives from a mail client that may have no session, may
    be on a different device than the one that subscribed, and may have images
    and scripts disabled, so the link has to work with a bare GET."""
    return f"{_base(api_url)}/newsletter/confirm?{urlencode({'token': token})}"


def unsubscribe_url(api_url: str, token: str) -> str:
    return f"{_base(api_url)}/newsletter/unsubscribe?{urlencode({'token': token})}"


# There is deliberately no mailto unsubscribe helper here. ``List-Unsubscribe``
# accepts one, but a mailto pointing at a mailbox nobody reads is a worse user
# experience than no alternative at all: the person believes they have left and
# they have not. The URL form, paired with ``List-Unsubscribe-Post:
# List-Unsubscribe=One-Click``, is the one that satisfies Gmail and Yahoo's bulk
# sender rules, and it works.
