"""Admins and moderators hold Max access and are never charged AI credits. DB-free."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import inspect

from app.auth import clerk
from app.models.credit_transaction import CreditAction
from app.models.user import UserTier
from app.services import ai_gate

from .conftest import make_user


class FakeDB:
    def __init__(self) -> None:
        self.executed = 0
        self.commits = 0

    async def execute(self, _stmt):
        self.executed += 1
        return type("R", (), {"fetchone": lambda self: (5,)})()

    def add(self, _obj) -> None:
        pass

    async def commit(self) -> None:
        self.commits += 1


@pytest.mark.parametrize("tier", [UserTier.free, UserTier.pro, UserTier.pathwise])
def test_admin_acts_as_non_expiring_max_without_persisting_it(tier) -> None:
    user = make_user(tier=tier, is_admin=True)
    user.tier_expires_at = datetime.now(UTC) + timedelta(days=3)
    clerk._apply_staff_tier(user)
    assert user.tier == UserTier.max and user.tier_expires_at is None
    state = inspect(user)
    assert not state.attrs.tier.history.has_changes()
    assert not state.attrs.tier_expires_at.history.has_changes()


def test_regular_user_keeps_their_tier() -> None:
    expires = datetime.now(UTC) + timedelta(days=3)
    user = make_user(tier=UserTier.pro)
    user.tier_expires_at = expires
    clerk._apply_staff_tier(user)
    assert (user.tier, user.tier_expires_at) == (UserTier.pro, expires)


def test_discord_shows_staff_as_max_and_moderator() -> None:
    from app.services.discord import desired_role_names

    user = make_user(tier=UserTier.free, is_admin=True)
    user.roles = []
    assert {"Max", "Moderator"} <= desired_role_names(user)


async def test_staff_are_not_charged_credits() -> None:
    user = make_user(is_admin=True)
    db = FakeDB()
    charge = await ai_gate.spend_credits(db, user, CreditAction.suggest_content, 2, "resume_parse")
    assert charge.cost == 0 and db.executed == 0 and user.credits_remaining == 10
    await ai_gate.refund_credits(db, charge)
    assert db.executed == 0 and db.commits == 0


async def test_regular_users_are_charged(monkeypatch) -> None:
    monkeypatch.setattr(ai_gate.analytics, "capture", lambda *a: None)
    user = make_user()
    db = FakeDB()
    charge = await ai_gate.spend_credits(db, user, CreditAction.suggest_content, 2, "resume_parse")
    assert charge.cost == 2 and db.executed == 1 and user.credits_remaining == 5
