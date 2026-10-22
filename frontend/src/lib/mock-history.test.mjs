// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { toHistoryRows } from "./mock-history.ts";

function session(overrides) {
  return {
    id: "s1",
    user_id: "u1",
    problem_id: "p1",
    track_slug: "coding",
    status: "in_progress",
    current_phase_key: "clarify",
    final_report: null,
    started_at: "2026-01-01T10:00:00Z",
    completed_at: null,
    problem: { id: "p1", title: "Two Sum" },
    phases: [],
    answers: [],
    ...overrides,
  };
}

test("orders sessions newest first", () => {
  const rows = toHistoryRows([
    session({ id: "old", started_at: "2026-01-01T10:00:00Z" }),
    session({ id: "new", started_at: "2026-02-01T10:00:00Z" }),
  ]);
  assert.deepEqual(rows.map((r) => r.id), ["new", "old"]);
});

test("an in-progress session resumes with no score", () => {
  const [row] = toHistoryRows([session({ final_report: { overall_score: 9 } })]);
  assert.equal(row.finished, false);
  assert.equal(row.score, null);
  assert.equal(row.href, "/practice/track/coding/p1?session=s1");
  assert.equal(row.problemTitle, "Two Sum");
});

test("a finished session shows its overall score", () => {
  const [row] = toHistoryRows([
    session({ status: "completed", final_report: { overall_score: 7 } }),
  ]);
  assert.equal(row.finished, true);
  assert.equal(row.score, 7);
});

test("a finished session without a report has no score", () => {
  const [row] = toHistoryRows([session({ status: "completed" })]);
  assert.equal(row.score, null);
});
