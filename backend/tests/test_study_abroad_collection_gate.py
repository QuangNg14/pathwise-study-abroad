"""Study-abroad collection gate, withdrawal purge and abuse guards (DB-free)."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute, iter_route_contexts
from sqlalchemy.dialects import postgresql

from app.config import get_settings
from app.main import app
from app.models.consent import ConsentPurpose
from app.models.user import CareerTrack
from app.services import guardian
from app.services.learning_service import hidden_career_tracks
from app.services.research import citations

from .conftest import make_user


def _calls(dependant) -> set:
    out = set()
    for sub in dependant.dependencies:
        out.add(sub.call)
        out |= _calls(sub)
    return out


def _route_calls(method: str, path: str) -> set:
    for route in iter_route_contexts(app.routes):
        if (
            isinstance(route.original_route, APIRoute)
            and route.path == path
            and method in route.methods
        ):
            return _calls(route.dependant)
    raise LookupError(f"{method} {path}")


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("POST", "/apply/documents"),
        ("POST", "/apply/shortlist"),
        ("POST", "/apply/documents/{document_id}/coach"),
        ("POST", "/research/watchlist"),
        ("POST", "/research/citations/check"),
    ],
)
def test_student_routes_carry_the_collection_gate(method, path) -> None:
    assert guardian.collection_gate in _route_calls(method, path)


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/apply/reviews"),
        ("POST", "/apply/reviews/{assignment_id}/comments"),
        ("POST", "/apply/reviews/{assignment_id}/return"),
    ],
)
def test_mentor_routes_skip_the_students_age_gate(method, path) -> None:
    assert guardian.collection_gate not in _route_calls(method, path)


@pytest.mark.parametrize(
    ("status", "allow_minors", "detail"),
    [
        ("unknown", False, "birth_year_required"),
        ("minor_blocked", False, "minor_blocked"),
        ("minor_blocked", True, "minor_blocked"),
        ("minor_linked", False, "adults_only"),
    ],
)
async def test_gate_refuses_writes(monkeypatch, status, allow_minors, detail) -> None:
    monkeypatch.setattr(guardian, "minor_status", AsyncMock(return_value=status))
    monkeypatch.setattr(get_settings(), "allow_minors", allow_minors)
    with pytest.raises(HTTPException) as exc:
        await guardian.collection_gate(SimpleNamespace(method="POST"), make_user(), MagicMock())
    assert exc.value.status_code == 403 and exc.value.detail == detail


@pytest.mark.parametrize("status", ["adult", "minor_linked"])
async def test_gate_lets_adults_and_allowed_linked_minors_write(monkeypatch, status) -> None:
    monkeypatch.setattr(guardian, "minor_status", AsyncMock(return_value=status))
    monkeypatch.setattr(guardian.consents, "active_consent", AsyncMock(return_value=object()))
    monkeypatch.setattr(get_settings(), "allow_minors", True)
    await guardian.collection_gate(SimpleNamespace(method="PATCH"), make_user(), MagicMock())


async def test_gate_refuses_writes_after_journey_consent_is_withdrawn(monkeypatch) -> None:
    monkeypatch.setattr(guardian, "minor_status", AsyncMock(return_value="adult"))
    consent = AsyncMock(return_value=None)
    monkeypatch.setattr(guardian.consents, "active_consent", consent)
    user = make_user()
    with pytest.raises(HTTPException) as exc:
        await guardian.collection_gate(SimpleNamespace(method="POST"), user, MagicMock())
    assert exc.value.detail == "journey_profile_consent_required"
    assert consent.await_args.args[1:] == (user.id, ConsentPurpose.journey_profile)


@pytest.mark.parametrize("method", ["GET", "DELETE"])
async def test_reads_and_deletes_are_never_gated(monkeypatch, method) -> None:
    status = AsyncMock(return_value="minor_blocked")
    monkeypatch.setattr(guardian, "minor_status", status)
    await guardian.collection_gate(SimpleNamespace(method=method), make_user(), MagicMock())
    status.assert_not_called()


async def test_withdrawal_purge_covers_every_study_abroad_table() -> None:
    db = MagicMock()
    db.execute = AsyncMock()
    await guardian.purge_minor_journey_data(db, make_user().id)
    sql = " ".join(str(call.args[0]) for call in db.execute.call_args_list)
    for table in (
        "activities",
        "honors",
        "shortlist_items",
        "application_documents",
        "recommenders",
        "aid_offers",
        "advisor_watchlist",
        "citation_checks",
    ):
        assert f"DELETE FROM {table}" in sql
    assert "UPDATE journey_profiles" in sql


async def test_coach_trial_claim_locks_the_user_row() -> None:
    from app.api.apply import _claim_trial

    db = MagicMock()
    used = MagicMock()
    used.scalars.return_value.first.return_value = object()
    db.execute = AsyncMock(side_effect=[MagicMock(), used])
    db.commit = AsyncMock()
    assert await _claim_trial(db, make_user()) is None
    lock = db.execute.call_args_list[0].args[0]
    assert "FOR UPDATE" in str(lock.compile(dialect=postgresql.dialect()))
    db.add.assert_not_called()


async def test_citation_repeat_never_calls_the_model(monkeypatch) -> None:
    structure = AsyncMock(return_value=0)
    monkeypatch.setattr(citations, "structure_with_llm", structure)
    refs = citations.references_from_text("Some author. A title without any identifier. 2020.")
    assert refs and any(r.needs_structure for r in refs)

    class _Fetcher:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_exc):
            return None

        def notes(self):
            return []

    monkeypatch.setattr(citations, "ScholarFetcher", lambda _db: _Fetcher())
    monkeypatch.setattr(
        citations, "check_reference", AsyncMock(return_value={"status": "unresolved"})
    )
    await citations.run_check(MagicMock(), make_user(), refs, allow_llm=False)
    structure.assert_not_called()


@pytest.mark.parametrize(
    ("applications", "undergrad", "hidden"),
    [
        ("off", "off", {CareerTrack.grad_admissions, CareerTrack.undergrad_admissions}),
        ("on", "off", {CareerTrack.undergrad_admissions}),
        ("off", "on", {CareerTrack.grad_admissions}),
        ("on", "on", set()),
    ],
)
def test_course_tracks_follow_their_own_pillar(monkeypatch, applications, undergrad, hidden):
    settings = get_settings()
    monkeypatch.setattr(settings, "feature_ai_work", "on")
    monkeypatch.setattr(settings, "feature_applications", applications)
    monkeypatch.setattr(settings, "feature_undergrad", undergrad)
    assert set(hidden_career_tracks(make_user())) == hidden
