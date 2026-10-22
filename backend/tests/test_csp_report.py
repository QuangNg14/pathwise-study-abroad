"""CSP report intake: accepts both report formats, logs a redacted summary, never errors."""

import json
import logging

from app.api.csp import MAX_REPORT_BYTES


async def test_legacy_report_is_logged_without_query_strings(client, caplog) -> None:
    report = {
        "csp-report": {
            "document-uri": "https://www.pathwiseprep.com/questions/abc?token=secret#frag",
            "violated-directive": "script-src-elem",
            "effective-directive": "script-src-elem",
            "blocked-uri": "https://evil.example/x.js?session=secret",
            "source-file": "https://www.pathwiseprep.com/_next/app.js?v=1",
            "line-number": 12,
            "disposition": "report",
        }
    }
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        resp = await client.post(
            "/csp-report",
            content=json.dumps(report),
            headers={"Content-Type": "application/csp-report"},
        )

    assert resp.status_code == 204
    logged = "\n".join(r.getMessage() for r in caplog.records if r.name == "app.csp")
    assert "csp_violation" in logged
    assert "script-src-elem" in logged
    assert "https://evil.example/x.js" in logged
    assert "/questions/abc" in logged
    assert "secret" not in logged and "frag" not in logged


async def test_reporting_api_batch_is_logged(client, caplog) -> None:
    reports = [
        {
            "type": "csp-violation",
            "body": {
                "documentURL": "https://www.pathwiseprep.com/",
                "effectiveDirective": "img-src",
                "blockedURL": "data",
                "disposition": "report",
            },
        },
        {"type": "deprecation", "body": {"id": "x"}},
    ]
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        resp = await client.post(
            "/csp-report",
            content=json.dumps(reports),
            headers={"Content-Type": "application/reports+json"},
        )

    assert resp.status_code == 204
    records = [r for r in caplog.records if r.name == "app.csp"]
    assert len(records) == 1
    assert "img-src" in records[0].getMessage()


async def test_malformed_and_oversized_bodies_are_ignored(client, caplog) -> None:
    with caplog.at_level(logging.WARNING, logger="app.csp"):
        for body in (b"", b"not json", b"{}", b"[1, 2]", b"x" * (MAX_REPORT_BYTES + 1)):
            resp = await client.post(
                "/csp-report", content=body, headers={"Content-Type": "application/csp-report"}
            )
            assert resp.status_code == 204
    assert not [r for r in caplog.records if r.name == "app.csp"]
