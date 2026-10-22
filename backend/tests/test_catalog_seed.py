"""Study-abroad catalog seed: data validity and an idempotent, unpublished upsert. DB-free."""

import copy
import importlib.util
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.catalog import Institution, Program, Scholarship

SCRIPT = Path(__file__).parent.parent / "scripts" / "seed_study_abroad_catalog.py"


@pytest.fixture(scope="module")
def seed_mod():
    spec = importlib.util.spec_from_file_location("seed_study_abroad_catalog", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def seed(seed_mod):
    return seed_mod.load()


def test_seed_files_are_valid(seed_mod, seed) -> None:
    assert seed_mod.validate(seed) == []


def test_seed_covers_the_required_scholarships(seed) -> None:
    slugs = {row["slug"] for row in seed["scholarships"]}
    assert {
        "fulbright-vietnamese-student-program",
        "chevening",
        "australia-awards-vietnam",
        "mext-research-students-embassy",
        "gks-graduate",
        "daad-scholarships",
        "erasmus-mundus-joint-masters",
        "astar-singa",
        "si-scholarship-global-professionals",
    } <= slugs
    assert len(seed["institutions"]) >= 20 and len(seed["programs"]) >= 20


def test_every_seed_row_has_a_source_and_no_publish_flag(seed) -> None:
    for kind, rows in seed.items():
        for row in rows:
            assert row["source_url"].startswith("https://"), (kind, row)
            assert "verified_at" not in row


def test_community_sites_are_not_copied(seed) -> None:
    hosts = ("phd-hub", "phdhub", "vietphd")
    for rows in seed.values():
        for row in rows:
            assert not any(h in str(row).lower() for h in hosts)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda s: s["scholarships"][0].update(source_url="http://x.example"), "https"),
        (lambda s: s["scholarships"][0].update(next_deadline="15 April"), "YYYY-MM-DD"),
        (
            lambda s: s["scholarships"][0].update(next_deadline=None, deadline_rule=None),
            "deadline_rule",
        ),
        (lambda s: s["scholarships"][0].update(countries=["USA"]), "ISO-2"),
        (lambda s: s["scholarships"][0].update(levels=["diploma"]), "levels"),
        (lambda s: s["scholarships"][0].update(verified_at="2026-10-01"), "verified_at"),
        (lambda s: s["scholarships"].append(dict(s["scholarships"][0])), "duplicate"),
        (lambda s: s["programs"][0].update(institution="Nowhere U"), "unknown institution"),
        (lambda s: s["programs"][0]["rounds"].append({"name": "R", "deadline": None}), "rule"),
        (lambda s: s["institutions"][0].update(name="A \u2014 B"), "dash"),
    ],
)
def test_validation_catches_bad_rows(seed_mod, seed, mutate, message) -> None:
    broken = copy.deepcopy(seed)
    mutate(broken)
    assert any(message in e for e in seed_mod.validate(broken))


def test_dry_run_never_touches_the_database(seed_mod, monkeypatch, capsys) -> None:
    run = MagicMock()
    monkeypatch.setattr(seed_mod, "_run", run)
    monkeypatch.setattr("sys.argv", ["seed", "--dry-run"])
    assert seed_mod.main() == 0
    run.assert_not_called()
    assert "all unverified on load" in capsys.readouterr().out


def _session(existing=None) -> MagicMock:
    session = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = existing
    session.execute = AsyncMock(return_value=result)
    session.flush = AsyncMock()

    def _add(row):
        if getattr(row, "id", None) is None:
            row.id = uuid.uuid4()

    session.add.side_effect = _add
    return session


async def test_first_load_inserts_unverified_rows(seed_mod, seed) -> None:
    session = _session()
    counts = await seed_mod.upsert(session, seed)
    added = [c.args[0] for c in session.add.call_args_list]
    assert counts["scholarships_inserted"] == len(seed["scholarships"])
    assert counts["institutions_inserted"] == len(seed["institutions"])
    assert counts["programs_inserted"] == len(seed["programs"])
    assert all(getattr(row, "verified_at", None) is None for row in added)
    mason = next(r for r in added if isinstance(r, Scholarship) and r.slug == "hks-mason-fellows")
    assert mason.next_deadline == date(2026, 12, 1)


async def test_rerun_with_same_values_changes_nothing(seed_mod, seed) -> None:
    row = seed["scholarships"][0]
    existing = Scholarship(
        slug=row["slug"],
        verified_at=datetime(2026, 10, 1, tzinfo=UTC),
        needs_review=False,
        **seed_mod._scholarship_values(row),
    )
    session = _session(existing)
    counts = await seed_mod.upsert(
        session, {"scholarships": [row], "institutions": [], "programs": []}
    )
    assert counts == {}
    assert existing.verified_at is not None and existing.needs_review is False
    session.add.assert_not_called()


async def test_changed_values_unpublish_the_row(seed_mod, seed) -> None:
    inst_row = seed["institutions"][0]
    existing = Institution(id=uuid.uuid4(), **{**inst_row, "city": "Old city"})
    existing.verified_at = datetime(2026, 10, 1, tzinfo=UTC)
    existing.needs_review = False
    session = _session(existing)
    counts = await seed_mod.upsert(
        session, {"scholarships": [], "institutions": [inst_row], "programs": []}
    )
    assert counts["institutions_updated"] == 1
    assert existing.city == inst_row["city"]
    assert existing.verified_at is None and existing.needs_review is True


async def test_programs_attach_to_their_institution(seed_mod, seed) -> None:
    inst_row = next(i for i in seed["institutions"] if i["name"] == "Purdue University")
    prog_row = next(p for p in seed["programs"] if p["institution"] == "Purdue University")
    session = _session()
    await seed_mod.upsert(
        session, {"scholarships": [], "institutions": [inst_row], "programs": [prog_row]}
    )
    inst, program = (c.args[0] for c in session.add.call_args_list)
    assert isinstance(inst, Institution) and isinstance(program, Program)
    assert program.institution_id == inst.id
    assert program.rounds == [{"name": "Fall 2027", "deadline": "2026-12-01"}]


async def test_publish_verifies_new_and_changed_rows(seed_mod, seed) -> None:
    session = _session()
    counts = await seed_mod.upsert(session, seed, publish=True)
    added = [c.args[0] for c in session.add.call_args_list]
    assert counts["published"] == len(added)
    assert all(row.verified_at is not None and row.needs_review is False for row in added)

    inst_row = seed["institutions"][0]
    existing = Institution(id=uuid.uuid4(), **{**inst_row, "city": "Old city"})
    existing.verified_at = None
    existing.needs_review = True
    counts = await seed_mod.upsert(
        _session(existing),
        {"scholarships": [], "institutions": [inst_row], "programs": []},
        publish=True,
    )
    assert counts == {"institutions_updated": 1, "published": 1}
    assert existing.verified_at is not None and existing.needs_review is False
