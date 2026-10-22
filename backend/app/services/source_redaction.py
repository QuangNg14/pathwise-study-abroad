"""Redact third-party source attribution from user-facing interview content.

Scraped interview content is stored with its provenance intact for the ETL pipeline;
this module removes that provenance at the API boundary so users never see the
external site names or links, except an interview's own http(s) source_url on /interviews
routes (the "Original post" link). Employer names and identifiers are left untouched.
"""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit

COMMUNITY = "community"

_DOMAINS = (
    r"1point3acres\.com",
    r"tryexponent\.com",
    r"aced\.io",
    r"geeksforgeeks\.org",
    r"interviewing\.io",
    r"xiaohongshu\.com",
    r"xhslink\.com",
    r"rednote\.com",
    r"glassdoor\.[a-z.]+",
    r"reddit\.com",
    r"redd\.it",
    r"leetcode\.(?:com|cn)",
    r"pramp\.com",
    r"teamblind\.com",
)
_DOMAIN = r"(?:[\w-]+\.)*(?:" + "|".join(_DOMAINS) + r")"
_URL_TAIL = r"(?:/[^\s)\]>\"'<]*)?"

_MARKDOWN_LINK = re.compile(
    r"\[([^\]]*)\]\(\s*(?:https?://)?" + _DOMAIN + _URL_TAIL + r"\s*\)", re.I
)
_URL = re.compile(r"(?:https?://)?" + _DOMAIN + _URL_TAIL, re.I)
# "[https://x.com/a](https://x.com/a)": a link whose visible text is itself a URL carries no
# prose worth keeping, whatever the domain.
_URL_LABEL_LINK = re.compile(r"\[\s*(?:https?://|www\.)[^\]\n]*\]\(\s*[^)\s]*\s*\)", re.I)

_SOURCE_TERM = re.compile(
    r"1point3acres|一亩三分地|\b1p3a\b|try\s?exponent|\bExponent\b|\bAced\b|小红书|rednote|xiaohongshu"
    r"|glassdoor|reddit|leetcode|力扣|pramp|teamblind|geeksforgeeks|interviewing\.io|" + _DOMAIN,
    re.I,
)
_ATTRIBUTION_LINE = re.compile(
    r"^\s*(?:[-*>]\s*)?(?:\*\*)?(?:sources?|原帖|来源|原文|出处|via|links?|链接|url)(?:\*\*)?\s*[:：]",
    re.I,
)

_FORUM = "a community forum"
_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bAced\s*\(formerly\s+Exponent\)", re.I), "an interview prep platform"),
    (re.compile(r"\btry\s?exponent\b", re.I), "an interview prep platform"),
    (re.compile(r"\bExponent\b"), "an interview prep platform"),
    (re.compile(r"1point3acres|一亩三分地|\b1p3a\b", re.I), _FORUM),
    (re.compile(r"小红书|\bred\s?note\b|\bxiaohongshu\b", re.I), _FORUM),
    (re.compile(r"\bglassdoor\b", re.I), _FORUM),
    (re.compile(r"(?<![\w/])r/[A-Za-z0-9_]+"), _FORUM),
    (re.compile(r"\breddit\b", re.I), _FORUM),
    (re.compile(r"\bpramp\b|\binterviewing\.io\b", re.I), "a peer mock interview platform"),
    (re.compile(r"\bgeeks\s?for\s?geeks\b", re.I), "a coding tutorial site"),
    (re.compile(r"\bteam\s?blind\b", re.I), _FORUM),
    (re.compile(r"(?:\bleetcode|力扣)\s*#?\s*(\d+)", re.I), r"Problem \1"),
    (re.compile(r"\bleetcode\b|力扣", re.I), "Coding"),
)

_EXTERNAL_SOURCES = {
    "1point3acres",
    "1p3a",
    "tryexponent",
    "exponent",
    "aced",
    "rednote",
    "xiaohongshu",
    "glassdoor",
    "reddit",
    "leetcode",
    "pramp",
    "blind",
    "geeksforgeeks",
    "interviewing",
}

# Keys whose values are identifiers or employer names, never attribution text.
_PRESERVED_KEYS = {"id", "company", "slug", "language", "code", "starter_code"}
_COUNT_KEYS = ("count", "interview_count")
# Provenance kept in the DB for the ETL pipeline. A thread id's prefix names the site it was
# scraped from, so only a Pathwise/community flag survives; source_url is sent only where
# redact_payload is called with keep_source_url.
_DROPPED_KEYS = frozenset({"source_url", "source_thread_id"})
_PATHWISE_THREAD_PREFIXES = ("pw_", "bank_pw_")


def redact_text(text: str) -> str:
    if "](" in text:
        text = _URL_LABEL_LINK.sub("", text)
    if not _SOURCE_TERM.search(text):
        return text
    lines = [
        line
        for line in text.split("\n")
        if not (_ATTRIBUTION_LINE.match(line) and _SOURCE_TERM.search(line))
    ]
    out = "\n".join(lines)
    out = _MARKDOWN_LINK.sub(r"\1", out)
    out = _URL.sub("", out)
    for pattern, replacement in _REPLACEMENTS:
        out = pattern.sub(replacement, out)
    return out


def _redact_source(value: Any) -> Any:
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized.startswith(tuple(_EXTERNAL_SOURCES)) or _SOURCE_TERM.search(normalized):
            return COMMUNITY
    return value


def _merge_source_counts(items: list[Any]) -> list[Any]:
    """Collapse rows like {"source": ..., "count": n} that now share the same source."""
    if not items or not all(isinstance(i, dict) and "source" in i for i in items):
        return items
    count_key = next((k for k in _COUNT_KEYS if all(k in i for i in items)), None)
    if count_key is None or not all(set(i) == {"source", count_key} for i in items):
        return items
    merged: dict[Any, int] = {}
    for item in items:
        merged[item["source"]] = merged.get(item["source"], 0) + (item[count_key] or 0)
    return [{"source": s, count_key: c} for s, c in merged.items()]


def _http_url(value: Any) -> str | None:
    """The URL if it is an absolute http(s) link; javascript:, relative and others are None."""
    if not isinstance(value, str):
        return None
    url = value.strip()
    parts = urlsplit(url)
    return url if parts.scheme.lower() in ("http", "https") and parts.netloc else None


def redact_payload(value: Any, key: str | None = None, keep_source_url: bool = False) -> Any:
    if key in _PRESERVED_KEYS:
        return value
    if key == "source":
        return _redact_source(value)
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        out = {
            k: redact_payload(v, k, keep_source_url)
            for k, v in value.items()
            if k not in _DROPPED_KEYS
        }
        if keep_source_url and "source_url" in value:
            out["source_url"] = _http_url(value["source_url"])
        if "source_thread_id" in value:
            thread_id = value["source_thread_id"]
            out["pathwise_authored"] = isinstance(thread_id, str) and thread_id.startswith(
                _PATHWISE_THREAD_PREFIXES
            )
        return out
    if isinstance(value, list):
        return _merge_source_counts([redact_payload(v, None, keep_source_url) for v in value])
    return value
