"""Role checks shared by FastAPI dependencies, the entitlements service and admin endpoints.

Admin is granted by any of: a global ``admin`` row in user_roles, or (legacy) the
users.is_admin column or the ADMIN_EMAILS setting. Admin implies every other role.
"""

from sqlalchemy import inspect

from app.config import get_settings
from app.models.user import User
from app.models.user_role import Role, UserRole

# Roles whose holders skip content limits.
STAFF_ROLES = frozenset({Role.admin, Role.content_moderator, Role.data_moderator})

# Badged Pathwise accounts: shown with a "Pathwise Prep Team" badge, never earn points.
PATHWISE_ROLES = frozenset({Role.pathwise_team, Role.pathwise_mentor})


def normalize_scope(scope: str | None) -> str:
    return (scope or "").strip().lower()


def loaded_roles(user: User) -> list[UserRole]:
    """Role rows already on the user; never triggers a lazy load (unsafe under asyncio)."""
    if "roles" in inspect(user).unloaded:
        return []
    return list(user.roles)


def admin_emails() -> frozenset[str]:
    """Lower-cased ADMIN_EMAILS entries."""
    raw = get_settings().admin_emails or ""
    return frozenset(e.strip().lower() for e in raw.split(",") if e.strip())


def is_env_admin(user: User) -> bool:
    return bool(user.email and user.email.lower() in admin_emails())


def is_legacy_admin(user: User) -> bool:
    """Legacy admin sources kept for backward compatibility: users.is_admin and ADMIN_EMAILS."""
    return bool(getattr(user, "is_admin", False)) or is_env_admin(user)


def admin_sources(user: User) -> set[str]:
    """Where a user's admin standing comes from: ``grant`` (user_roles), ``is_admin``, ``env``."""
    sources = set()
    if _granted(user, Role.admin, ""):
        sources.add("grant")
    if getattr(user, "is_admin", False):
        sources.add("is_admin")
    if is_env_admin(user):
        sources.add("env")
    return sources


def _granted(user: User, role: Role, scope: str | None) -> bool:
    for grant in loaded_roles(user):
        if grant.role != role.value:
            continue
        if scope is None or grant.scope == "" or grant.scope == normalize_scope(scope):
            return True
    return False


def has_role(user: User | None, role: Role | str, scope: str | None = None) -> bool:
    """True if the user holds ``role``.

    ``scope=None`` accepts a grant in any scope; a concrete scope accepts a global
    (empty-scope) grant or one for that exact scope. Admin implies all roles.
    """
    if user is None:
        return False
    role = Role(role)
    if is_legacy_admin(user) or _granted(user, Role.admin, ""):
        return True
    return role != Role.admin and _granted(user, role, scope)


def role_summary(user: User | None) -> list[dict[str, str]]:
    """Effective role grants for display; legacy admin is reported as a global admin grant."""
    if user is None:
        return []
    grants = {(g.role, g.scope) for g in loaded_roles(user)}
    if is_legacy_admin(user):
        grants.add((Role.admin.value, ""))
    return [{"role": r, "scope": s} for r, s in sorted(grants)]


def role_details(user: User) -> list[dict[str, str | None]]:
    """Every grant with its source for the admin console; legacy admin sources are listed
    separately so the UI can show them as read-only."""
    details: list[dict[str, str | None]] = [
        {
            "role": g.role,
            "scope": g.scope,
            "source": "grant",
            "granted_by": str(g.granted_by) if g.granted_by else None,
            "granted_at": g.created_at.isoformat() if g.created_at else None,
        }
        for g in sorted(loaded_roles(user), key=lambda g: (g.role, g.scope))
    ]
    for source in ("is_admin", "env"):
        if source in admin_sources(user):
            details.append(
                {
                    "role": Role.admin.value,
                    "scope": "",
                    "source": source,
                    "granted_by": None,
                    "granted_at": None,
                }
            )
    return details


def bypasses_limits(user: User | None) -> bool:
    return any(has_role(user, role) for role in STAFF_ROLES)
