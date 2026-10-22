"""Private mentor review isolation: only the assigned mentor of an active assignment can read
a document version or comment on it. Not the community /review queue."""

from __future__ import annotations

import pytest

from app.models.applications import (
    ApplicationDocument,
    AuthorshipEvent,
    DocumentVersion,
    ReviewAssignment,
    ReviewComment,
)

from .conftest import make_user
from .test_apply_support import make_env, mentor_user, moderator_user, teardown_env

BODY = "I study graph learning. Professor Lee's work on GNNs shaped my plan."


@pytest.fixture
def env(monkeypatch):
    yield make_env(monkeypatch)
    teardown_env()


async def _assigned(client, env) -> tuple[str, str, str]:
    """A saved SOP with a review assigned to env.mentor; returns (doc, version, assignment)."""
    doc = (await client.post("/apply/documents", json={"kind": "sop", "title": "SOP"})).json()
    version = (
        await client.post(f"/apply/documents/{doc['id']}/versions", json={"body": BODY})
    ).json()
    resp = await client.post(
        f"/apply/documents/{doc['id']}/reviews", json={"mentor_email": "MENTOR@test.local"}
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["status"] == "assigned" and resp.json()["mentor_email"] == env.mentor.email
    return doc["id"], version["id"], resp.json()["id"]


def _anchor(text: str) -> dict:
    start = BODY.index(text)
    return {"start": start, "end": start + len(text), "quote": text}


async def test_assigned_mentor_reads_comments_and_returns(client, env) -> None:
    doc_id, version_id, assignment_id = await _assigned(client, env)
    env.current.user = env.mentor

    listed = (await client.get("/apply/reviews")).json()
    assert [a["id"] for a in listed] == [assignment_id]
    assert listed[0]["student_email"] == env.owner.email

    detail = await client.get(f"/apply/reviews/{assignment_id}")
    assert detail.status_code == 200
    assert detail.json()["version"]["body"] == BODY

    comment = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={
            "version_id": version_id,
            "anchor": _anchor("I study graph learning."),
            "body": "Which part of graph learning?",
        },
    )
    assert comment.status_code == 201, comment.text
    assert env.db.all(ReviewAssignment)[0].status == "in_review"
    assert any(e.actor == "mentor_comment" for e in env.db.all(AuthorshipEvent))

    assert (await client.post(f"/apply/reviews/{assignment_id}/return")).status_code == 200
    late = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": version_id, "anchor": _anchor("Professor Lee"), "body": "late"},
    )
    assert late.status_code == 409

    env.current.user = env.owner
    reviews = (await client.get(f"/apply/documents/{doc_id}/reviews")).json()
    assert reviews[0]["status"] == "returned"
    assert [c["body"] for c in reviews[0]["comments"]] == ["Which part of graph learning?"]


@pytest.mark.parametrize("who", ["other_mentor", "other_student", "moderator", "admin"])
async def test_unassigned_callers_cannot_read_or_comment(client, env, who) -> None:
    _, version_id, assignment_id = await _assigned(client, env)
    users = {
        "other_mentor": mentor_user("other-mentor@test.local"),
        "other_student": make_user(email="student2@test.local"),
        "moderator": moderator_user(),
        "admin": make_user(email="admin@test.local", is_admin=True),
    }
    env.current.user = users[who]
    expected = 403 if who in ("other_student", "moderator") else 404
    assert (await client.get(f"/apply/reviews/{assignment_id}")).status_code == expected
    comment = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": version_id, "anchor": _anchor("I study"), "body": "hi"},
    )
    assert comment.status_code == expected
    assert (await client.post(f"/apply/reviews/{assignment_id}/return")).status_code == expected
    listed = await client.get("/apply/reviews")
    if who in ("other_student", "moderator"):
        assert listed.status_code == 403
    else:
        assert listed.json() == []
    assert env.db.all(ReviewComment) == []


async def test_moderator_is_blocked_by_the_staff_gate(client, env, monkeypatch) -> None:
    from app.config import get_settings

    _, _, assignment_id = await _assigned(client, env)
    monkeypatch.setattr(get_settings(), "feature_applications", "staff")
    env.current.user = moderator_user()
    assert (await client.get(f"/apply/reviews/{assignment_id}")).status_code == 404


