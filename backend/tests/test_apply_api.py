"""/apply: pillar gate, ownership, shortlist, documents, versions, recommenders and aid offers."""

from __future__ import annotations

import uuid
from decimal import Decimal

import pytest

from app.models.applications import (
    AidOffer,
    AidOfferLine,
    ApplicationDocument,
    AuthorshipEvent,
    DocumentVersion,
    Recommender,
    ReviewAssignment,
    ShortlistItem,
)

from .test_apply_support import make_env, mentor_user, teardown_env


@pytest.fixture
def env(monkeypatch):
    yield make_env(monkeypatch)
    teardown_env()


def _owned_rows(env) -> dict[str, uuid.UUID]:
    """One row of every user-owned resource, owned by env.owner."""
    db, owner, catalog = env.db, env.owner, env.catalog
    item = ShortlistItem(
        user_id=owner.id, kind="program", ref_id=catalog.program.id, status="considering"
    )
    doc = ApplicationDocument(user_id=owner.id, kind="sop", title="SOP", word_limit=1000)
    db.seed(item, doc)
    version = DocumentVersion(
        document_id=doc.id, body="I study graphs.", word_count=3, created_by="user"
    )
    db.seed(version)
    doc.current_version_id = version.id
    assignment = ReviewAssignment(
        document_id=doc.id,
        mentor_user_id=env.mentor.id,
        student_user_id=owner.id,
        round=1,
        status="assigned",
    )
    rec = Recommender(user_id=owner.id, display_name="Dr. A", program_ids=[], status="planned")
    offer = AidOffer(
        user_id=owner.id,
        label="Offer",
        level="phd",
        currency="USD",
        duration_years=5,
        assistantship="ra",
    )
    db.seed(assignment, rec, offer)
    return {
        "item": item.id,
        "doc": doc.id,
        "version": version.id,
        "assignment": assignment.id,
        "rec": rec.id,
        "offer": offer.id,
    }


OTHER_USER_REQUESTS = [
    ("PATCH", "/apply/shortlist/{item}", {"tier": "reach"}),
    ("DELETE", "/apply/shortlist/{item}", None),
    ("GET", "/apply/documents/{doc}", None),
    ("PATCH", "/apply/documents/{doc}", {"title": "Mine now"}),
    ("DELETE", "/apply/documents/{doc}", None),
    ("POST", "/apply/documents/{doc}/versions", {"body": "x"}),
    ("GET", "/apply/documents/{doc}/versions", None),
    ("GET", "/apply/documents/{doc}/versions/{version}", None),
    ("GET", "/apply/documents/{doc}/authorship", None),
    ("POST", "/apply/documents/{doc}/coach", {}),
    ("GET", "/apply/documents/{doc}/reviews", None),
    ("POST", "/apply/documents/{doc}/reviews", {"mentor_email": "mentor@test.local"}),
    ("DELETE", "/apply/documents/{doc}/reviews/{assignment}", None),
    ("PATCH", "/apply/recommenders/{rec}", {"status": "asked"}),
    ("DELETE", "/apply/recommenders/{rec}", None),
    (
        "POST",
        "/apply/recommenders/{rec}/brief",
        {"achievements": "I built a graph library used by three labs."},
    ),
    ("PATCH", "/apply/aid-offers/{offer}", {"label": "Mine"}),
    ("DELETE", "/apply/aid-offers/{offer}", None),
]


@pytest.mark.parametrize(("method", "path", "payload"), OTHER_USER_REQUESTS)
async def test_other_users_rows_are_404(client, env, method, path, payload) -> None:
    ids = _owned_rows(env)
    env.current.user = env.intruder
    resp = await client.request(method, path.format(**ids), json=payload)
    assert resp.status_code == 404, resp.text
    # Nothing was changed or removed for the owner.
    assert len(env.db.all(ShortlistItem)) == 1
    assert len(env.db.all(ApplicationDocument)) == 1
    assert env.db.all(ApplicationDocument)[0].title == "SOP"
    assert len(env.db.all(DocumentVersion)) == 1
    assert env.db.all(ReviewAssignment)[0].revoked_at is None
    assert len(env.db.all(Recommender)) == 1 and env.db.all(Recommender)[0].status == "planned"
    assert env.db.all(AidOffer)[0].label == "Offer"


