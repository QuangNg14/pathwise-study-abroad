import pytest

from app.services.source_redaction import redact_payload, redact_text


def test_redact_text_strips_sources_links_and_attribution_lines() -> None:
    body = (
        "**LeetCode Problem:** Two Sum\n"
        "**URL:** https://leetcode.com/problems/two-sum\n"
        "Saw this on 1point3acres and [the thread](https://www.1point3acres.com/bbs/thread-1-1-1.html).\n"
        "来源: 小红书\n"
        "Practice LeetCode 200 and read Glassdoor, r/cscareerquestions, tryexponent.com/questions."
    )
    out = redact_text(body)
    lowered = out.lower()
    for term in (
        "leetcode",
        "1point3acres",
        "小红书",
        "glassdoor",
        "r/cscareer",
        "tryexponent",
        "http",
    ):
        assert term not in lowered
    assert out.startswith("**Coding Problem:** Two Sum")
    assert "the thread" in out
    assert "Problem 200" in out


def test_redact_text_keeps_ordinary_words() -> None:
    text = "Compute the exponent; I aced the onsite."
    assert redact_text(text) == text


def test_redact_payload_preserves_identifiers_and_merges_source_counts() -> None:
    payload = {
        "company": "Reddit",
        "source_thread_id": "1p3a_123",
        "source_url": "https://www.1point3acres.com/bbs/thread-123-1-1.html",
        "source": "rednote",
        "by_source": [
            {"source": "1point3acres", "count": 3},
            {"source": "reddit", "count": 2},
            {"source": "pathwise", "count": 1},
        ],
    }
    out = redact_payload(payload)
    assert out["company"] == "Reddit"
    assert "source_thread_id" not in out
    assert "source_url" not in out
    assert out["pathwise_authored"] is False
    assert out["source"] == "community"
    assert out["by_source"] == [
        {"source": "community", "count": 5},
        {"source": "pathwise", "count": 1},
    ]


def test_redact_payload_maps_suffixed_source_values() -> None:
    for value in ("1p3a_oa", "tryexponent_v2", "glassdoor-reviews", "Aced"):
        assert redact_payload({"source": value})["source"] == "community"
    for value in ("pathwise", "role_guide", "community"):
        assert redact_payload({"source": value})["source"] == value


def test_middleware_redacts_learning_and_solutions_routes() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.middleware.source_redaction import SourceRedactionMiddleware

    app = FastAPI()
    app.add_middleware(SourceRedactionMiddleware)
    body = {"content": "Read more on tryexponent.com/guides and Glassdoor.", "source": "1p3a"}

    @app.get("/learning/lessons/x")
    def lesson() -> dict[str, str]:
        return body

    @app.get("/solutions/review-queue")
    def solutions() -> dict[str, str]:
        return body

    @app.get("/jobs/x")
    def job() -> dict[str, str]:
        return {"company": "Reddit", "content": "Reddit is hiring"}

    client = TestClient(app)
    for path in ("/learning/lessons/x", "/solutions/review-queue"):
        out = client.get(path).json()
        assert "tryexponent" not in out["content"].lower()
        assert "glassdoor" not in out["content"].lower()
        assert out["source"] == "community"
    assert client.get("/jobs/x").json()["content"] == "Reddit is hiring"


def test_redact_text_covers_tutorial_and_mock_platforms() -> None:
    text = "See GeeksforGeeks, geeksforgeeks.org/two-sum, interviewing.io and TeamBlind threads."
    lowered = redact_text(text).lower()
    for term in ("geeksforgeeks", "interviewing.io", "teamblind"):
        assert term not in lowered


def test_redact_text_drops_links_whose_label_is_a_url() -> None:
    text = (
        "See [https://programhelp.net/oa/x/](https://programhelp.net/oa/x/) and "
        "[the docs](https://example.com/docs). FK references [user.id](http://user.id/)."
    )
    out = redact_text(text)
    assert "programhelp" not in out
    assert "[the docs](https://example.com/docs)" in out
    assert "[user.id](http://user.id/)" in out


def test_middleware_redacts_discussions() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.middleware.source_redaction import SourceRedactionMiddleware

    app = FastAPI()
    app.add_middleware(SourceRedactionMiddleware)

    @app.get("/discussions")
    def threads() -> dict[str, str]:
        return {"body": "Same as https://www.reddit.com/r/cscareerquestions/abc thread"}

    out = TestClient(app).get("/discussions").json()
    assert "reddit" not in out["body"].lower()


def test_redact_payload_drops_provenance_at_any_depth() -> None:
    payload = {
        "items": [
            {"id": 1, "source_thread_id": "te_42", "source_url": "https://www.tryexponent.com/q/1"},
            {"id": 2, "source_thread_id": "pw_7", "source_url": None},
            {"id": 3, "source_url": "https://leetcode.com/problems/two-sum"},
        ]
    }
    items = redact_payload(payload)["items"]
    assert all("source_url" not in i and "source_thread_id" not in i for i in items)
    assert [i.get("pathwise_authored") for i in items] == [False, True, None]
    kept = redact_payload(payload, keep_source_url=True)["items"]
    assert [i["source_url"] for i in kept] == [
        "https://www.tryexponent.com/q/1",
        None,
        "https://leetcode.com/problems/two-sum",
    ]
    assert all("source_thread_id" not in i for i in kept)


def test_middleware_keeps_http_source_url_only_on_interview_routes() -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.middleware.source_redaction import SourceRedactionMiddleware

    app = FastAPI()
    app.add_middleware(SourceRedactionMiddleware)
    row = {"id": "x", "source_thread_id": "1p3a_9", "source_url": "https://www.1point3acres.com/t"}
    interview_paths = ("/interviews/questions/x", "/interviews/structured/x")
    other_paths = (
        "/library/oas/x",
        "/practice/problems/x",
        "/mock-interview/problems/x",
        "/library/companies/x/prep",
    )
    for path in (*interview_paths, *other_paths):
        app.add_api_route(path, lambda: row)
    client = TestClient(app)
    for path in interview_paths:
        body = client.get(path).json()
        assert body["source_url"] == "https://www.1point3acres.com/t", path
        assert "source_thread_id" not in body, path
    for path in other_paths:
        body = client.get(path).json()
        assert "source_url" not in body and "source_thread_id" not in body, path


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        (
            "https://www.reddit.com/r/cscareerquestions/abc",
            "https://www.reddit.com/r/cscareerquestions/abc",
        ),
        (" HTTP://example.com/post ", "HTTP://example.com/post"),
        ("javascript:alert(1)", None),
        ("JavaScript:alert(1)//https://x.com", None),
        ("data:text/html,<script>alert(1)</script>", None),
        ("//evil.example/x", None),
        ("/relative/path", None),
        ("https://", None),
        ("", None),
        (None, None),
        (42, None),
    ],
)
def test_redact_payload_keeps_only_http_source_urls(url, expected) -> None:
    payload = {"items": [{"id": 1, "source_url": url}]}
    assert redact_payload(payload, keep_source_url=True)["items"][0]["source_url"] == expected
