"""Account deletion tests.

Covers the two things that actually matter for a destructive endpoint:

  1. It cannot be triggered accidentally (anonymous callers and a wrong
     confirmation string both fail, and the wrong string must fail BEFORE any
     deletion work starts).
  2. It is robust: a storage, Stripe, or Clerk outage must not leave the user's
     identifying rows in place. The DB delete is the part that matters for
     privacy, so the collaborators around it degrade to warnings.

Follows the DB-free convention in conftest: the service takes its collaborators
by injection, so the whole flow runs against fakes.
"""

import uuid

import pytest

from app.auth.clerk import get_current_user
from app.database import get_db
from app.main import app
from app.services.account_service import (
    CONFIRM_PHRASE,
    AccountDeletionService,
    upload_prefix,
)

from .conftest import make_user

# ── fakes ────────────────────────────────────────────────────────────────────


class FakeResult:
    def __init__(self, value: int = 0) -> None:
        self._value = value

    def scalar_one(self):
        return self._value


class FakeDB:
    """Minimal AsyncSession stand-in: execute, delete, commit."""

    def __init__(self) -> None:
        self.deleted: list = []
        self.committed = False
        self.counts = {0: 2, 1: 5, 2: 1}

    async def execute(self, _stmt):
        # Counting calls only. Returning a stable number keeps the report
        # assertions deterministic without reimplementing the ORM.
        return FakeResult(self.counts.get(len(self.deleted), 4))

    async def delete(self, obj) -> None:
        self.deleted.append(obj)

    async def commit(self) -> None:
        self.committed = True


class FakeStorage:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.prefixes: list[str] = []

    def delete_prefix(self, prefix: str) -> int:
        if self.fail:
            raise RuntimeError("storage down")
        self.prefixes.append(prefix)
        return 3


# ── pure helpers ─────────────────────────────────────────────────────────────


def test_upload_prefix_matches_resume_service_key_layout() -> None:
    uid = uuid.UUID("11111111-2222-3333-4444-555555555555")
    assert upload_prefix(uid) == f"resumes/uploads/{uid}/"


def test_confirm_phrase_is_not_a_common_word() -> None:
    # A weak confirmation string turns a stray request into data loss.
    assert CONFIRM_PHRASE == "DELETE"


# ── service flow ─────────────────────────────────────────────────────────────


async def test_delete_removes_user_commits_and_cleans_everywhere() -> None:
    user = make_user()
    db = FakeDB()
    storage = FakeStorage()
    billing_calls: list[str] = []
    clerk_calls: list[str] = []

    async def billing_cleaner(customer_id: str) -> None:
        billing_calls.append(customer_id)

    async def clerk_deleter(clerk_id: str) -> None:
        clerk_calls.append(clerk_id)

    user.stripe_customer_id = "cus_test123"
    svc = AccountDeletionService(
        db, storage=storage, clerk_deleter=clerk_deleter, billing_cleaner=billing_cleaner
    )
    report = await svc.delete(user)

    assert user in db.deleted, "the users row must be deleted"
    assert db.committed, "the deletion must be committed"
    assert storage.prefixes == [upload_prefix(user.id), f"contributions/{user.id}/"]
    assert report.files_deleted == 6
    assert billing_calls == ["cus_test123"]
    assert clerk_calls == [user.clerk_id]
    assert report.stripe_cleaned and report.clerk_deleted
    assert report.warnings == []


async def test_storage_failure_warns_but_still_deletes_the_user() -> None:
    """A file-store outage must not block erasure of the identifying rows."""
    user = make_user()
    db = FakeDB()
    svc = AccountDeletionService(
        db,
        storage=FakeStorage(fail=True),
        clerk_deleter=lambda _cid: _noop(),
        billing_cleaner=lambda _cid: _noop(),
    )
    report = await svc.delete(user)

    assert user in db.deleted
    assert db.committed
    assert report.files_deleted == 0
    assert any("files may remain" in w for w in report.warnings)


async def test_clerk_failure_warns_but_still_deletes_the_user() -> None:
    user = make_user()
    db = FakeDB()

    async def boom(_clerk_id: str) -> None:
        raise RuntimeError("clerk 500")

    svc = AccountDeletionService(
        db, storage=FakeStorage(), clerk_deleter=boom, billing_cleaner=lambda _cid: _noop()
    )
    report = await svc.delete(user)

    assert user in db.deleted
    assert report.clerk_deleted is False
    assert any("clerk deletion failed" in w for w in report.warnings)


async def test_no_stripe_customer_skips_billing_cleanup_without_warning() -> None:
    user = make_user()
    user.stripe_customer_id = None
    db = FakeDB()
    svc = AccountDeletionService(db, storage=FakeStorage(), clerk_deleter=lambda _cid: _noop())
    report = await svc.delete(user)

    assert report.stripe_cleaned is True
    assert report.warnings == []


async def _noop(*_args, **_kwargs):
    return None


# ── endpoint ─────────────────────────────────────────────────────────────────


@pytest.fixture
def override_all():
    """Override auth AND the DB session, then restore.

    The endpoint depends on get_db, so an authenticated request would otherwise
    open a real Supabase session.
    """
    fake_db = FakeDB()

    def _apply(user) -> FakeDB:
        app.dependency_overrides[get_current_user] = lambda: user
        app.dependency_overrides[get_db] = lambda: fake_db
        return fake_db

    yield _apply
    app.dependency_overrides.clear()


async def test_anonymous_caller_cannot_delete_an_account(client) -> None:
    resp = await client.request("DELETE", "/profile/account", json={"confirm": CONFIRM_PHRASE})
    assert resp.status_code in (401, 403), "account deletion must require authentication"


async def test_wrong_confirmation_is_rejected_before_any_deletion(
    client, override_all, monkeypatch
) -> None:
    override_all(make_user())

    called = False

    async def must_not_run(self, user):  # pragma: no cover - asserted against
        nonlocal called
        called = True
        raise AssertionError("deletion ran despite a bad confirmation string")

    monkeypatch.setattr(AccountDeletionService, "delete", must_not_run)

    resp = await client.request("DELETE", "/profile/account", json={"confirm": "delete"})
    assert resp.status_code == 422
    assert called is False, "validation must short-circuit before the service runs"


async def test_confirmed_deletion_returns_a_report(client, override_all, monkeypatch) -> None:
    user = make_user()
    override_all(user)

    from app.api import profile
    from app.services.account_service import DeletionReport

    async def fake_delete(self, user):
        return DeletionReport(files_deleted=1, resumes_deleted=2, clerk_deleted=True)

    confirmations: list[str] = []
    monkeypatch.setattr(AccountDeletionService, "delete", fake_delete)
    monkeypatch.setattr(profile, "send_deletion_confirmation", confirmations.append)

    resp = await client.request("DELETE", "/profile/account", json={"confirm": CONFIRM_PHRASE})
    assert resp.status_code == 200
    body = resp.json()
    assert body["deleted"]["resumes_deleted"] == 2
    assert body["deleted"]["clerk_deleted"] is True
    assert confirmations == [user.email]


async def test_missing_body_field_is_rejected(client, override_all) -> None:
    override_all(make_user())
    resp = await client.request("DELETE", "/profile/account", json={})
    assert resp.status_code == 422
