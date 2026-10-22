"""Deadline helpers for shortlist items."""

from __future__ import annotations

from datetime import date
from typing import Any


def _parse(value: Any) -> date | None:
    if not isinstance(value, str):
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def next_program_deadline(rounds: Any, today: date) -> tuple[date | None, str | None]:
    """Earliest round deadline on or after ``today`` as (date, round name)."""
    best: tuple[date, str | None] | None = None
    for item in rounds if isinstance(rounds, list) else []:
        if not isinstance(item, dict):
            continue
        deadline = _parse(item.get("deadline"))
        if deadline is None or deadline < today:
            continue
        if best is None or deadline < best[0]:
            name = item.get("name")
            best = (deadline, str(name) if name else None)
    return best if best else (None, None)