@pytest.mark.parametrize(
    "path",
    ["/apply/shortlist", "/apply/documents", "/apply/recommenders", "/apply/aid-offers"],
)
async def test_lists_only_return_the_callers_rows(client, env, path) -> None:
    _owned_rows(env)
    env.current.user = env.intruder
    resp = await client.get(path)
    assert resp.status_code == 200
    assert resp.json() == []
    env.current.user = env.owner
    assert len((await client.get(path)).json()) == 1


async def test_compare_ignores_other_users_offers(client, env) -> None:
    _owned_rows(env)
    env.current.user = env.intruder
    resp = await client.get("/apply/aid-offers/compare", params={"view": "phd_funding"})
    assert resp.status_code == 200
    assert resp.json()["offers"] == []


@pytest.mark.parametrize(
    ("state", "who", "status"),
    [
        ("off", "owner", 404),
        ("off", "mentor", 404),
        ("staff", "owner", 404),
        ("staff", "mentor", 200),
    ],
)
async def test_pillar_gate(client, env, monkeypatch, state, who, status) -> None:
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "feature_applications", state)
    env.current.user = env.owner if who == "owner" else env.mentor
    assert (await client.get("/apply/shortlist")).status_code == status


# ── Shortlist ────────────────────────────────────────────────────────────────


async def test_shortlist_joins_catalog_and_flags_missing_items(client, env) -> None:
    catalog = env.catalog
    resp = await client.post(
        "/apply/shortlist",
        json={"kind": "program", "ref_id": str(catalog.program.id), "tier": "reach"},
    )
    assert resp.status_code == 201, resp.text
    item = resp.json()
    assert item["name"] == "PhD in Computer Science"
    assert item["institution_name"] == "Example University"
    assert item["next_deadline"] == "2099-12-01" and item["deadline_name"] == "Fall 2099"
    assert item["missing"] == ["documents", "recommenders"]

    await client.post(
        "/apply/documents",
        json={"kind": "sop", "title": "SOP", "program_id": str(catalog.program.id)},
    )
    await client.post(
        "/apply/recommenders",
        json={"display_name": "Dr. Lan", "program_ids": [str(catalog.program.id)]},
    )
    resp = await client.post(
        "/apply/shortlist", json={"kind": "scholarship", "ref_id": str(catalog.scholarship.id)}
    )
    assert resp.json()["next_deadline"] == "2099-04-01"

    rows = {r["kind"]: r for r in (await client.get("/apply/shortlist")).json()}
    assert rows["program"]["documents"] == 1 and rows["program"]["recommenders"] == 1
    assert rows["program"]["missing"] == []
    assert rows["scholarship"]["name"] == "Example Fellowship"


async def test_shortlist_rejects_unverified_unknown_and_duplicate_refs(client, env) -> None:
    unverified = {"kind": "program", "ref_id": str(env.catalog.unverified.id)}
    assert (await client.post("/apply/shortlist", json=unverified)).status_code == 404
    unknown = {"kind": "institution", "ref_id": str(uuid.uuid4())}
    assert (await client.post("/apply/shortlist", json=unknown)).status_code == 404
    wrong_kind = {"kind": "scholarship", "ref_id": str(env.catalog.program.id)}
    assert (await client.post("/apply/shortlist", json=wrong_kind)).status_code == 404
    ok = {"kind": "institution", "ref_id": str(env.catalog.institution.id)}
    assert (await client.post("/apply/shortlist", json=ok)).status_code == 201
    assert (await client.post("/apply/shortlist", json=ok)).status_code == 409


