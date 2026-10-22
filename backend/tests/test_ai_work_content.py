"""AI@Work course content and its seed script (validated and planned without a database)."""

import importlib.util
import sys
import uuid
from pathlib import Path

import pytest

from app.services.grading import current_rubric

_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "seed_ai_work_track.py"


def _load_seed():
    spec = importlib.util.spec_from_file_location("seed_ai_work_track", _SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


seed = _load_seed()
COURSE = seed.load_course()


def test_track_is_the_ai_work_course() -> None:
    assert COURSE.track["slug"] == "ai-work"
    assert COURSE.track["career_track"] == "ai_work"


def test_seven_day_starter_is_free_with_seven_lessons() -> None:
    starter = COURSE.modules[0]
    assert starter.is_free is True
    assert len(starter.lessons) == 7
    assert [lesson.slug.split("-")[1] for lesson in starter.lessons] == [
        f"d{i}" for i in range(1, 8)
    ]


def test_four_week_modules_are_paid() -> None:
    weeks = COURSE.modules[1:]
    assert len(weeks) == 4
    assert all(not m.is_free and m.lessons for m in weeks)


def test_slugs_are_globally_distinct() -> None:
    lesson_slugs = [lesson.slug for m in COURSE.modules for lesson in m.lessons]
    assert len(lesson_slugs) == len(set(lesson_slugs))
    # Lesson and module lookups are by slug alone, so the prefixes keep them clear of other tracks.
    assert all(s.startswith("aiw-") for s in lesson_slugs)
    assert all(m.slug.startswith("ai-work-") for m in COURSE.modules)


def test_labs_use_the_ai_work_rubric_and_follow_module_access() -> None:
    assert 6 <= len(COURSE.labs) <= 10
    modules = {m.slug: m for m in COURSE.modules}
    for lab in COURSE.labs:
        assert lab.rubric_id == "ai_work_lab" and current_rubric(lab.rubric_id) is not None
        assert lab.is_free is modules[lab.module].is_free
        assert lab.hints
    assert {lab.module for lab in COURSE.labs} == set(modules)


def test_citation_verification_lab_is_included() -> None:
    lab = next(lab for lab in COURSE.labs if lab.key == "d3-citation-check")
    assert lab.is_free
    assert "Attention Is All You Need" in lab.description
    assert "doi.org" in lab.description


def test_lab_ids_are_stable_and_distinct() -> None:
    ids = [lab.id for lab in COURSE.labs]
    assert len(ids) == len(set(ids))
    assert seed.lab_id("d3-citation-check") == seed.lab_id("d3-citation-check")
    assert isinstance(ids[0], uuid.UUID)


def test_copy_rules_are_enforced() -> None:
    with pytest.raises(ValueError):
        seed._check_copy("x", "AI \u2014 helper")
    seed._check_copy("x", "AI, helper (no em dash)")


class FakeConn:
    def __init__(self):
        self.calls: list[tuple[str, tuple]] = []

    async def fetchval(self, sql, *args):
        self.calls.append((sql, args))
        return uuid.uuid5(uuid.NAMESPACE_DNS, str(len(self.calls)))

    async def execute(self, sql, *args):
        self.calls.append((sql, args))


async def test_upsert_is_idempotent_by_key() -> None:
    first, second = FakeConn(), FakeConn()
    await seed.upsert(first, COURSE)
    await seed.upsert(second, COURSE)
    assert first.calls == second.calls
    lessons = sum(len(m.lessons) for m in COURSE.modules)
    assert len(first.calls) == 1 + len(COURSE.modules) + lessons + len(COURSE.labs)
    assert all("ON CONFLICT" in sql for sql, _ in first.calls)
    labs = [args for sql, args in first.calls if "practice_problems" in sql]
    assert [args[0] for args in labs] == [lab.id for lab in COURSE.labs]
    assert all(args[-1] == "ai_work_lab" for args in labs)
    assert all("$" in sql for sql, _ in first.calls)  # parameterized


def test_dry_run_never_connects(monkeypatch, capsys) -> None:
    def _no_db(*_args, **_kwargs):
        raise AssertionError("dry run must not connect")

    monkeypatch.setattr(seed.asyncio, "run", _no_db)
    assert seed.main(["--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "module ai-work-starter: 7 lessons" in out
    assert "dry run: nothing written" in out
