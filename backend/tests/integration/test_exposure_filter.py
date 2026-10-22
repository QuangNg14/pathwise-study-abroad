"""The SQL exposure filter matches its Python twin on real rows."""

import uuid

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.services import entitlements
from app.services.entitlements import (
    STORED_BUCKET_SALT,
    exposed_ids,
    exposure_bucket,
    exposure_filter,
)

from ..conftest import make_user

TABLE = "interview_questions"


@pytest.fixture(autouse=True)
def _stored_salt_and_no_cached_top_ups(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "exposure_salt", STORED_BUCKET_SALT)
    monkeypatch.setattr(entitlements, "_top_ups", {})


async def _seed(db: AsyncSession) -> list[tuple[uuid.UUID, str]]:
    # Unique companies keep the per-company top-up partitions to these rows only.
    tag = uuid.uuid4().hex[:8]
    rows = [(uuid.uuid4(), f"acme-{tag}-{i % 3}") for i in range(60)]
    await db.execute(
        text(
            "INSERT INTO interview_questions (id, career_track, company, body_text, review_status) "
            "VALUES (:id, 'swe_data', :company, 'q', 'approved')"
        ),
        [{"id": row_id, "company": company} for row_id, company in rows],
    )
    return rows


async def test_insert_trigger_stores_the_python_bucket(db: AsyncSession) -> None:
    rows = await _seed(db)
    stored = dict(
        (
            await db.execute(
                text("SELECT id, exposure_bucket FROM interview_questions WHERE id = ANY(:ids)"),
                {"ids": [row_id for row_id, _ in rows]},
            )
        ).all()
    )
    assert stored == {
        row_id: exposure_bucket(TABLE, row_id, STORED_BUCKET_SALT) for row_id, _ in rows
    }


@pytest.mark.parametrize("salt", [STORED_BUCKET_SALT, "rotated-salt"])
async def test_free_user_sees_exactly_the_python_exposed_set(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, salt: str
) -> None:
    monkeypatch.setattr(get_settings(), "exposure_salt", salt)
    rows = await _seed(db)
    predicate, params = exposure_filter(make_user(), TABLE)
    visible = {
        str(row_id)
        for row_id in (
            await db.execute(
                text(f"SELECT id FROM interview_questions WHERE id = ANY(:ids) AND {predicate}"),
                {**params, "ids": [row_id for row_id, _ in rows]},
            )
        ).scalars()
    }
    percent = get_settings().exposed_question_percent
    expected = exposed_ids(TABLE, [(i, c.lower()) for i, c in rows], salt, percent)
    assert visible == expected
    assert 0 < len(visible) < len(rows)
