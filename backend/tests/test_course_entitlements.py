"""Course entitlements: the track access matrix, the lesson gate and the admin endpoints.

DB-free: sessions are fakes that hand back prepared rows in query order.
"""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.config import get_settings
from app.database import get_db
from app.main import app
from app.models.credit_transaction import CreditTransaction
from app.models.journey import CourseEntitlement
from app.models.learning import LearningLesson, LearningTrack
from app.models.user import PRO_TIERS, CareerTrack, UserTier
from app.rate_limit import limiter
from app.services.course_entitlements import has_track_access, is_active, track_scope
from app.services.learning_service import LearningService

from .conftest import make_user

NOW = datetime.now(UTC)


class _Result:
    def __init__(self, value):
        self.value = value

    def scalar_one_or_none(self):
        return self.value

    def scalar(self):
        return self.value

    def first(self):
        return self.value

    def scalars(self):
        rows = self.value if isinstance(self.value, list) else []
        return SimpleNamespace(all=lambda: rows, first=lambda: rows[0] if rows else None)


class FakeDB:
    """Answers each execute() with the next prepared value."""

    def __init__(self, *values):
        self.values = list(values)
        self.statements: list = []
        self.added: list = []
        self.commits = 0

    async def execute(self, stmt, params=None):
        self.statements.append(stmt)
        return _Result(self.values.pop(0) if self.values else None)

    def add(self, obj) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        self.commits += 1

    async def flush(self) -> None:
        return None


@pytest.fixture(autouse=True)
def _reset_limits():
    limiter.reset()
    yield
    limiter.reset()


@pytest.fixture
def pillar_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "feature_ai_work", "on")


def _track(slug: str = "ai-work", career: CareerTrack = CareerTrack.ai_work) -> LearningTrack:
    return LearningTrack(id=uuid.uuid4(), slug=slug, title="T", career_track=career)


def _ent(user, scope: str = "track:ai-work", **kwargs) -> CourseEntitlement:
    values = {
        "id": uuid.uuid4(),
        "user_id": user.id,
        "sku": "ai_work_pass",
        "scope": scope,
        "included_credits": 0,
        "starts_at": NOW - timedelta(days=1),
        "expires_at": None,
        "revoked_at": None,
        "payment_ref": None,
    }
    values.update(kwargs)
    return CourseEntitlement(**values)


# ── Access matrix ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("case", "expected"),
    [
        ("active", True),
        ("active_with_future_expiry", True),
        ("expired", False),
        ("revoked", False),
        ("not_started", False),
        ("other_track", False),
        ("cohort_scope", False),
        ("none", False),
    ],
)
async def test_free_tier_access_follows_the_entitlement(case: str, expected: bool) -> None:
    user = make_user()
    ents = {
        "active": [_ent(user)],
        "active_with_future_expiry": [_ent(user, expires_at=NOW + timedelta(days=30))],
        "expired": [_ent(user, expires_at=NOW - timedelta(minutes=1))],
        "revoked": [_ent(user, revoked_at=NOW - timedelta(hours=1))],
        "not_started": [_ent(user, starts_at=NOW + timedelta(days=1))],
        "other_track": [_ent(user, scope="track:finance-ib")],
        "cohort_scope": [_ent(user, scope="cohort:ai-work")],
        "none": [],
    }[case]
    db = FakeDB(ents)
    assert await has_track_access(db, user, _track()) is expected


async def test_free_content_needs_no_lookup() -> None:
    db = FakeDB()
    assert await has_track_access(db, make_user(), _track(), is_free=True) is True
    assert db.statements == []


@pytest.mark.parametrize("tier", sorted(PRO_TIERS, key=lambda t: t.value))
async def test_pro_tiers_open_every_track_without_a_lookup(tier: UserTier) -> None:
    db = FakeDB()
    assert await has_track_access(db, make_user(tier=tier), _track()) is True
    assert db.statements == []


def test_is_active_boundaries() -> None:
    user = make_user()
    assert is_active(_ent(user), NOW)
    assert not is_active(_ent(user, expires_at=NOW), NOW)
    assert is_active(_ent(user, starts_at=NOW), NOW)
    assert track_scope("ai-work") == "track:ai-work"


# ── Lesson gate ──────────────────────────────────────────────────────────────


