"""RFC 5545 writer: CRLF, 75-octet folding, TEXT escaping, all-day events, stable UIDs."""

from datetime import UTC, date, datetime

from app.services.ics import IcsEvent, build_calendar, escape_text, fold_line


def _unfold(text: str) -> str:
    return text.replace("\r\n ", "")


def test_escaping() -> None:
    assert escape_text("a,b;c\\d\ne\r\nf") == "a\\,b\\;c\\\\d\\ne\\nf"


def test_short_lines_are_not_folded() -> None:
    assert fold_line("SUMMARY:short") == "SUMMARY:short"
    assert fold_line("X" * 75) == "X" * 75


def test_folding_respects_75_octets_and_utf8() -> None:
    line = "SUMMARY:" + "Học bổng Chính phủ Hàn Quốc " * 10
    folded = fold_line(line)
    physical = folded.split("\r\n")
    assert len(physical) > 1
    for i, part in enumerate(physical):
        assert len(part.encode("utf-8")) <= 75
        if i:
            assert part.startswith(" ")
    assert _unfold(folded) == line
    for part in physical:
        part.encode("utf-8").decode("utf-8")


def test_calendar_shape() -> None:
    stamp = datetime(2026, 10, 1, 8, 30, tzinfo=UTC)
    events = [
        IcsEvent(
            uid="scholarship-1@pathwiseprep.com",
            day=date(2026, 11, 4),
            summary="Chevening, UK: deadline; apply",
            description="Nguồn / Source: https://www.chevening.org\nVerified: 2026-10-01",
            url="https://www.chevening.org/scholarships/",
            stamp=stamp,
        )
    ]
    text = build_calendar(events, "Pathwise Prep: học bổng")
    assert text.endswith("\r\n")
    assert "\n" not in text.replace("\r\n", "")
    lines = _unfold(text).split("\r\n")[:-1]
    assert lines[0] == "BEGIN:VCALENDAR" and lines[-1] == "END:VCALENDAR"
    assert "VERSION:2.0" in lines and any(line.startswith("PRODID:") for line in lines)
    assert "UID:scholarship-1@pathwiseprep.com" in lines
    assert "DTSTAMP:20261001T083000Z" in lines
    assert "DTSTART;VALUE=DATE:20261104" in lines
    assert "DTEND;VALUE=DATE:20261105" in lines
    assert "SUMMARY:Chevening\\, UK: deadline\\; apply" in lines
    assert "DESCRIPTION:Nguồn / Source: https://www.chevening.org\\nVerified: 2026-10-01" in lines
    assert "URL:https://www.chevening.org/scholarships/" in lines
    assert lines.count("BEGIN:VEVENT") == lines.count("END:VEVENT") == 1


def test_output_is_deterministic_for_stable_uids() -> None:
    event = IcsEvent(
        uid="program-1-abc@pathwiseprep.com",
        day=date(2026, 12, 1),
        summary="x",
        stamp=datetime(2026, 10, 1, tzinfo=UTC),
    )
    assert build_calendar([event], "c") == build_calendar([event], "c")


def test_unsafe_url_is_dropped() -> None:
    event = IcsEvent(
        uid="u@x",
        day=date(2026, 12, 1),
        summary="x",
        url="https://a.example\r\nATTACH:evil",
        stamp=datetime(2026, 10, 1, tzinfo=UTC),
    )
    text = build_calendar([event], "c")
    assert "URL:" not in text and "ATTACH" not in text


def test_empty_calendar_is_valid() -> None:
    assert build_calendar([], "c").split("\r\n")[0] == "BEGIN:VCALENDAR"
