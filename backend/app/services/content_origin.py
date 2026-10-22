"""Where a practice problem's wording came from, derived from its source_url host.

Migration 028 backfills practice_problems.content_origin with the same mapping in SQL;
tests keep the two in lockstep.
"""

from urllib.parse import urlsplit

ORIGINAL = "original"
OPEN_LICENSE = "open_license"

# (host, origin); a host also matches its subdomains (www.geeksforgeeks.org).
ORIGIN_HOSTS: tuple[tuple[str, str], ...] = (
    ("tryexponent.com", "tryexponent"),
    ("geeksforgeeks.org", "geeksforgeeks"),
    ("mergersandinquisitions.com", "mergers_inquisitions"),
    ("leetcode.com", "leetcode"),
    ("github.com", OPEN_LICENSE),
)

# Third-party wording: hidden from non-staff until the row is rewritten.
THIRD_PARTY_ORIGINS: tuple[str, ...] = (
    "tryexponent",
    "geeksforgeeks",
    "mergers_inquisitions",
    "leetcode",
)

# Exposed at settings.restricted_source_exposure_percent instead of the global share.
RESTRICTED_ORIGINS: tuple[str, ...] = ("geeksforgeeks", "mergers_inquisitions")


def origin_for_url(url: str | None) -> str:
    if not url:
        return ORIGINAL
    try:
        host = (urlsplit(url.strip()).hostname or "").lower()
    except ValueError:
        return ORIGINAL
    for domain, origin in ORIGIN_HOSTS:
        if host == domain or host.endswith(f".{domain}"):
            return origin
    return ORIGINAL
