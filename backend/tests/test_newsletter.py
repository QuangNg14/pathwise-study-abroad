"""Unit tests for the newsletter layer.

Pure functions only: no database, no network, no SMTP. The token rules, the
digest markup and the URL shapes are all importable without a session, which is
what lets them be asserted here directly.

Run with:  cd backend && uv run pytest tests/test_newsletter.py -q

The escaping tests are the important ones. Every string in a digest originates
in a crawled feed, so a job title is attacker-controlled text arriving in
someone's inbox; the assertions below are the difference between a rendered
mail and an HTML injection.
"""

from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace

from app.services.newsletter.content import (
    MAX_JOBS,
    build_digest,
    format_salary,
)
from app.services.newsletter.links import confirm_url, unsubscribe_url
from app.services.newsletter.tokens import (
    CONFIRM_TTL,
    confirm_expiry,
    looks_like_email,
    new_token,
    normalize_email,
)


def job(**overrides):
    """A ``job_postings`` row with the fields the digest reads."""
    base = dict(
        company="Acme",
        role="Software Engineer",
        location="Boston, MA",
        apply_url="https://example.test/apply",
        salary_min=None,
        salary_max=None,
        level="mid",
        is_remote=False,
        sponsors_h1b=False,
        career_track="swe_data",
        description_snippet="",
        tags=[],
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def digest(jobs, **overrides):
    kwargs = dict(
        issue_key="2026-W41",
        site_url="https://app.test",
        unsubscribe_url="https://api.test/newsletter/unsubscribe?token=t",
    )
    kwargs.update(overrides)
    return build_digest(jobs, **kwargs)


# ── Tokens ───────────────────────────────────────────────────────────────────


def test_tokens_are_unique_and_url_safe():
    tokens = {new_token() for _ in range(200)}
    assert len(tokens) == 200
    # urlsafe_b64 keeps the token usable in a query string without escaping.
    for t in tokens:
        assert set(t) <= set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")


def test_confirm_expiry_is_in_the_future():
    now = datetime(2026, 10, 5, tzinfo=UTC)
    assert confirm_expiry(now) == now + CONFIRM_TTL
    assert confirm_expiry(now) > now


def test_normalize_email_trims_and_lowercases():
    assert normalize_email("  Foo.Bar@Example.COM ") == "foo.bar@example.com"
    assert normalize_email(None) == ""
    assert normalize_email("   ") == ""


def test_normalize_email_leaves_plus_addressing_alone():
    """Deliberately not canonicalized.

    Rewriting a+news@x.com to a@x.com would silently subscribe an address the
    person did not enter, and Gmail's dot rules are provider-specific, so
    guessing them is how you mail the wrong inbox.
    """
    assert normalize_email("a+news@gmail.com") == "a+news@gmail.com"
    assert normalize_email("first.last@gmail.com") == "first.last@gmail.com"


def test_looks_like_email_accepts_normal_addresses():
    for addr in ("a@b.co", "first.last@sub.domain.org", "x+tag@example.com"):
        assert looks_like_email(addr), addr


def test_looks_like_email_rejects_obvious_junk():
    for addr in ("", "no-at-sign", "@example.com", "user@", "a b@example.com", "a@b"):
        assert not looks_like_email(addr), addr


# ── URLs ─────────────────────────────────────────────────────────────────────


def test_links_are_absolute_and_token_encoded():
    c = confirm_url("https://api.test", "abc+def/ghi==")
    assert c.startswith("https://api.test/newsletter/confirm?token=")
    # The token must be escaped, not spliced in raw.
    assert "+" not in c.split("token=")[1]
    assert "abc%2Bdef%2Fghi%3D%3D" in c


def test_links_tolerate_a_trailing_slash():
    assert confirm_url("https://api.test/", "t") == "https://api.test/newsletter/confirm?token=t"
    assert unsubscribe_url("https://api.test/", "t") == (
        "https://api.test/newsletter/unsubscribe?token=t"
    )


# ── Salary formatting ────────────────────────────────────────────────────────


def test_format_salary_us_is_annual_thousands():
    assert format_salary(40000, 50000, is_vnd=False) == "$40k - $50k"
    assert format_salary(40000, 40000, is_vnd=False) == "$40k"
    # A one-sided range still renders rather than vanishing.
    assert format_salary(None, 50000, is_vnd=False) == "$50k"


def test_format_salary_vietnam_is_monthly_millions():
    """The regression this guards: 30,000,000 VND read as "$30k"."""
    assert format_salary(30000000, 40000000, is_vnd=True) == "₫30M - ₫40M /mo"
    assert format_salary(30000000, 30000000, is_vnd=True) == "₫30M /mo"


def test_format_salary_absent_when_both_ends_missing():
    assert format_salary(None, None, is_vnd=False) is None
    assert format_salary(None, None, is_vnd=True) is None


# ── Digest ───────────────────────────────────────────────────────────────────


def test_digest_subject_counts_and_pluralizes():
    assert digest([job()]).subject == "Pathwise Prep Weekly: 1 new role"
    assert digest([job(), job()]).subject == "Pathwise Prep Weekly: 2 new roles"
    assert digest([]).subject == "Pathwise Prep Weekly"


def test_digest_escapes_hostile_text_in_markup():
    """A crawled title reaches an inbox. Unescaped, this is an injection."""
    d = digest([job(company="<script>alert(1)</script>", role='"><img src=x>')])
    assert "<script>" not in d.html
    assert "&lt;script&gt;" in d.html
    assert "<img src=x>" not in d.html


def test_digest_escapes_ampersands_in_apply_urls():
    d = digest([job(apply_url="https://example.test/a?b=1&c=2")])
    assert "b=1&amp;c=2" in d.html


def test_text_part_carries_no_html_entities():
    """The regression this guards.

    Sharing one escaped set of strings between the markup and the text part put
    ``Sophie&#x27;s Flats`` and ``b=1&amp;c=2`` in every text-only client.
    """
    d = digest([job(company="Sophie's Flats Inc.", apply_url="https://example.test/a?b=1&c=2")])
    assert "Sophie's Flats Inc." in d.text
    assert "&#x27;" not in d.text
    assert "&amp;" not in d.text
    assert "https://example.test/a?b=1&c=2" in d.text


def test_digest_caps_the_job_count():
    d = digest([job(role=f"Engineer {i}") for i in range(MAX_JOBS + 25)])
    assert d.job_count == MAX_JOBS
    assert (
        digest([job(role=f"Engineer {i}") for i in range(MAX_JOBS + 25)]).text.count(
            "https://example.test/apply"
        )
        == MAX_JOBS
    )


def test_digest_groups_by_track_and_leads_with_the_largest():
    d = digest(
        [
            job(career_track="finance", role="Quant Trader"),
            job(career_track="swe_data", role="SWE One"),
            job(career_track="swe_data", role="SWE Two"),
        ]
    )
    # swe_data has two rows to finance's one, so it must appear first.
    assert d.html.index("Software, Data &amp; AI") < d.html.index("Quant &amp; Finance")
    # A track with rows this week gets a heading; the labels are escaped.
    assert "Quant &amp; Finance" in d.html


def test_digest_omits_empty_sections():
    d = digest([job(career_track="swe_data")])
    assert "Quant" not in d.html
    assert "Consulting" not in d.html


def test_digest_empty_week_says_so_rather_than_rendering_blank():
    d = digest([])
    assert d.job_count == 0
    assert "No new roles" in d.html
    assert "No new roles" in d.text
    # The board link is still there, so the mail is not a dead end.
    assert "https://app.test" in d.html


def test_digest_always_carries_an_unsubscribe_link():
    """Not optional: bulk mail without one is a spam complaint waiting."""
    d = digest([job()])
    assert "https://api.test/newsletter/unsubscribe?token=t" in d.html
    assert "https://api.test/newsletter/unsubscribe?token=t" in d.text
    assert "Unsubscribe" in d.html


def test_digest_includes_the_postal_address_only_when_set():
    """CAN-SPAM wants one; an absent address is omitted, never invented."""
    without = digest([job()])
    assert "1 Main St" not in without.html

    with_address = digest([job()], postal_address="1 Main St, Boston MA")
    assert "1 Main St, Boston MA" in with_address.html


def test_digest_marks_vietnam_rows_and_formats_vnd():
    d = digest(
        [
            job(
                company="VNG",
                location="Ho Chi Minh City",
                salary_min=30000000,
                salary_max=40000000,
                tags=["vietnam"],
            )
        ]
    )
    assert "₫30M - ₫40M /mo" in d.html
    assert "Vietnam" in d.html
    # And no USD reading of the same numbers.
    assert "$30k" not in d.html


def test_digest_renders_resources_when_given():
    d = digest([job()], resources=[("Resume teardown", "https://app.test/r", "Cut a page")])
    assert "Resume teardown" in d.html and "Resume teardown" in d.text
    assert "https://app.test/r" in d.html


def test_digest_escapes_resource_fields_too():
    d = digest([job()], resources=[("<b>x</b>", "https://app.test/r", "<i>blurb</i>")])
    assert "<b>x</b>" not in d.html
    assert "&lt;b&gt;x&lt;/b&gt;" in d.html


def test_digest_uses_table_layout_not_flexbox():
    """Email clients ignore modern layout, so the structure has to be tables."""
    d = digest([job()])
    assert "<table" in d.html
    assert "display:flex" not in d.html
    assert "<style" not in d.html


def test_digest_is_a_complete_html_document():
    d = digest([job()])
    assert d.html.lstrip().startswith("<!doctype html>")
    assert "</html>" in d.html
