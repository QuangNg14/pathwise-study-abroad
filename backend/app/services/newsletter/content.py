"""Digest rendering. Pure: takes rows in, returns strings out.

No DB and no network, so the whole email can be asserted against in a test.
Nothing here reaches for a template engine: the body is a handful of nested
tables, and a dependency for that would be more moving parts than the problem
has.

Two constraints shape the markup, and both are reasons it does not look like
the app:

1. Email clients strip ``<style>`` blocks, ignore flexbox and grid, and are
   inconsistent about ``<div>`` layout. Nested tables with inline styles are the
   only thing that renders the same in Gmail, Outlook and Apple Mail.
2. Every value here originates in a crawled feed. A job title is attacker-
   controlled text, so it is escaped before it reaches the markup. Skipping that
   is a mail-wide HTML injection, not a cosmetic bug.
"""

from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime

# Pathwise teal, matching the app's primary.
_ACCENT = "#0f766e"
_INK = "#1c1917"
_MUTED = "#57534e"
_RULE = "#e7e5e4"
_GROUND = "#f5f5f4"

# One digest should be readable in a minute. The board holds thousands; the
# email is a pointer to it, not a copy of it.
MAX_JOBS = 12

_TRACK_LABELS = {
    "swe_data": "Software, Data & AI",
    "finance": "Quant & Finance",
    "consulting": "Consulting",
}


@dataclass(frozen=True)
class Digest:
    subject: str
    html: str
    text: str
    job_count: int


def format_salary(salary_min: int | None, salary_max: int | None, *, is_vnd: bool) -> str | None:
    """Render a range the way the board does.

    Vietnam rows carry monthly VND, US rows annual USD. Getting that backwards
    turns 30,000,000 VND into "$30k", which is the reason the ``vietnam`` tag is
    load bearing rather than decorative.
    """
    if not salary_min and not salary_max:
        return None
    lo, hi = salary_min or salary_max, salary_max or salary_min
    # The guard above returns when both are None, so at least one is set here.
    assert lo is not None and hi is not None
    if is_vnd:
        if lo == hi:
            return f"₫{round(lo / 1_000_000)}M /mo"
        return f"₫{round(lo / 1_000_000)}M - ₫{round(hi / 1_000_000)}M /mo"
    if lo == hi:
        return f"${round(lo / 1000)}k"
    return f"${round(lo / 1000)}k - ${round(hi / 1000)}k"


def _is_vietnam(job) -> bool:
    tags = getattr(job, "tags", None) or []
    return "vietnam" in tags


def _job_row(job) -> dict:
    """Pull the fields the email needs off a row.

    Text and markup are carried separately: the ``*_text`` keys are what the
    plain-text alternative prints, the bare keys are HTML-escaped for the
    markup. Sharing one set would put entities in the text part, so a company
    like Sophie's Flats would read ``Sophie&#x27;s Flats`` in every text-only
    client.
    """
    is_vnd = _is_vietnam(job)
    company = (job.company or "").strip()
    role = (job.role or "").strip()
    location = (job.location or "").strip()
    return {
        "company_text": company,
        "role_text": role,
        "location_text": location,
        "company": html.escape(company),
        "role": html.escape(role),
        "location": html.escape(location),
        # Also split: a query string in the text part must stay &, not &amp;,
        # or copy-pasting the link out of a text-only client breaks it.
        "url_text": (job.apply_url or "").strip(),
        "url": html.escape(job.apply_url or "", quote=True),
        "salary": format_salary(
            getattr(job, "salary_min", None), getattr(job, "salary_max", None), is_vnd=is_vnd
        ),
        "level": (job.level or "").replace("_", " ").title(),
        "is_remote": bool(getattr(job, "is_remote", False)),
        "sponsors_h1b": bool(getattr(job, "sponsors_h1b", False)),
        "is_vietnam": is_vnd,
    }


def _badges(row: dict) -> str:
    """The small pills under each role, as inline-styled spans."""
    chips = []
    if row["location"]:
        chips.append(row["location"])
    if row["is_remote"]:
        chips.append("Remote")
    if row["level"]:
        chips.append(row["level"])
    if row["is_vietnam"]:
        chips.append("Vietnam")
    if row["sponsors_h1b"]:
        chips.append("H-1B sponsor")
    if row["salary"]:
        chips.append(row["salary"])
    if not chips:
        return ""
    spans = "".join(
        f'<span style="display:inline-block;margin:0 6px 4px 0;padding:2px 8px;'
        f"border:1px solid {_RULE};border-radius:999px;font-size:12px;color:{_MUTED};"
        f'white-space:nowrap;">{html.escape(c)}</span>'
        for c in chips
    )
    return f'<div style="margin-top:8px;">{spans}</div>'