def _lesson(is_free: bool) -> LearningLesson:
    return LearningLesson(
        id=uuid.uuid4(),
        module_id=uuid.uuid4(),
        title="L",
        slug="aiw-w1-llm-hoat-dong",
        order=0,
        is_free=is_free,
        estimated_minutes=10,
        content="body",
    )


@pytest.mark.parametrize(
    ("tier", "ents", "allowed"),
    [
        (UserTier.free, "active", True),
        (UserTier.free, "revoked", False),
        (UserTier.free, "expired", False),
        (UserTier.free, "other", False),
        (UserTier.pro, "none", True),
    ],
)
async def test_lesson_gate_opens_for_course_buyers(pillar_on, tier, ents, allowed) -> None:
    user = make_user(tier=tier)
    track = _track()
    rows = {
        "active": [_ent(user)],
        "revoked": [_ent(user, revoked_at=NOW)],
        "expired": [_ent(user, expires_at=NOW - timedelta(days=1))],
        "other": [_ent(user, scope="track:other")],
        "none": [],
    }[ents]
    lesson = _lesson(is_free=False)
    values = [(lesson, track)] + ([] if tier in PRO_TIERS else [rows]) + [None]
    db = FakeDB(*values)
    if allowed:
        read = await LearningService(db).get_lesson(lesson.slug, user)
        assert read is not None and read.content == "body"
    else:
        with pytest.raises(HTTPException) as exc:
            await LearningService(db).get_lesson(lesson.slug, user)
        assert exc.value.status_code == 402
        assert exc.value.detail["error"] == "premium_content"


async def test_existing_track_gate_is_unchanged_for_free_users() -> None:
    user = make_user()
    db = FakeDB((_lesson(is_free=False), _track("system-design", CareerTrack.swe_data)), [])
    with pytest.raises(HTTPException) as exc:
        await LearningService(db).get_lesson("x", user)
    assert exc.value.status_code == 402


async def test_free_lessons_open_without_an_entitlement_lookup(pillar_on) -> None:
    db = FakeDB((_lesson(is_free=True), _track()), None)
    read = await LearningService(db).get_lesson("x", make_user())
    assert read is not None
    assert len(db.statements) == 2  # the lesson, then its completion state


# ── Admin endpoints ──────────────────────────────────────────────────────────


@pytest.fixture
def as_user(override_user):
    def _apply(user, db: FakeDB) -> FakeDB:
        override_user(user)
        app.dependency_overrides[get_db] = lambda: db
        return db

    return _apply


GRANT = {
    "user_email": "Buyer@Test.local",
    "sku": "ai_work_pass",
    "scope": "track:ai-work",
    "included_credits": 100,
    "payment_ref": "sepay:TX-1001",
}


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/learning/admin/entitlements"),
        ("post", f"/learning/admin/entitlements/{uuid.uuid4()}/revoke"),
        ("get", "/learning/admin/entitlements?user_email=a@b.co"),
    ],
)
async def test_admin_endpoints_require_admin(client, as_user, method, path) -> None:
    db = as_user(make_user(tier=UserTier.max), FakeDB())
    kwargs = {"json": GRANT} if method == "post" else {}
    resp = await getattr(client, method)(path, **kwargs)
    assert resp.status_code == 403
    assert db.statements == []


async def test_grant_is_idempotent_per_payment_ref(client, as_user) -> None:
    admin = make_user(is_admin=True, email="admin@test.local")
    buyer = make_user(email="buyer@test.local")
    track_id = uuid.uuid4()

    first = as_user(admin, FakeDB(buyer, track_id, None, None, None))
    resp = await client.post("/learning/admin/entitlements", json=GRANT)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["created"] is True
    assert body["entitlement"]["scope"] == "track:ai-work"
    assert body["entitlement"]["active"] is True
    granted = next(o for o in first.added if isinstance(o, CourseEntitlement))
    credit = next(o for o in first.added if isinstance(o, CreditTransaction))
    assert credit.delta == 100 and credit.user_id == buyer.id
    assert credit.reference_id == "entitlement:sepay:TX-1001"
    assert granted.granted_by == admin.id and granted.user_id == buyer.id
    assert first.commits == 1

    again = as_user(admin, FakeDB(buyer, track_id, None, [granted]))
    resp = await client.post("/learning/admin/entitlements", json=GRANT)
    assert resp.status_code == 200
    assert resp.json()["created"] is False
    assert resp.json()["entitlement"]["id"] == str(granted.id)
    assert again.added == [] and again.commits == 0
    # No credit UPDATE ran on the replay: user, track, lock, lookup only.
    assert len(again.statements) == 4


