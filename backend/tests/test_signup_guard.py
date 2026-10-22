"""Signup velocity and disposable-email checks (DB-free)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.models.signup_event import SignupEvent
from app.services import signup_guard
from app.services.consents import hash_ip
from tests.conftest import make_user


def _settings(active: bool = True, max_per_day: int = 5) -> SimpleNamespace:
    return SimpleNamespace(signup_guard_active=active, signup_max_per_ip_per_day=max_per_day)


def _db(recent: int = 0) -> MagicMock:
    db = MagicMock()
    db.scalar = AsyncMock(return_value=recent)
    db.execute = AsyncMock()
    return db


@pytest.mark.parametrize(
    ("email", "disposable"),
    [
        ("someone@mailinator.com", True),
        ("someone@Inbox.Mailinator.com", True),
        ("x@mail.tm", True),
        ("x@yopmail.fr.", True),
        ("someone@gmail.com", False),
        ("someone@notmailinator.com", False),
        ("someone@mailinator.com.example.org", False),
    ],
)
def test_is_disposable_email(email: str, disposable: bool) -> None:
    assert signup_guard.is_disposable_email(email) is disposable


async def test_inactive_guard_never_flags_or_queries() -> None:
    db = _db(recent=99)
    with patch.object(signup_guard, "get_settings", return_value=_settings(active=False)):
        assert await signup_guard.assess_signup(db, "a@mailinator.com", "203.0.113.5") is None
        await signup_guard.record_signup(db, make_user(), "203.0.113.5", None)
    db.scalar.assert_not_awaited()
    db.execute.assert_not_awaited()
    db.add.assert_not_called()


async def test_disposable_email_is_flagged() -> None:
    db = _db()
    with patch.object(signup_guard, "get_settings", return_value=_settings()):
        reason = await signup_guard.assess_signup(db, "a@guerrillamail.com", "203.0.113.5")
    assert reason == signup_guard.DISPOSABLE_EMAIL


@pytest.mark.parametrize(("recent", "expected"), [(0, None), (4, None), (5, "ip_velocity")])
async def test_ip_velocity_threshold(recent: int, expected: str | None) -> None:
    db = _db(recent=recent)
    with patch.object(signup_guard, "get_settings", return_value=_settings(max_per_day=5)):
        assert await signup_guard.assess_signup(db, "a@gmail.com", "203.0.113.5") == expected
    db.scalar.assert_awaited_once()


@pytest.mark.parametrize("ip", [None, "", "unknown"])
async def test_unknown_ip_is_not_counted(ip: str | None) -> None:
    db = _db(recent=99)
    with patch.object(signup_guard, "get_settings", return_value=_settings()):
        assert await signup_guard.assess_signup(db, "a@gmail.com", ip) is None
    db.scalar.assert_not_awaited()


async def test_record_signup_stores_keyed_hash_and_purges_expired_rows() -> None:
    db = _db()
    user = make_user()
    with patch.object(signup_guard, "get_settings", return_value=_settings()):
        await signup_guard.record_signup(db, user, "203.0.113.5", "ip_velocity")
    db.execute.assert_awaited_once()
    assert "DELETE FROM signup_events" in str(db.execute.await_args.args[0])
    event = db.add.call_args.args[0]
    assert isinstance(event, SignupEvent)
    assert event.user_id == user.id
    assert event.ip_hash == hash_ip("203.0.113.5")
    assert event.ip_hash != "203.0.113.5"
    assert event.flagged_reason == "ip_velocity"