async def test_shortlist_update_and_validation(client, env) -> None:
    created = await client.post(
        "/apply/shortlist", json={"kind": "institution", "ref_id": str(env.catalog.institution.id)}
    )
    item_id = created.json()["id"]
    resp = await client.patch(
        f"/apply/shortlist/{item_id}", json={"status": "submitted", "notes": "sent\x00 Dec 1"}
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "submitted" and resp.json()["notes"] == "sent Dec 1"
    bad = await client.patch(f"/apply/shortlist/{item_id}", json={"status": "won"})
    assert bad.status_code == 422
    extra = await client.patch(f"/apply/shortlist/{item_id}", json={"user_id": str(uuid.uuid4())})
    assert extra.status_code == 422
    assert (await client.delete(f"/apply/shortlist/{item_id}")).status_code == 204
    assert env.db.all(ShortlistItem) == []


async def test_catalog_search_returns_verified_rows_only(client, env) -> None:
    resp = await client.get("/apply/catalog/search", params={"kind": "program", "q": "example"})
    assert resp.status_code == 200
    names = [h["name"] for h in resp.json()]
    assert names == ["PhD in Computer Science"]
    assert resp.json()[0]["institution_name"] == "Example University"


# ── Documents and versions ───────────────────────────────────────────────────


async def test_versions_count_words_and_log_authorship(client, env) -> None:
    doc = (await client.post("/apply/documents", json={"kind": "sop", "word_limit": 800})).json()
    resp = await client.post(
        f"/apply/documents/{doc['id']}/versions",
        json={
            "body": "I want to study graph learning.\nIt matters.",
            "typed_chars": 30,
            "paste_chars": 10,
        },
    )
    assert resp.status_code == 201, resp.text
    version = resp.json()
    assert version["word_count"] == 8 and version["coach_feedback"] is None

    detail = (await client.get(f"/apply/documents/{doc['id']}")).json()
    assert detail["current_version_id"] == version["id"]
    assert detail["current_version"]["body"].startswith("I want")
    assert detail["word_count"] == 8

    actors = sorted((e.actor, e.chars) for e in env.db.all(AuthorshipEvent))
    assert actors == [("user_pasted", 10), ("user_typed", 30)]
    summary = (await client.get(f"/apply/documents/{doc['id']}/authorship")).json()
    assert summary["totals"]["user_typed"] == {"events": 1, "chars": 30}
    assert summary["pasted_share"] == 0.25

    listed = (await client.get(f"/apply/documents/{doc['id']}/versions")).json()
    assert [v["id"] for v in listed] == [version["id"]]
    assert "body" not in listed[0]


async def test_version_body_is_capped_and_fields_are_checked(client, env) -> None:
    doc = (await client.post("/apply/documents", json={"kind": "sop"})).json()
    too_long = await client.post(
        f"/apply/documents/{doc['id']}/versions", json={"body": "a " * 10_001}
    )
    assert too_long.status_code == 422
    negative = await client.post(
        f"/apply/documents/{doc['id']}/versions", json={"body": "ok", "paste_chars": -1}
    )
    assert negative.status_code == 422
    assert (await client.post("/apply/documents", json={"kind": "novel"})).status_code == 422
    unverified = await client.post(
        "/apply/documents", json={"kind": "sop", "program_id": str(env.catalog.unverified.id)}
    )
    assert unverified.status_code == 404
    other_resume = await client.post(
        "/apply/documents", json={"kind": "cv_ref", "resume_id": str(uuid.uuid4())}
    )
    assert other_resume.status_code == 404


async def test_version_of_another_document_is_404(client, env) -> None:
    ids = _owned_rows(env)
    second = (await client.post("/apply/documents", json={"kind": "why_us"})).json()
    resp = await client.get(f"/apply/documents/{second['id']}/versions/{ids['version']}")
    assert resp.status_code == 404


# ── Recommenders ─────────────────────────────────────────────────────────────


async def test_recommender_fields_are_minimal_and_validated(client, env) -> None:
    bad_email = await client.post(
        "/apply/recommenders", json={"display_name": "Dr. Lan", "contact_email": "lan"}
    )
    assert bad_email.status_code == 422
    unknown_program = await client.post(
        "/apply/recommenders",
        json={"display_name": "Dr. Lan", "program_ids": [str(uuid.uuid4())]},
    )
    assert unknown_program.status_code == 404
    extra = await client.post(
        "/apply/recommenders", json={"display_name": "Dr. Lan", "phone": "0900"}
    )
    assert extra.status_code == 422
    resp = await client.post(
        "/apply/recommenders",
        json={"display_name": "Dr. Lan", "contact_email": "Lan@Uni.edu", "relationship": "advisor"},
    )
    assert resp.status_code == 201
    rec = resp.json()
    assert rec["contact_email"] == "lan@uni.edu" and rec["status"] == "planned"
    patched = await client.patch(
        f"/apply/recommenders/{rec['id']}", json={"status": "agreed", "due_on": "2099-11-20"}
    )
    assert patched.json()["status"] == "agreed" and patched.json()["due_on"] == "2099-11-20"


# ── Aid offers ───────────────────────────────────────────────────────────────


async def test_aid_offer_lines_and_compare(client, env) -> None:
    payload = {
        "label": "State U MS",
        "level": "master",
        "currency": "usd",
        "duration_years": 2,
        "lines": [
            {"year_index": 0, "kind": "tuition", "amount": "30000.00"},
            {"year_index": 0, "kind": "living", "amount": "15000"},
            {"year_index": 0, "kind": "scholarship", "amount": "10000"},
            {"year_index": 0, "kind": "loan", "amount": "5000"},
        ],
    }
    resp = await client.post("/apply/aid-offers", json=payload)
    assert resp.status_code == 201, resp.text
    offer = resp.json()
    assert offer["currency"] == "USD"
    flags = {line["kind"]: line["is_cost"] for line in offer["lines"]}
    assert flags == {"tuition": True, "living": True, "scholarship": False, "loan": False}

    compare = (await client.get("/apply/aid-offers/compare", params={"view": "net_cost"})).json()
    result = compare["offers"][0]
    assert result["years"][0]["net_cost"] == "35000.00"
    assert result["years"][0]["loans"] == "5000.00"
    assert result["totals"]["net_cost"] == "70000.00"
    assert {"code": "carried_forward", "year": 2, "from_year": 1} in result["notes"]
    phd_view = await client.get("/apply/aid-offers/compare", params={"view": "phd_funding"})
    assert phd_view.json()["offers"] == []
    bad_view = await client.get("/apply/aid-offers/compare", params={"view": "best"})
    assert bad_view.status_code == 422


async def test_aid_offer_rejects_lines_beyond_duration_and_replaces_lines(client, env) -> None:
    beyond = {
        "label": "X",
        "level": "phd",
        "duration_years": 1,
        "lines": [{"year_index": 1, "kind": "stipend", "amount": "1"}],
    }
    assert (await client.post("/apply/aid-offers", json=beyond)).status_code == 422
    negative = {"label": "X", "level": "phd", "lines": [{"kind": "stipend", "amount": "-1"}]}
    assert (await client.post("/apply/aid-offers", json=negative)).status_code == 422

    created = await client.post(
        "/apply/aid-offers",
        json={
            "label": "PhD",
            "level": "phd",
            "duration_years": 5,
            "lines": [{"kind": "stipend", "amount": "36000"}],
        },
    )
    offer_id = created.json()["id"]
    shrink = await client.patch(
        f"/apply/aid-offers/{offer_id}",
        json={"lines": [{"year_index": 4, "kind": "stipend", "amount": "1"}], "duration_years": 3},
    )
    assert shrink.status_code == 422
    resp = await client.patch(
        f"/apply/aid-offers/{offer_id}",
        json={"lines": [{"kind": "stipend", "amount": "38000.50"}], "years_guaranteed": 5},
    )
    assert resp.status_code == 200
    lines = env.db.all(AidOfferLine)
    assert len(lines) == 1 and lines[0].amount == Decimal("38000.50")
    assert resp.json()["years_guaranteed"] == 5


async def test_review_request_needs_a_mentor_role(client, env) -> None:
    ids = _owned_rows(env)
    env.db.seed(mentor_user("other-mentor@test.local"))
    ok = await client.post(
        f"/apply/documents/{ids['doc']}/reviews", json={"mentor_email": "Other-Mentor@test.local"}
    )
    assert ok.status_code == 201, ok.text
    assert ok.json()["round"] == 2
