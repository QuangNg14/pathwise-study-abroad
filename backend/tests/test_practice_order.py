"""Practice library ordering.

Two things are worth locking down here.

1. The default order needs a tiebreaker. ``created_at`` is a ``now()`` server
   default and PostgreSQL's ``now()`` is the transaction start time, so a bulk
   seed writes thousands of rows sharing one timestamp. Without a tiebreaker the
   order inside those groups is whatever the heap returns, which shifts as rows
   are updated or vacuumed.
2. The shuffled order must be a function of the seed alone. If it were not, a
   refetch would move the list under someone midway through a problem, and the
   "reshuffle" button would be indistinguishable from a reload.

Follows the DB-free convention in conftest: the SQL is asserted by compiling the
statement, so no session is opened.
"""

import uuid

import pytest
from sqlalchemy import select
from sqlalchemy.dialects import postgresql

from app.auth.clerk import get_current_user
from app.database import get_db
from app.main import app
from app.models.learning import PracticeProblem
from app.services.learning_service import LearningService, problem_order_clause

from .conftest import make_user


def _sql(order: str, seed: str | None = None) -> str:
    """Compile the ordering into SQL so it can be asserted without a database."""
    stmt = select(PracticeProblem.id).order_by(*problem_order_clause(order, seed))
    return str(stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}))


# ── ordering clause ──────────────────────────────────────────────────────────


def test_default_order_breaks_ties_on_the_primary_key() -> None:
    sql = _sql("default")
    assert "practice_problems.created_at" in sql
    assert "practice_problems.id" in sql, "a shared created_at must not leave the order to the heap"
    assert "md5" not in sql


def test_random_order_hashes_the_row_id_with_the_seed() -> None:
    sql = _sql("random", "seedabc")
    assert "md5" in sql
    assert "seedabc" in sql
    assert "created_at" not in sql, "shuffling must not fall back to the timestamp"


def test_the_same_seed_always_produces_the_same_order() -> None:
    assert _sql("random", "alpha") == _sql("random", "alpha")


def test_different_seeds_produce_different_orders() -> None:
    assert _sql("random", "alpha") != _sql("random", "beta")


def test_an_empty_seed_still_shuffles_rather_than_erroring() -> None:
    # The endpoint generates a seed when one is missing, but the helper must not
    # blow up if it is handed None.
    sql = _sql("random", None)
    assert "md5" in sql


def test_an_unknown_mode_falls_back_to_the_default_order() -> None:
    # The API rejects unknown modes, so this is defence in depth.
    assert _sql("nonsense") == _sql("default")


# ── endpoint ─────────────────────────────────────────────────────────────────


@pytest.fixture
def override_no_db():
    """Stub auth and the session so the endpoint can run without Supabase."""

    class _NoDB:
        async def execute(self, *_args, **_kwargs):  # pragma: no cover - never reached
            raise AssertionError("the service is monkeypatched; no query should run")

    user = make_user()
    app.dependency_overrides[get_current_user] = lambda: user
    app.dependency_overrides[get_db] = lambda: _NoDB()
    yield user
    app.dependency_overrides.clear()


async def test_an_unknown_order_mode_is_rejected(client, override_no_db) -> None:
    resp = await client.get("/practice/problems", params={"order": "sideways"})
    assert resp.status_code == 422, "the API must constrain the order vocabulary"


async def test_random_order_generates_a_seed_when_the_client_omits_one(
    client, override_no_db, monkeypatch
) -> None:
    seen: dict = {}

    async def fake_list(self, user, track_slug=None, difficulty=None, order="default", seed=None):
        seen["order"] = order
        seen["seed"] = seed
        return []

    monkeypatch.setattr(LearningService, "list_problems", fake_list)

    resp = await client.get("/practice/problems", params={"order": "random"})
    assert resp.status_code == 200
    assert seen["order"] == "random"
    assert seen["seed"], "a seed must be generated so the response is still reproducible"


async def test_the_client_seed_is_passed_through_unchanged(
    client, override_no_db, monkeypatch
) -> None:
    seen: dict = {}

    async def fake_list(self, user, track_slug=None, difficulty=None, order="default", seed=None):
        seen["seed"] = seed
        return []

    monkeypatch.setattr(LearningService, "list_problems", fake_list)

    resp = await client.get("/practice/problems", params={"order": "random", "seed": "keepme"})
    assert resp.status_code == 200
    assert seen["seed"] == "keepme", "a caller echoing its seed must get the same shuffle back"


# ── the surfaced track listing ───────────────────────────────────────────────
#
# This is the endpoint the practice UI actually renders, so the ordering has to
# be asserted here and not only on the helper.


class _Track:
    id = uuid.uuid4()


class _Result:
    def __init__(self, value) -> None:
        self._value = value

    def scalar_one_or_none(self):
        return self._value

    def scalars(self):
        return self

    def all(self) -> list:
        return []


class _RecordingDB:
    """Returns the track on the first query, no problems on the second."""

    def __init__(self) -> None:
        self.statements: list = []

    async def execute(self, stmt):
        self.statements.append(stmt)
        return _Result(_Track() if len(self.statements) == 1 else [])

    def problems_sql(self) -> str:
        stmt = self.statements[-1]
        return str(
            stmt.compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
        )


@pytest.fixture
def override_track_db():
    from app.database import get_db

    db = _RecordingDB()
    app.dependency_overrides[get_db] = lambda: db
    yield db
    app.dependency_overrides.clear()


async def test_track_problems_default_order_breaks_ties(client, override_track_db) -> None:
    resp = await client.get("/mock-interview/tracks/swe-coding-patterns/problems")
    assert resp.status_code == 200
    # The exposure filter hashes ids in WHERE (and ranks them in a window), so only the final
    # ORDER BY says how rows are sorted.
    sql = override_track_db.problems_sql().rsplit("ORDER BY", 1)[1]
    assert "created_at" in sql and "practice_problems.id" in sql
    assert "md5" not in sql


async def test_track_problems_random_order_reaches_the_query(client, override_track_db) -> None:
    resp = await client.get(
        "/mock-interview/tracks/swe-coding-patterns/problems",
        params={"order": "random", "seed": "keepme"},
    )
    assert resp.status_code == 200
    sql = override_track_db.problems_sql().split("ORDER BY", 1)[1]
    assert "md5" in sql, "the endpoint must actually apply the shuffle, not just accept the flag"
    assert "keepme" in sql


async def test_track_problems_random_order_generates_a_seed(client, override_track_db) -> None:
    resp = await client.get(
        "/mock-interview/tracks/swe-coding-patterns/problems", params={"order": "random"}
    )
    assert resp.status_code == 200
    assert "md5" in override_track_db.problems_sql().split("ORDER BY", 1)[1]


async def test_track_problems_reject_an_unknown_order_mode(client, override_track_db) -> None:
    resp = await client.get(
        "/mock-interview/tracks/swe-coding-patterns/problems", params={"order": "sideways"}
    )
    assert resp.status_code == 422
