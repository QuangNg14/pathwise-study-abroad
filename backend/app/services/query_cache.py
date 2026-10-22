"""Short-lived per-process cache for exposure-filtered counts, stats and rankings.

Each worker keeps its own copy, like the other module-level caches; entries expire after
TTL_SECONDS, so new content and exposure top-up refreshes show up within that window. Keys must
include everything the result depends on (see entitlements.view_key for the caller's view).
"""

import time
from collections.abc import Awaitable, Callable, Hashable
from typing import Any

TTL_SECONDS = 300.0
MAX_ENTRIES = 1024

_entries: dict[Hashable, tuple[float, Any]] = {}


async def cached[T](key: Hashable, compute: Callable[[], Awaitable[T]]) -> T:
    now = time.monotonic()
    hit = _entries.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    value = await compute()
    if len(_entries) >= MAX_ENTRIES:
        _entries.clear()
    _entries[key] = (now + TTL_SECONDS, value)
    return value


def clear() -> None:
    _entries.clear()
