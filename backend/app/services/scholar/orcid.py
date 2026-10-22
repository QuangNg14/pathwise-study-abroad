"""ORCID public API (pub.orcid.org): employment records, used as an affiliation signal."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.services.scholar.http import TTL_RECORD, ScholarFetcher

SOURCE = "orcid"
API = "https://pub.orcid.org/v3.0"


@dataclass(frozen=True)
class Employment:
    organization: str
    department: str | None
    role_title: str | None
    start_year: int | None
    end_year: int | None
    source_url: str

    @property
    def current(self) -> bool:
        return self.end_year is None


def _year(date_part: dict[str, Any] | None) -> int | None:
    value = ((date_part or {}).get("year") or {}).get("value")
    try:
        return int(value) if value else None
    except (TypeError, ValueError):
        return None


def parse_employments(data: dict[str, Any], orcid: str) -> list[Employment]:
    out: list[Employment] = []
    for group in data.get("affiliation-group") or []:
        for summary in group.get("summaries") or []:
            emp = (summary or {}).get("employment-summary") or {}
            org = ((emp.get("organization") or {}).get("name") or "").strip()
            if not org:
                continue
            out.append(
                Employment(
                    organization=org,
                    department=emp.get("department-name"),
                    role_title=emp.get("role-title"),
                    start_year=_year(emp.get("start-date")),
                    end_year=_year(emp.get("end-date")),
                    source_url=f"https://orcid.org/{orcid}",
                )
            )
    return out


async def employments(f: ScholarFetcher, orcid: str) -> list[Employment]:
    data = await f.get_json(
        SOURCE,
        f"{API}/{orcid}/employments",
        headers={"Accept": "application/json"},
        ttl=TTL_RECORD,
    )
    return parse_employments(data, orcid) if data else []
