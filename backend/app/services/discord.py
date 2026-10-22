"""Discord account link (OAuth2: identify + guilds.join) and role sync for linked members.

Desired managed roles come from the user's state:
  plan          Free, Pro (pro, pathwise, team) or Max; lapsed time-limited access counts as Free
  contribution  Contributor at level 1-2, Expert at level 3+, with a pillar_expert grant or for a
                LEGACY_EXPERT_DISCORD_IDS account; Contributor instead when the guild has no Expert
  staff         Moderator for admin, content_moderator and data_moderator
Only MANAGED_ROLE_NAMES are ever added or removed; other roles on the member are left alone.
Role ids are looked up by name in the guild (layout: infra/discord/server.yaml).

Sync runs on link, after entitlement changes (schedule_sync, fire and forget) and in the
reconcile job (scripts/discord/discord_reconcile.py). Everything is a no-op unless the
DISCORD_* settings are configured.
"""

import asyncio
import base64
import hashlib
import hmac
import logging
import secrets
import time
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote, urlencode

import httpx
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.models.user import PAID_TIERS, PRO_TIERS, User, UserTier
from app.models.user_role import Role
from app.services import points
from app.services.roles import bypasses_limits, loaded_roles

logger = logging.getLogger(__name__)

API_BASE = "https://discord.com/api/v10"
AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
OAUTH_SCOPES = "identify guilds.join"
STATE_TTL = timedelta(minutes=10)
AUDIT_REASON = "Pathwise Prep account role sync"
USER_AGENT = "DiscordBot (https://www.pathwiseprep.com, 1.0) pathwise-api"

MANAGED_ROLE_NAMES = ("Free", "Contributor", "Expert", "Pro", "Max", "Moderator")
# Guilds may omit these (Pathwise Prep Community has no Expert); Member is never managed.
OPTIONAL_ROLE_NAMES = ("Expert", "Member")
EXPERT_LEVEL = 3
# Discord user ids of members who held the server's former Mentor role (now Expert). Linking
# one of these accounts keeps Expert regardless of in-app level.
LEGACY_EXPERT_DISCORD_IDS: frozenset[str] = frozenset()
_ROLE_CACHE_SECONDS = 300
_MAX_RETRIES = 3

# Tests swap in an httpx.MockTransport.
_transport: httpx.AsyncBaseTransport | None = None
_role_cache: tuple[float, dict[str, str]] | None = None
_background: set[asyncio.Task] = set()


class DiscordAPIError(RuntimeError):
    def __init__(self, status: int, path: str, body: Any) -> None:
        self.status = status
        self.code = body.get("code") if isinstance(body, dict) else None
        super().__init__(f"Discord {path} -> {status} (code={self.code})")


@dataclass
class SyncResult:
    in_guild: bool
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)


# ── Desired roles ──────────────────────────────────────────────────────────────


def effective_tier(user: User, now: datetime | None = None) -> UserTier:
    expires = user.tier_expires_at
    if user.tier in PAID_TIERS and expires is not None and expires <= (now or datetime.now(UTC)):
        return UserTier.free
    return user.tier


def desired_role_names(user: User, now: datetime | None = None) -> set[str]:
    staff = bypasses_limits(user)
    tier = UserTier.max if staff else effective_tier(user, now)
    names = {"Max" if tier == UserTier.max else "Pro" if tier in PRO_TIERS else "Free"}
    level = points.user_level(user, now)
    pillar_expert = any(g.role == Role.pillar_expert.value for g in loaded_roles(user))
    legacy_expert = user.discord_user_id in LEGACY_EXPERT_DISCORD_IDS
    if pillar_expert or legacy_expert or level >= EXPERT_LEVEL:
        names.add("Expert")
    elif level >= 1:
        names.add("Contributor")
    if staff:
        names.add("Moderator")
    return names


# ── OAuth state ────────────────────────────────────────────────────────────────


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _sign(payload: str) -> str:
    key = get_settings().discord_client_secret.encode()
    return _b64(hmac.new(key, payload.encode(), hashlib.sha256).digest())


def sign_state(user_id: uuid.UUID, now: datetime | None = None) -> str:
    """Opaque state binding the OAuth round trip to one user for STATE_TTL."""
    expires = int(((now or datetime.now(UTC)) + STATE_TTL).timestamp())
    payload = f"{user_id}.{expires}.{secrets.token_urlsafe(12)}"
    return f"{_b64(payload.encode())}.{_sign(payload)}"