async def test_payment_ref_reused_for_another_user_is_a_conflict(client, as_user) -> None:
    admin = make_user(is_admin=True)
    buyer = make_user(email="buyer@test.local")
    other = _ent(make_user(email="other@test.local"), payment_ref=GRANT["payment_ref"])
    db = as_user(admin, FakeDB(buyer, uuid.uuid4(), None, [other]))
    resp = await client.post("/learning/admin/entitlements", json=GRANT)
    assert resp.status_code == 409
    assert db.added == []


async def test_grant_rejects_unknown_track_and_unknown_user(client, as_user) -> None:
    admin = make_user(is_admin=True)
    as_user(admin, FakeDB(make_user(), None))
    assert (await client.post("/learning/admin/entitlements", json=GRANT)).status_code == 422
    as_user(admin, FakeDB(None))
    assert (await client.post("/learning/admin/entitlements", json=GRANT)).status_code == 404


@pytest.mark.parametrize(
    "patch",
    [
        {"scope": "everything"},
        {"sku": "AI PASS"},
        {"included_credits": -5},
        {"expires_at": (NOW - timedelta(days=1)).isoformat()},
        {"is_pro": True},
    ],
)
async def test_grant_validates_the_body(client, as_user, patch) -> None:
    db = as_user(make_user(is_admin=True), FakeDB())
    resp = await client.post("/learning/admin/entitlements", json={**GRANT, **patch})
    assert resp.status_code == 422
    assert db.statements == []


async def test_grant_without_credits_writes_no_credit_row(client, as_user) -> None:
    body = {**GRANT, "included_credits": 0, "payment_ref": None}
    db = as_user(make_user(is_admin=True), FakeDB(make_user(), uuid.uuid4()))
    resp = await client.post("/learning/admin/entitlements", json=body)
    assert resp.status_code == 200
    assert [type(o) for o in db.added] == [CourseEntitlement]


async def test_revoke_is_idempotent_and_removes_access(client, as_user) -> None:
    admin = make_user(is_admin=True)
    buyer = make_user()
    ent = _ent(buyer)
    db = as_user(admin, FakeDB(ent))
    resp = await client.post(f"/learning/admin/entitlements/{ent.id}/revoke")
    assert resp.status_code == 200
    assert resp.json()["active"] is False and resp.json()["revoked_at"]
    assert db.commits == 1
    revoked_at = ent.revoked_at

    db = as_user(admin, FakeDB(ent))
    resp = await client.post(f"/learning/admin/entitlements/{ent.id}/revoke")
    assert resp.status_code == 200
    assert ent.revoked_at == revoked_at and db.commits == 0

    assert await has_track_access(FakeDB([ent]), buyer, _track()) is False


async def test_revoke_unknown_entitlement_is_404(client, as_user) -> None:
    as_user(make_user(is_admin=True), FakeDB(None))
    resp = await client.post(f"/learning/admin/entitlements/{uuid.uuid4()}/revoke")
    assert resp.status_code == 404


async def test_admin_list_includes_inactive_rows(client, as_user) -> None:
    buyer = make_user()
    rows = [_ent(buyer), _ent(buyer, revoked_at=NOW)]
    as_user(make_user(is_admin=True), FakeDB(buyer, rows))
    resp = await client.get("/learning/admin/entitlements", params={"user_email": buyer.email})
    assert resp.status_code == 200
    assert [r["active"] for r in resp.json()] == [True, False]


async def test_me_entitlements_lists_only_active_ones(client, as_user) -> None:
    user = make_user()
    rows = [
        _ent(user),
        _ent(user, scope="track:old", expires_at=NOW - timedelta(days=1)),
        _ent(user, scope="track:refunded", revoked_at=NOW),
    ]
    db = as_user(user, FakeDB(rows))
    resp = await client.get("/learning/me/entitlements")
    assert resp.status_code == 200
    assert [r["scope"] for r in resp.json()] == ["track:ai-work"]
    assert "payment_ref" not in resp.json()[0]
    sql = str(db.statements[0])
    assert "entitlements.user_id = " in sql


async def test_me_entitlements_requires_sign_in(client) -> None:
    assert (await client.get("/learning/me/entitlements")).status_code in (401, 403)
