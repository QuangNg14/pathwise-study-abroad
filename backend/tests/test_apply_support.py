"""Shared DB-free fixtures for the /apply tests (no test functions here).

FakeDB evaluates the simple ORM selects the router issues (equality, IN, IS NULL, lower(),
icontains, and/or, ORDER BY, LIMIT) over in-memory rows, so ownership filters are exercised
for real rather than stubbed.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

from sqlalchemy.sql import operators
from sqlalchemy.sql.elements import (
    BinaryExpression,
    BindParameter,
    BooleanClauseList,
    False_,
    Grouping,
    Null,
    TextClause,
    True_,
    UnaryExpression,
)
from sqlalchemy.sql.functions import Function

from app.models.catalog import Institution, Program, Scholarship
from app.models.consent import ConsentPurpose, UserConsent
from app.models.user import User
from app.models.user_role import UserRole

from .conftest import make_user

NOW = datetime.now(UTC)


def _value(expr: Any) -> Any:
    if isinstance(expr, BindParameter):
        return expr.effective_value
    if isinstance(expr, Null):
        return None
    if isinstance(expr, True_):
        return True
    if isinstance(expr, False_):
        return False
    return getattr(expr, "value", expr)


def _actual(obj: Any, left: Any) -> Any:
    if isinstance(left, Function) and left.name == "lower":
        column = next(iter(left.clauses))
        value = getattr(obj, column.key)
        return value.lower() if isinstance(value, str) else value
    return getattr(obj, left.key)


def matches(obj: Any, clause: Any) -> bool:
    if clause is None or isinstance(clause, TextClause):
        return True
    if isinstance(clause, Grouping):
        return matches(obj, clause.element)
    if isinstance(clause, BooleanClauseList):
        results = [matches(obj, c) for c in clause.clauses]
        return all(results) if clause.operator is operators.and_ else any(results)
    if isinstance(clause, BinaryExpression):
        actual = _actual(obj, clause.left)
        expected = _value(clause.right)
        op = clause.operator
        if op is operators.eq:
            return bool(actual == expected)
        if op is operators.ne:
            return bool(actual != expected)
        if op is operators.in_op:
            return actual in expected
        if op is operators.not_in_op:
            return actual not in expected
        if op is operators.is_:
            return actual is expected
        if op is operators.is_not:
            return actual is not expected
        if op is operators.icontains_op:
            return str(expected).replace("/", "").lower() in str(actual).lower()
    raise NotImplementedError(f"unsupported clause {clause!r}")


class Result:
    def __init__(self, rows: list[Any]) -> None:
        self._rows = rows

    def scalars(self) -> Result:
        return self

    def all(self) -> list[Any]:
        return list(self._rows)

    def first(self) -> Any:
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self) -> Any:
        return self.first()

    def __iter__(self) -> Iterator[Any]:
        return iter(self._rows)


class FakeDB:
    """Just enough of AsyncSession for the /apply router."""

    def __init__(self) -> None:
        self.rows: dict[type, list[Any]] = {}
        self.commits = 0
        self.rollbacks = 0
        self._tick = 0

    def seed(self, *objs: Any) -> None:
        for obj in objs:
            self.add(obj)

    def add(self, obj: Any) -> None:
        if getattr(obj, "id", None) is None:
            obj.id = uuid.uuid4()
        self._tick += 1
        stamp = NOW + timedelta(seconds=self._tick)
        for attr in ("created_at", "updated_at", "at", "granted_at"):
            if hasattr(type(obj), attr) and getattr(obj, attr, None) is None:
                setattr(obj, attr, stamp)
        bucket = self.rows.setdefault(type(obj), [])
        if obj not in bucket:
            bucket.append(obj)

    def all(self, model: type) -> list[Any]:
        return list(self.rows.get(model, []))

    async def delete(self, obj: Any) -> None:
        self.rows[type(obj)].remove(obj)

    async def flush(self) -> None:
        return None

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1

    async def refresh(self, _obj: Any) -> None:
        return None

    @asynccontextmanager
    async def begin_nested(self) -> AsyncIterator[None]:
        yield

    async def execute(self, stmt: Any, *_args: Any, **_kwargs: Any) -> Result:
        entity = stmt.column_descriptions[0]["entity"]
        rows = [o for o in self.rows.get(entity, []) if matches(o, stmt.whereclause)]
        for clause in reversed(stmt._order_by_clauses):
            if isinstance(clause, UnaryExpression) and clause.modifier is operators.desc_op:
                rows.sort(key=lambda o, k=clause.element.key: getattr(o, k), reverse=True)
            elif hasattr(clause, "key"):
                rows.sort(key=lambda o, k=clause.key: getattr(o, k))
        limit = stmt._limit
        return Result(rows[:limit] if limit is not None else rows)


def mentor_user(email: str = "mentor@test.local") -> User:
    user = make_user(email=email)
    user.roles = [UserRole(role="pathwise_mentor", scope="")]
    return user


def moderator_user() -> User:
    user = make_user(email="moderator@test.local")
    user.roles = [UserRole(role="content_moderator", scope="")]
    return user


def seed_catalog(db: FakeDB) -> SimpleNamespace:
    inst = Institution(id=uuid.uuid4(), name="Example University", country="US", verified_at=NOW)
    program = Program(
        id=uuid.uuid4(),
        institution_id=inst.id,
        level="phd",
        name="PhD in Computer Science",
        rounds=[
            {"name": "Past", "deadline": "2001-01-01"},
            {"name": "Fall 2099", "deadline": "2099-12-01"},
            {"name": "Late", "deadline": "2099-12-15"},
        ],
        verified_at=NOW,
    )
    unverified = Program(
        id=uuid.uuid4(),
        institution_id=inst.id,
        level="master",
        name="Unreviewed MS",
        rounds=[],
        verified_at=None,
    )
    scholarship = Scholarship(
        id=uuid.uuid4(),
        slug="example-fellowship",
        name="Example Fellowship",
        provider="Example Foundation",
        next_deadline=datetime(2099, 4, 1).date(),
        verified_at=NOW,
    )
    db.seed(inst, program, unverified, scholarship)
    return SimpleNamespace(
        institution=inst, program=program, unverified=unverified, scholarship=scholarship
    )


def grant_consent(db: FakeDB, user: User, purpose: ConsentPurpose) -> None:
    db.add(
        UserConsent(
            user_id=user.id,
            purpose=purpose.value,
            policy_version="2026-10-08",
            granted=True,
            withdrawn_at=None,
        )
    )


def make_env(monkeypatch: Any, state: str = "on") -> SimpleNamespace:
    from app.auth.clerk import get_current_user
    from app.config import get_settings
    from app.database import get_db
    from app.main import app
    from app.rate_limit import limiter

    limiter.reset()
    monkeypatch.setattr(get_settings(), "feature_applications", state)
    db = FakeDB()
    owner = make_user(email="owner@test.local")
    intruder = make_user(email="intruder@test.local")
    mentor = mentor_user()
    db.seed(owner, intruder, mentor)
    current = SimpleNamespace(user=owner)
    app.dependency_overrides[get_current_user] = lambda: current.user
    app.dependency_overrides[get_db] = lambda: db
    return SimpleNamespace(
        db=db,
        current=current,
        owner=owner,
        intruder=intruder,
        mentor=mentor,
        catalog=seed_catalog(db),
    )


def teardown_env() -> None:
    from app.main import app
    from app.rate_limit import limiter

    app.dependency_overrides.clear()
    limiter.reset()
