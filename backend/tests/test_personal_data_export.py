"""Personal data export (B4.6): contents, ownership scoping, download headers. DB-free."""

import json
import uuid
from datetime import date
from unittest.mock import AsyncMock, MagicMock

import pytest
from sqlalchemy import TextClause

from app.database import get_db
from app.main import app
from app.models.consent import UserConsent
from app.models.content_view import ContentView
from app.models.newsletter import NewsletterSubscriber
from app.rate_limit import limiter
from app.services.personal_data_export import (
    collect_personal_data,
    export_queries,
    raw_export_queries,
)

from .conftest import make_user

REQUIRED_SECTIONS = {
    "user",
    "profile",
    "resumes",
    "applications",
    "consents",
    "credit_transactions",
    "interview_sessions",
    "practice_submissions",
    "reports_filed",
    "roles",
    "resume_contributions",
    "content_views",
    "newsletter_subscriptions",
}


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield
    limiter.reset()


def test_export_covers_required_sections() -> None:
    user_id = uuid.uuid4()
    assert REQUIRED_SECTIONS <= set(export_queries(user_id)) | set(raw_export_queries(user_id))


def test_every_query_is_scoped_to_the_caller() -> None:
    user_id = uuid.uuid4()
    email = "ada@example.com"
    queries = {**export_queries(user_id, email), **raw_export_queries(user_id)}
    for name, query in queries.items():
        params = query.compile().params
        assert params, f"{name} has no WHERE parameters"
        allowed = (
            {user_id, email}
            if name in ("newsletter_subscriptions", "journey_waitlist")
            else {user_id}
        )
        assert set(params.values()) == allowed, f"{name} is not scoped to the caller"


def test_newsletter_section_matches_the_lowercased_email() -> None:
    query = export_queries(uuid.uuid4(), "Ada@Example.com")["newsletter_subscriptions"]
    assert "ada@example.com" in query.compile().params.values()
    assert "user_id" in str(query) and "email" in str(query)


def _db_returning(rows_by_table: dict[str, list]) -> MagicMock:
    async def execute(query):
        result = MagicMock()
        if isinstance(query, TextClause):
            table = str(query).split(" FROM ")[1].split()[0]
            result.mappings.return_value.all.return_value = rows_by_table.get(table, [])
            return result
        table = query.column_descriptions[0]["entity"].__tablename__
        result.scalars.return_value.all.return_value = rows_by_table.get(table, [])
        return result

    db = MagicMock()
    db.execute = AsyncMock(side_effect=execute)
    return db


async def test_collect_serializes_rows() -> None:
    user = make_user(email="ada@example.com")
    consent = UserConsent(
        id=uuid.uuid4(), user_id=user.id, purpose="terms", policy_version="v", granted=True
    )
    data = await collect_personal_data(
        _db_returning({"users": [user], "user_consents": [consent]}), user.id
    )
    assert data["user"]["email"] == "ada@example.com"
    assert data["profile"] is None
    assert data["consents"][0]["purpose"] == "terms"
    assert data["resumes"] == []


async def test_collect_includes_contributions_views_and_newsletter() -> None:
    user = make_user(email="ada@example.com")
    view = ContentView(
        user_id=user.id, content_type="structured_question_details", content_id="q1",
        viewed_on=date(2026, 10, 8),
    )  # fmt: skip
    subscriber = NewsletterSubscriber(
        id=uuid.uuid4(), email="ada@example.com", user_id=None, status="confirmed",
        unsubscribe_token="t",
    )  # fmt: skip
    contribution = {"id": 1, "user_id": user.id, "kind": "resume", "claimed_name": "Ada"}
    db = _db_returning(
        {
            "users": [user],
            "content_views": [view],
            "newsletter_subscribers": [subscriber],
            "resume_contributions": [contribution],
        }
    )
    data = await collect_personal_data(db, user.id, user.email)
    assert data["content_views"][0]["content_id"] == "q1"
    assert data["newsletter_subscriptions"][0]["email"] == "ada@example.com"
    assert data["resume_contributions"] == [contribution]
    assert data["roles"] == []


async def test_export_endpoint_downloads_json(client, override_user) -> None:
    user = make_user(email="ada@example.com")
    override_user(user)
    app.dependency_overrides[get_db] = lambda: _db_returning({"users": [user]})
    resp = await client.get("/me/export")
    assert resp.status_code == 200
    assert resp.headers["content-disposition"].startswith("attachment;")
    assert resp.headers["cache-control"] == "no-store"
    body = json.loads(resp.text)
    assert body["user"]["id"] == str(user.id)
    assert REQUIRED_SECTIONS <= set(body)


async def test_export_is_rate_limited(client, override_user) -> None:
    user = make_user()
    override_user(user)
    app.dependency_overrides[get_db] = lambda: _db_returning({"users": [user]})
    codes = [(await client.get("/me/export")).status_code for _ in range(4)]
    assert codes == [200, 200, 200, 429]


async def test_export_includes_signed_file_links(client, override_user, monkeypatch) -> None:
    user = make_user()
    override_user(user)
    app.dependency_overrides[get_db] = lambda: _db_returning({"users": [user]})
    files = [{"key": f"contributions/{user.id}/a.png", "download_url": "https://signed"}]
    monkeypatch.setattr("app.api.me.list_user_files", lambda uid: files)
    body = json.loads((await client.get("/me/export")).text)
    assert body["files"] == files


async def test_export_survives_storage_outage(client, override_user, monkeypatch) -> None:
    user = make_user()
    override_user(user)
    app.dependency_overrides[get_db] = lambda: _db_returning({"users": [user]})

    def down(_uid):
        raise RuntimeError("storage down")

    monkeypatch.setattr("app.api.me.list_user_files", down)
    resp = await client.get("/me/export")
    assert resp.status_code == 200
    assert json.loads(resp.text)["files"] is None