def _job_html(row: dict) -> str:
    return f"""
      <tr><td style="padding:16px 0;border-bottom:1px solid {_RULE};">
        <div style="font-size:15px;font-weight:600;color:{_INK};">
          {row["company"]}
        </div>
        <div style="font-size:14px;color:{_INK};margin-top:2px;">
          {row["role"]}
        </div>
        {_badges(row)}
        <div style="margin-top:10px;">
          <a href="{row["url"]}"
             style="display:inline-block;background:{_ACCENT};color:#ffffff;
                    text-decoration:none;font-size:13px;font-weight:600;
                    padding:7px 14px;border-radius:6px;">View role</a>
        </div>
      </td></tr>"""


def _resource_html(title: str, url: str, blurb: str) -> str:
    return f"""
      <tr><td style="padding:12px 0;border-bottom:1px solid {_RULE};">
        <a href="{html.escape(url, quote=True)}"
           style="font-size:14px;font-weight:600;color:{_ACCENT};text-decoration:none;">
          {html.escape(title)}
        </a>
        <div style="font-size:13px;color:{_MUTED};margin-top:2px;">{html.escape(blurb)}</div>
      </td></tr>"""


def pick_companies(
    new_counts: dict[str, tuple[str, int]], targets: Sequence[str], limit: int = 3
) -> tuple[list[tuple[str, int]], bool]:
    """Companies to feature, as ``(name, new_question_count)``, and whether they are personal.

    ``new_counts`` maps a company slug to its display name and count of questions added this
    week; ``targets`` are slugs too. A subscriber's target companies with new questions come
    first; with none, the week's busiest companies stand in.
    """
    personal = []
    for target in targets:
        hit = new_counts.get(str(target).strip().lower())
        if hit and hit not in personal:
            personal.append(hit)
    if personal:
        return personal[:limit], True
    busiest = sorted(new_counts.values(), key=lambda c: (-c[1], c[0]))
    return busiest[:limit], False


def _company_html(name: str, count: int, url: str) -> str:
    noun = "question" if count == 1 else "questions"
    return f"""
      <tr><td style="padding:10px 0;border-bottom:1px solid {_RULE};">
        <a href="{html.escape(url, quote=True)}"
           style="font-size:14px;font-weight:600;color:{_ACCENT};text-decoration:none;">
          {html.escape(name)}
        </a>
        <span style="font-size:13px;color:{_MUTED};">&nbsp;{count} new {noun}</span>
      </td></tr>"""