async def test_revoked_assignment_is_denied(client, env) -> None:
    doc_id, version_id, assignment_id = await _assigned(client, env)
    assert (
        await client.delete(f"/apply/documents/{doc_id}/reviews/{assignment_id}")
    ).status_code == 204
    assignment = env.db.all(ReviewAssignment)[0]
    assert assignment.status == "revoked" and assignment.revoked_at is not None

    env.current.user = env.mentor
    assert (await client.get(f"/apply/reviews/{assignment_id}")).status_code == 404
    comment = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": version_id, "anchor": _anchor("I study"), "body": "hi"},
    )
    assert comment.status_code == 404
    assert (await client.get("/apply/reviews")).json() == []


async def test_comment_anchor_must_match_the_version_text(client, env) -> None:
    _, version_id, assignment_id = await _assigned(client, env)
    env.current.user = env.mentor
    wrong_quote = {"start": 0, "end": 7, "quote": "You stu"}
    resp = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": version_id, "anchor": wrong_quote, "body": "x"},
    )
    assert resp.status_code == 422
    past_end = {"start": 0, "end": len(BODY) + 5, "quote": "not in the essay"}
    resp = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": version_id, "anchor": past_end, "body": "x"},
    )
    assert resp.status_code == 422
    shifted = {"start": 2, "end": 9, "quote": "Professor Lee"}
    resp = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": version_id, "anchor": shifted, "body": "Which paper?"},
    )
    assert resp.status_code == 201
    start = BODY.index("Professor Lee")
    assert resp.json()["anchor"] == {"start": start, "end": start + 13, "quote": "Professor Lee"}
    rewrite_field = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={
            "version_id": version_id,
            "anchor": _anchor("I study"),
            "body": "x",
            "replacement_text": "I research",
        },
    )
    assert rewrite_field.status_code == 422


async def test_comment_on_a_version_of_another_document_is_404(client, env) -> None:
    _, _, assignment_id = await _assigned(client, env)
    other_doc = ApplicationDocument(user_id=env.intruder.id, kind="sop", title="Other")
    env.db.seed(other_doc)
    other_version = DocumentVersion(
        document_id=other_doc.id, body=BODY, word_count=10, created_by="user"
    )
    env.db.seed(other_version)
    env.current.user = env.mentor
    resp = await client.post(
        f"/apply/reviews/{assignment_id}/comments",
        json={"version_id": str(other_version.id), "anchor": _anchor("I study"), "body": "x"},
    )
    assert resp.status_code == 404


@pytest.mark.parametrize("email", ["intruder@test.local", "nobody@test.local", "owner@test.local"])
async def test_review_request_requires_a_mentor_account(client, env, email) -> None:
    doc = (await client.post("/apply/documents", json={"kind": "sop"})).json()
    await client.post(f"/apply/documents/{doc['id']}/versions", json={"body": BODY})
    resp = await client.post(f"/apply/documents/{doc['id']}/reviews", json={"mentor_email": email})
    assert resp.status_code == 404
    assert resp.json()["detail"] == "mentor_not_found"
    assert env.db.all(ReviewAssignment) == []


async def test_review_request_needs_a_saved_version_and_no_open_duplicate(client, env) -> None:
    doc = (await client.post("/apply/documents", json={"kind": "sop"})).json()
    first = await client.post(
        f"/apply/documents/{doc['id']}/reviews", json={"mentor_email": "mentor@test.local"}
    )
    assert first.status_code == 409
    await client.post(f"/apply/documents/{doc['id']}/versions", json={"body": BODY})
    ok = await client.post(
        f"/apply/documents/{doc['id']}/reviews", json={"mentor_email": "mentor@test.local"}
    )
    assert ok.status_code == 201
    again = await client.post(
        f"/apply/documents/{doc['id']}/reviews", json={"mentor_email": "mentor@test.local"}
    )
    assert again.status_code == 409


async def test_mentor_sees_only_the_assigned_document(client, env) -> None:
    _, _, assignment_id = await _assigned(client, env)
    second = (await client.post("/apply/documents", json={"kind": "why_us"})).json()
    env.current.user = env.mentor
    assert (await client.get(f"/apply/documents/{second['id']}")).status_code == 404
    assert (await client.get("/apply/documents")).json() == []
    detail = (await client.get(f"/apply/reviews/{assignment_id}")).json()
    assert detail["assignment"]["document_kind"] == "sop"
