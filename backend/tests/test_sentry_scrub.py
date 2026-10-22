"""Sentry events carry no bodies, cookies, credentials, tokens or emails (B4.7)."""

from app.utils.sentry_scrub import FILTERED, scrub_event


def _event() -> dict:
    return {
        "message": "failed for ada@example.com",
        "request": {
            "url": "https://api.hireready.app/newsletter/confirm?token=abc123&page=2",
            "method": "POST",
            "data": {"resume": "full resume text"},
            "cookies": {"__session": "jwt"},
            "env": {"REMOTE_ADDR": "203.0.113.9"},
            "query_string": "token=abc123&page=2&email=ada%40example.com",
            "headers": {
                "Authorization": "Bearer eyJ.secret",
                "Cookie": "__session=jwt",
                "X-Forwarded-For": "203.0.113.9",
                "User-Agent": "Mozilla/5.0",
            },
        },
        "user": {"id": "u-1", "email": "ada@example.com", "ip_address": "203.0.113.9"},
        "breadcrumbs": {
            "values": [{"data": {"url": "https://x.test/cb?code=xyz&state=1"}}],
        },
        "exception": {"values": [{"value": "duplicate key ada@example.com"}]},
    }


def test_request_body_cookies_and_env_dropped() -> None:
    request = scrub_event(_event())["request"]
    assert "data" not in request
    assert "cookies" not in request
    assert "env" not in request


def test_auth_headers_dropped_safe_headers_kept() -> None:
    headers = scrub_event(_event())["request"]["headers"]
    assert set(headers) == {"User-Agent"}


def test_tokens_in_query_string_and_urls_filtered() -> None:
    event = scrub_event(_event())
    query = event["request"]["query_string"]
    assert "abc123" not in query and "page=2" in query
    assert "ada" not in query
    assert "abc123" not in event["request"]["url"]
    assert "xyz" not in event["breadcrumbs"]["values"][0]["data"]["url"]


def test_user_reduced_to_id() -> None:
    assert scrub_event(_event())["user"] == {"id": "u-1"}


def test_emails_redacted_everywhere() -> None:
    event = scrub_event(_event())
    assert "ada@example.com" not in str(event)
    assert FILTERED in event["message"]


def test_sentry_init_disables_default_pii() -> None:
    import inspect

    import app.main as main

    source = inspect.getsource(main)
    assert "send_default_pii=False" in source
    assert "before_send=scrub_event" in source
