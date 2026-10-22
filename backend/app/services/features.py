"""Per-pillar rollout gates for the study-abroad features.

Each ``feature_<pillar>`` setting is "off" (404 for everyone), "staff" (admins plus Pathwise
team and mentor accounts, for the concierge pilot) or "on" (every signed-in user). The gate
authenticates first, so anonymous callers get 401 rather than learning whether a pillar exists.
"""

from collections.abc import Awaitable, Callable
from typing import Literal

from fastapi import Depends, HTTPException

from app.auth.clerk import get_current_user
from app.config import get_settings
from app.models.user import User
from app.models.user_role import Role
from app.services.roles import PATHWISE_ROLES, has_role

Pillar = Literal["journey", "ai_work", "research", "applications", "undergrad"]
PILLARS: tuple[Pillar, ...] = ("journey", "ai_work", "research", "applications", "undergrad")


def pillar_state(pillar: Pillar) -> str:
    return str(getattr(get_settings(), f"feature_{pillar}"))


def is_preview_user(user: User | None) -> bool:
    return has_role(user, Role.admin) or any(has_role(user, r) for r in PATHWISE_ROLES)


def enabled_for(user: User | None, pillar: Pillar) -> bool:
    state = pillar_state(pillar)
    return state == "on" or (state == "staff" and is_preview_user(user))


def enabled_pillars(user: User | None) -> dict[str, bool]:
    return {p: enabled_for(user, p) for p in PILLARS}


def require_pillar(pillar: Pillar) -> Callable[..., Awaitable[User]]:
    """Router dependency: the signed-in caller, or 404 while the pillar is off for them."""

    async def _gate(user: User = Depends(get_current_user)) -> User:
        if not enabled_for(user, pillar):
            raise HTTPException(404, "Not found")
        return user

    return _gate
