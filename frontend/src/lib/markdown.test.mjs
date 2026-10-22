// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { cleanMarkdown, stripMarkdown, topHeadingLevel } from "./markdown.ts";

test("strips emphasis, headings and rules", () => {
  assert.equal(
    stripMarkdown("## Round 1\n\n**Tell me about** a _time_\n\n---\n\n- item one\n1. item two"),
    "Round 1 Tell me about a time item one item two"
  );
});

test("keeps link text and drops code fences", () => {
  assert.equal(stripMarkdown("See [docs](https://x.y) ```py\nprint(1)\n``` and `code`"), "See docs and code");
});

test("handles empty input", () => {
  assert.equal(stripMarkdown(null), "");
  assert.equal(stripMarkdown(""), "");
});

const LESSON = [
  "# Lesson 24",
  "",
  "### Agenda",
  "",
  "1. Intro",
  "",
  "### 1. Intro",
  "",
  "```python",
  "# Test",
  "grid = [[0]]",
  "",
  "",
  "",
  "print(grid)",
  "```",
  "",
  "See [[Graph Notes|graphs]].",
].join("\n");

test("cleanMarkdown drops the H1 but keeps code comments and code verbatim", () => {
  const out = cleanMarkdown(LESSON);
  assert.ok(!out.includes("# Lesson 24"));
  assert.ok(out.includes("# Test"));
  assert.ok(out.includes("grid = [[0]]\n\n\n\nprint(grid)"));
  assert.ok(out.includes("See graphs."));
});

test("cleanMarkdown removes a trailing Contents section", () => {
  const out = cleanMarkdown("Intro\n\n## Contents\n\n- A\n- Zebra\n- B");
  assert.equal(out, "Intro");
});

test("topHeadingLevel ignores headings inside code", () => {
  assert.equal(topHeadingLevel(cleanMarkdown(LESSON)), 3);
  assert.equal(topHeadingLevel("## A\n\n### B"), 2);
  assert.equal(topHeadingLevel("```\n## not a heading\n```\n\n#### C"), 4);
  assert.equal(topHeadingLevel("plain text"), 6);
});
