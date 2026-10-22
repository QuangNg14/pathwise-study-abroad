"""US federal grant signals: NSF Award Search and NIH RePORTER.

Grants are looked up by PI name, so a hit only counts for a professor when the PI name matches
and the awardee institution corroborates the OpenAlex affiliation (the two-source rule).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from app.services.scholar.http import TTL_SEARCH, ScholarFetcher
from app.services.scholar.resolve import Record, same_person

NSF_SOURCE = "nsf"
NSF_API = "https://api.nsf.gov/services/v1/awards.json"
NSF_FIELDS = "id,title,startDate,expDate,awardeeName,piFirstName,piLastName"
_NSF_KEEP = tuple(NSF_FIELDS.split(","))
NIH_SOURCE = "nih"
NIH_API = "https://api.reporter.nih.gov/v2/projects/search"
NIH_FIELDS = [
    "ApplId",
    "ProjectTitle",
    "ProjectStartDate",
    "ProjectEndDate",
    "Organization",
    "PrincipalInvestigators",
    "ProjectNum",
]


@dataclass(frozen=True)
class Grant:
    agency: str
    award_id: str
    title: str
    institution: str
    pi_names: tuple[str, ...]
    start_date: date | None
    end_date: date | None
    source_url: str

    def active(self, today: date) -> bool:
        return self.end_date is not None and self.end_date >= today


def _nsf_date(value: Any) -> date | None:
    try:
        return datetime.strptime(str(value), "%m/%d/%Y").date()
    except (TypeError, ValueError):
        return None


def _iso_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value)[:10])
    except (TypeError, ValueError):
        return None


def parse_nsf(data: dict[str, Any]) -> list[Grant]:
    out = []
    for a in (data.get("response") or {}).get("award") or []:
        award_id = str(a.get("id") or "")
        if not award_id:
            continue
        pi = " ".join(p for p in (a.get("piFirstName"), a.get("piLastName")) if p)
        out.append(
            Grant(
                agency="NSF",
                award_id=award_id,
                title=str(a.get("title") or ""),
                institution=str(a.get("awardeeName") or ""),
                pi_names=(pi,) if pi else (),
                start_date=_nsf_date(a.get("startDate")),
                end_date=_nsf_date(a.get("expDate")),
                source_url=f"https://www.nsf.gov/awardsearch/showAward?AWD_ID={award_id}",
            )
        )
    return out


def parse_nih(data: dict[str, Any]) -> list[Grant]:
    out = []
    for p in data.get("results") or []:
        appl_id = str(p.get("appl_id") or "")
        if not appl_id:
            continue
        pis = tuple(
            " ".join(x for x in (pi.get("first_name"), pi.get("last_name")) if x).title()
            for pi in p.get("principal_investigators") or []
        )
        out.append(
            Grant(
                agency="NIH",
                award_id=str(p.get("project_num") or appl_id),
                title=str(p.get("project_title") or ""),
                institution=str((p.get("organization") or {}).get("org_name") or ""),
                pi_names=tuple(n for n in pis if n),
                start_date=_iso_date(p.get("project_start_date")),
                end_date=_iso_date(p.get("project_end_date")),
                source_url=f"https://reporter.nih.gov/project-details/{appl_id}",
            )
        )
    return out


def nsf_minimal(data: Any) -> dict[str, Any]:
    """Award Search returns PI and program officer emails and phones; keep only what we read."""
    awards = ((data or {}).get("response") or {}).get("award") or []
    return {"response": {"award": [{k: a.get(k) for k in _NSF_KEEP} for a in awards]}}


async def nsf_awards(f: ScholarFetcher, first: str, last: str) -> list[Grant]:
    data = await f.get_json(
        NSF_SOURCE,
        NSF_API,
        params={"pdPIName": f"{first} {last}", "printFields": NSF_FIELDS, "rpp": 25},
        ttl=TTL_SEARCH,
        shape=nsf_minimal,
    )
    return parse_nsf(data) if data else []


async def nih_projects(f: ScholarFetcher, first: str, last: str) -> list[Grant]:
    data = await f.get_json(
        NIH_SOURCE,
        NIH_API,
        json_body={
            "criteria": {"pi_names": [{"first_name": first, "last_name": last}]},
            "include_fields": NIH_FIELDS,
            "offset": 0,
            "limit": 25,
        },
        ttl=TTL_SEARCH,
    )
    return parse_nih(data) if data else []


def grants_for(grants: list[Grant], name: str, institutions: list[str], today: date) -> list[Grant]:
    """Active grants whose PI is this person: name plus a corroborating awardee institution."""
    person = Record(source="openalex", name=name, orgs=tuple(institutions))
    out = []
    for g in grants:
        if not g.active(today):
            continue
        if any(
            same_person(person, Record(source=g.agency.lower(), name=pi, orgs=(g.institution,)))
            for pi in g.pi_names
        ):
            out.append(g)
    return sorted(out, key=lambda g: g.end_date or today, reverse=True)