def build_digest(
    jobs,
    *,
    issue_key: str,
    site_url: str,
    unsubscribe_url: str,
    resources=(),
    companies=(),
    companies_personal: bool = False,
    max_jobs: int = MAX_JOBS,
    today: date | None = None,
    postal_address: str = "",
) -> Digest:
    """Render one weekly digest.

    ``jobs`` is any sequence of rows exposing the ``job_postings`` attributes;
    they are already ordered newest first by the caller, and are grouped here
    for display only. ``resources`` is an optional sequence of
    ``(title, url, blurb)``. ``companies`` is an optional sequence of
    ``(name, new_question_count, url)``; ``companies_personal`` says they are the
    subscriber's target companies rather than the week's busiest.
    """
    day = today or datetime.now(UTC).date()
    site = site_url.rstrip("/")

    # Truncated once, then zipped, so the row list and the source list cannot
    # drift out of step.
    selected = list(jobs)[:max_jobs]
    rows = [_job_row(j) for j in selected]
    job_count = len(rows)

    # Grouped for display only; the caller's newest-first order is preserved
    # within each track.
    grouped: dict[str, list[dict]] = {}
    for job, row in zip(selected, rows):
        grouped.setdefault(getattr(job, "career_track", None) or "swe_data", []).append(row)

    if job_count:
        subject = f"Pathwise Prep Weekly: {job_count} new role{'s' if job_count != 1 else ''}"
    else:
        subject = "Pathwise Prep Weekly"

    sections = []
    # Ordered so the largest section leads, and a track with nothing this week
    # does not get an empty heading.
    for track, track_rows in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
        cards = "".join(_job_html(r) for r in track_rows)
        sections.append(
            f"""
      <tr><td style="padding:24px 0 0 0;">
        <div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;
                    color:{_ACCENT};font-weight:700;">
          {html.escape(_TRACK_LABELS.get(track, track))}
        </div>
      </td></tr>
      <tr><td><table role="presentation" width="100%" cellpadding="0"
                     cellspacing="0" border="0">{cards}</table></td></tr>"""
        )

    resource_rows = "".join(_resource_html(*r) for r in resources)
    companies_heading = (
        "New questions at your target companies"
        if companies_personal
        else "Most new interview questions this week"
    )
    company_rows = "".join(_company_html(*c) for c in companies)
    companies_block = (
        f"""
      <tr><td style="padding:24px 0 0 0;">
        <div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;
                    color:{_ACCENT};font-weight:700;">{companies_heading}</div>
      </td></tr>
      <tr><td><table role="presentation" width="100%" cellpadding="0"
                     cellspacing="0" border="0">{company_rows}</table></td></tr>"""
        if company_rows
        else ""
    )
    resources_block = (
        f"""
      <tr><td style="padding:24px 0 0 0;">
        <div style="font-size:12px;letter-spacing:0.08em;text-transform:uppercase;
                    color:{_ACCENT};font-weight:700;">Fresh on Pathwise Prep</div>
      </td></tr>
      <tr><td><table role="presentation" width="100%" cellpadding="0"
                     cellspacing="0" border="0">{resource_rows}</table></td></tr>"""
        if resource_rows
        else ""
    )

    empty_block = (
        f"""
      <tr><td style="padding:24px 0;color:{_MUTED};font-size:14px;">
        No new roles cleared our bar this week. The board is still open, and next
        week's crawl may surface something worth your time.
      </td></tr>"""
        if not job_count
        else ""
    )

    body = f"""<!doctype html>
<html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(subject)}</title></head>
<body style="margin:0;padding:0;background:{_GROUND};">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"
       style="background:{_GROUND};padding:24px 12px;">
  <tr><td align="center">
    <table role="presentation" width="600" cellpadding="0" cellspacing="0" border="0"
           style="width:600px;max-width:100%;background:#ffffff;border-radius:12px;
                  padding:32px;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',
                  Helvetica,Arial,sans-serif;color:{_INK};">
      <tr><td>
        <div style="font-size:20px;font-weight:700;letter-spacing:-0.02em;">
          Pathwise <span style="color:{_ACCENT};">Prep</span>
        </div>
        <div style="font-size:12px;color:{_MUTED};margin-top:4px;">
          Week of {day.strftime("%B %d, %Y")}
        </div>
      </td></tr>
      <tr><td style="padding-top:20px;font-size:15px;line-height:1.55;">
        {
        "Here are the newest roles our crawler picked up this week."
        if job_count
        else "Here is this week's update."
    }
      </td></tr>
      {companies_block}
      {"".join(sections)}
      {empty_block}
      {resources_block}
      <tr><td style="padding-top:28px;">
        <a href="{html.escape(site, quote=True)}"
           style="display:inline-block;border:1px solid {_ACCENT};color:{_ACCENT};
                  text-decoration:none;font-size:13px;font-weight:600;
                  padding:9px 16px;border-radius:6px;">Browse the full board</a>
      </td></tr>
      <tr><td style="padding-top:28px;border-top:1px solid {_RULE};margin-top:24px;">
        <div style="font-size:12px;color:{_MUTED};line-height:1.6;padding-top:16px;">
          You are receiving this because you subscribed to Pathwise Prep updates.<br>
          <a href="{html.escape(unsubscribe_url, quote=True)}"
             style="color:{_MUTED};text-decoration:underline;">Unsubscribe</a>
          {
        f'<div style="margin-top:8px;">{html.escape(postal_address)}</div>'
        if postal_address
        else ""
    }
        </div>
      </td></tr>
    </table>
  </td></tr>
</table>
</body></html>"""

    text_lines = [subject, f"Week of {day.strftime('%B %d, %Y')}", ""]
    if companies:
        text_lines.append(companies_heading.upper())
        for name, count, url in companies:
            text_lines += [f"  {name}: {count} new", f"    {url}"]
        text_lines.append("")
    for track, track_rows in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
        text_lines.append(_TRACK_LABELS.get(track, track).upper())
        for r in track_rows:
            bits = [b for b in (r["location_text"], r["level"], r["salary"]) if b]
            text_lines.append(f"  {r['company_text']} - {r['role_text']}")
            if bits:
                text_lines.append(f"    {', '.join(bits)}")
            text_lines.append(f"    {r['url_text']}")
        text_lines.append("")
    if not job_count:
        text_lines += ["No new roles cleared our bar this week.", ""]
    for title, url, blurb in resources:
        text_lines += [f"{title}: {blurb}", f"  {url}"]
    text_lines += ["", f"Browse the full board: {site}", f"Unsubscribe: {unsubscribe_url}"]

    return Digest(subject=subject, html=body, text="\n".join(text_lines), job_count=job_count)
