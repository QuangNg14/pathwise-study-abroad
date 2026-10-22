"""POST /feedback and the /admin/feedback inbox. DB-free."""

import uuid
from typing import get_args
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.api.feedback import FeedbackCategoryName
from app.auth.clerk import get_current_user_optional
from app.database import get_db
from app.main import app
from app.models.feedback import Feedback, FeedbackCategory
from app.models.user_role import UserRole
from app.rate_limit import limiter

from .conftest import make_user

VALID = {
    "category": "bug",
    "message": "The practice page crashes when I submit.",
    "email": "ada@example.com",
    "page_url": "https://www.pathwiseprep.com/practice",
    "locale": "vi",
}


def _fake_db(*, rows=None, counts=None, get=None) -> MagicMock:
    result = MagicMock()
    result.scalars.return_value.all.return_value = rows or []
    result.all.return_value = counts or []
    db = MagicMock()
    db.execute = AsyncMock(return_value=result)
    db.commit = AsyncMock()
    db.get = AsyncMock(return_value=get)
    return db


@pytest.fixture(autouse=True)
def _reset():
    limiter.reset()
    yield
    limiter.reset()
    app.dependency_overrides.clear()


@pytest.fixture
def db() -> MagicMock:
    db = _fake_db()
    app.dependency_overrides[get_db] = lambda: db
    return db


async def test_anonymous_feedback_is_stored(client, db) -> None:
    resp = await client.post(
        "/feedback", json=VALID, headers={"User-Agent": "Mozilla/5.0 " + "x" * 600}
    )
    assert resp.status_code == 201, resp.text
    assert resp.json() == {"status": "received"}
    row = db.add.call_args.args[0]
    assert isinstance(row, Feedback)
    assert (row.user_id, row.category, row.email, row.locale) == (None, "bug", VALID["email"], "vi")
    assert row.ip_hash and len(row.ip_hash) == 64 and "127.0.0.1" not in row.ip_hash
    assert len(row.user_agent) == 400
    db.commit.assert_awaited_once()


async def test_signed_in_feedback_records_the_user(client, db) -> None:
    user = make_user()
    app.dependency_overrides[get_current_user_optional] = lambda: user
    resp = await client.post("/feedback", json={"category": "idea", "message": "Add Go hints."})
    assert resp.status_code == 201
    assert db.add.call_args.args[0].user_id == user.id


async def test_control_characters_are_stripped(client, db) -> None:
    message = "Line one\x00\x07 ok\r\nline two\tend\x1b[31m\x9b"
    resp = await client.post("/feedback", json={"category": "content", "message": message})
    assert resp.status_code == 201
    assert db.add.call_args.args[0].message == "Line one ok\nline two\tend[31m"


async def test_sales_lead_is_accepted(client, db) -> None:
    resp = await client.post("/feedback", json={**VALID, "category": "sales"})
    assert resp.status_code == 201
    assert db.add.call_args.args[0].category == FeedbackCategory.sales.value


def test_category_names_match_the_model_enum() -> None:
    assert set(get_args(FeedbackCategoryName)) == {c.value for c in FeedbackCategory}


@pytest.mark.parametrize(
    "patch",
    [
        {"message": "too short"},
        {"message": "\x00\x01\x02\x03\x04\x05\x06short"},
        {"message": "x" * 4001},
        {"category": "praise"},
        {"email": "not-an-email"},
        {"email": "a@b"},
        {"page_url": "https://x/" + "a" * 500},
    ],
)
async def test_feedback_validation(client, db, patch) -> None:
    resp = await client.post("/feedback", json={**VALID, **patch})
    assert resp.status_code == 422
    db.add.assert_not_called()


async def test_blank_email_is_dropped(client, db) -> None:
    resp = await client.post("/feedback", json={**VALID, "email": "  "})
    assert resp.status_code == 201
    assert db.add.call_args.args[0].email is None


async def test_honeypot_is_accepted_but_dropped(client, db) -> None:
    resp = await client.post("/feedback", json={**VALID, "website": "http://spam.example"})
    assert resp.status_code == 201
    assert resp.json() == {"status": "received"}
    db.add.assert_not_called()
    db.commit.assert_not_awaited()


async def test_feedback_is_rate_limited(client, db) -> None:
    for _ in range(5):
        assert (await client.post("/feedback", json=VALID)).status_code == 201
    assert (await client.post("/feedback", json=VALID)).status_code == 429


# ── Admin inbox ───────────────────────────────────────────────────────────────


@pytest.fixture
def as_user(override_user):
    def _apply(db: MagicMock, role: str | None = None):
        user = make_user()
        user.roles = [UserRole(role=role, scope="")] if role else []
        override_user(user)
        app.dependency_overrides[get_db] = lambda: db
        return user

    return _apply


def _feedback(status: str = "new") -> Feedback:
    return Feedback(
        id=uuid.uuid4(),
        category="bug",
        message="Something broke on the jobs page.",
        status=status,
    )


async def test_inbox_requires_a_moderator(client, as_user) -> None:
    as_user(_fake_db())
    assert (await client.get("/admin/feedback")).status_code == 403
    fid = uuid.uuid4()
    resp = await client.post(f"/admin/feedback/{fid}/status", json={"status": "read"})
    assert resp.status_code == 403


@pytest.mark.parametrize("role", ["content_moderator", "admin"])
async def test_inbox_lists_newest_first_with_counts(client, as_user, role) -> None:
    rows = [_feedback(), _feedback("read")]
    db = _fake_db(rows=rows, counts=[("new", 3), ("read", 1)])
    as_user(db, role)
    resp = await client.get("/admin/feedback")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert [i["id"] for i in body["items"]] == [str(r.id) for r in rows]
    assert body["counts"] == {"new": 3, "read": 1, "resolved": 0}
    listed = str(db.execute.await_args_list[0].args[0])
    assert "ORDER BY feedback.created_at DESC" in listed


async def test_inbox_filters_by_status(client, as_user) -> None:
    db = _fake_db()
    as_user(db, "content_moderator")
    assert (await client.get("/admin/feedback?status=resolved")).status_code == 200
    assert "feedback.status = " in str(db.execute.await_args_list[0].args[0])
    assert (await client.get("/admin/feedback?status=spam")).status_code == 422


async def test_moderator_updates_status(client, as_user) -> None:
    row = _feedback()
    db = _fake_db(get=row)
    as_user(db, "content_moderator")
    resp = await client.post(f"/admin/feedback/{row.id}/status", json={"status": "resolved"})
    assert resp.status_code == 200
    assert resp.json() == {"id": str(row.id), "status": "resolved"}
    assert row.status == "resolved"
    db.commit.assert_awaited_once()


async def test_status_update_validates(client, as_user) -> None:
    as_user(_fake_db(get=None), "content_moderator")
    fid = uuid.uuid4()
    resp = await client.post(f"/admin/feedback/{fid}/status", json={"status": "read"})
    assert resp.status_code == 404
    resp = await client.post(f"/admin/feedback/{fid}/status", json={"status": "deleted"})
    assert resp.status_code == 422