def verify_state(state: str, user_id: uuid.UUID, now: datetime | None = None) -> bool:
    try:
        encoded, signature = state.split(".", 1)
        payload = _unb64(encoded).decode()
        uid, expires, _nonce = payload.split(".", 2)
    except ValueError:
        return False
    if not hmac.compare_digest(signature, _sign(payload)):
        return False
    if uid != str(user_id):
        return False
    return int(expires) >= int((now or datetime.now(UTC)).timestamp())


def authorize_url(user_id: uuid.UUID) -> str:
    settings = get_settings()
    query = urlencode(
        {
            "client_id": settings.discord_client_id,
            "redirect_uri": settings.discord_redirect_uri,
            "response_type": "code",
            "scope": OAUTH_SCOPES,
            "state": sign_state(user_id),
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


# ── HTTP ───────────────────────────────────────────────────────────────────────


async def _request(
    method: str,
    path: str,
    *,
    bearer: str | None = None,
    json: Any = None,
    data: dict | None = None,
    auth: tuple[str, str] | None = None,
) -> tuple[int, Any]:
    """Call the API with the bot token (or a user bearer token); retries 429 after retry_after."""
    headers = {"User-Agent": USER_AGENT}
    if bearer:
        headers["Authorization"] = f"Bearer {bearer}"
    elif auth is None:
        headers["Authorization"] = f"Bot {get_settings().discord_bot_token}"
    if method in ("POST", "PUT", "PATCH", "DELETE") and bearer is None and auth is None:
        headers["X-Audit-Log-Reason"] = quote(AUDIT_REASON)
    async with httpx.AsyncClient(base_url=API_BASE, transport=_transport, timeout=15) as client:
        for attempt in range(_MAX_RETRIES + 1):
            response = await client.request(
                method, path, headers=headers, json=json, data=data, auth=auth
            )
            if response.status_code != 429 or attempt == _MAX_RETRIES:
                break
            try:
                delay = float(response.json().get("retry_after", 1))
            except ValueError:
                delay = float(response.headers.get("Retry-After") or 1)
            await asyncio.sleep(min(max(delay, 0.0), 10.0))
    body: Any = None
    if response.content:
        try:
            body = response.json()
        except ValueError:
            body = response.text
    if response.status_code >= 400:
        raise DiscordAPIError(response.status_code, path, body)
    return response.status_code, body


async def exchange_code(code: str) -> str:
    """Authorization code -> user access token (used once for identify and guilds.join)."""
    settings = get_settings()
    _, body = await _request(
        "POST",
        "/oauth2/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": settings.discord_redirect_uri,
        },
        auth=(settings.discord_client_id, settings.discord_client_secret),
    )
    return str(body["access_token"])


async def fetch_identity(access_token: str) -> dict:
    _, body = await _request("GET", "/users/@me", bearer=access_token)
    return body


async def guild_role_ids(*, refresh: bool = False) -> dict[str, str]:
    """Managed role name -> id in the configured guild (cached briefly)."""
    global _role_cache
    if not refresh and _role_cache and time.monotonic() - _role_cache[0] < _ROLE_CACHE_SECONDS:
        return _role_cache[1]
    _, roles = await _request("GET", f"/guilds/{get_settings().discord_guild_id}/roles")
    present = {r["name"] for r in roles}
    ids = {r["name"]: r["id"] for r in roles if r["name"] in MANAGED_ROLE_NAMES}
    missing = sorted(set(MANAGED_ROLE_NAMES) - present - set(OPTIONAL_ROLE_NAMES))
    if missing:
        logger.warning("Discord guild is missing required roles %s; run discord_sync", missing)
    absent_optional = sorted(set(OPTIONAL_ROLE_NAMES) - present)
    if absent_optional:
        logger.info("Discord guild has no optional roles %s; skipping them", absent_optional)
    _role_cache = (time.monotonic(), ids)
    return ids


def _resolve_role_ids(role_names: set[str], ids: dict[str, str]) -> set[str]:
    """Role ids for ``role_names`` in this guild; Expert falls back to Contributor when absent."""
    if "Expert" in role_names and "Expert" not in ids:
        role_names = (role_names - {"Expert"}) | {"Contributor"}
    return {ids[n] for n in role_names if n in ids}


async def get_member(discord_user_id: str) -> dict | None:
    guild_id = get_settings().discord_guild_id
    try:
        _, body = await _request("GET", f"/guilds/{guild_id}/members/{discord_user_id}")
    except DiscordAPIError as exc:
        if exc.status == 404:
            return None
        raise
    return body


async def list_members(page_size: int = 1000) -> list[dict]:
    """Every guild member; needs the Server Members privileged intent."""
    guild_id = get_settings().discord_guild_id
    members: list[dict] = []
    after = "0"
    while True:
        _, page = await _request(
            "GET", f"/guilds/{guild_id}/members?limit={page_size}&after={after}"
        )
        members.extend(page)
        if len(page) < page_size:
            return members
        after = page[-1]["user"]["id"]


async def add_to_guild(discord_user_id: str, access_token: str, role_names: set[str]) -> bool:
    """Join the member with their roles; returns False when they were already a member."""
    ids = await guild_role_ids()
    status, _ = await _request(
        "PUT",
        f"/guilds/{get_settings().discord_guild_id}/members/{discord_user_id}",
        json={"access_token": access_token, "roles": sorted(_resolve_role_ids(role_names, ids))},
    )
    return status == 201


async def set_member_roles(discord_user_id: str, add: set[str], remove: set[str]) -> None:
    base = f"/guilds/{get_settings().discord_guild_id}/members/{discord_user_id}/roles"
    for role_id in sorted(add):
        await _request("PUT", f"{base}/{role_id}")
    for role_id in sorted(remove):
        await _request("DELETE", f"{base}/{role_id}")


async def sync_member(user: User, *, dry_run: bool = False) -> SyncResult:
    """Make the linked member's managed roles match ``desired_role_names``."""
    if not user.discord_user_id:
        return SyncResult(in_guild=False)
    member = await get_member(user.discord_user_id)
    if member is None:
        return SyncResult(in_guild=False)
    ids = await guild_role_ids()
    names = {v: k for k, v in ids.items()}
    current = set(member.get("roles") or [])
    want = _resolve_role_ids(desired_role_names(user), ids)
    add = want - current
    remove = (current & set(names)) - want
    if not dry_run:
        await set_member_roles(user.discord_user_id, add, remove)
    return SyncResult(
        in_guild=True,
        added=sorted(names[r] for r in add),
        removed=sorted(names[r] for r in remove),
    )


async def remove_managed_roles(discord_user_id: str) -> list[str]:
    """Strip every managed role from the member (unlink, account deletion)."""
    member = await get_member(discord_user_id)
    if member is None:
        return []
    ids = await guild_role_ids()
    names = {v: k for k, v in ids.items()}
    remove = set(member.get("roles") or []) & set(names)
    await set_member_roles(discord_user_id, set(), remove)
    return sorted(names[r] for r in remove)


# ── Background resync ──────────────────────────────────────────────────────────


async def sync_user_id(user_id: uuid.UUID) -> SyncResult | None:
    """Load the user in a fresh session and sync; never raises (callers are fire-and-forget)."""
    from app import database

    try:
        database._get_engine()
        assert database._AsyncSessionLocal is not None
        async with database._AsyncSessionLocal() as db:
            user = (
                await db.execute(
                    select(User).options(selectinload(User.roles)).where(User.id == user_id)
                )
            ).scalar_one_or_none()
            if user is None or not user.discord_user_id:
                return None
            result = await sync_member(user)
        if result.added or result.removed:
            logger.info(
                "Discord roles synced user=%s added=%s removed=%s",
                user_id,
                result.added,
                result.removed,
            )
        return result
    except Exception:
        logger.warning("Discord role sync failed for user=%s", user_id, exc_info=True)
        return None


def schedule_sync(user_id: uuid.UUID | None) -> None:
    """Resync a user's Discord roles after an entitlement change without blocking the caller.

    Missed or failed syncs are caught up by the reconcile job.
    """
    if user_id is None or not get_settings().discord_sync_enabled:
        return
    try:
        task = asyncio.get_running_loop().create_task(sync_user_id(user_id))
    except RuntimeError:
        return
    _background.add(task)
    task.add_done_callback(_background.discard)
