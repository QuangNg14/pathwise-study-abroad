// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { buildCsp } from "./csp.ts";

function directives(csp) {
  return Object.fromEntries(csp.split("; ").map((d) => {
    const [name, ...values] = d.split(" ");
    return [name, values];
  }));
}

test("reports to the API origin and allows it for fetches", () => {
  const d = directives(buildCsp("https://api.example.com/some/path"));
  assert.deepEqual(d["report-uri"], ["https://api.example.com/csp-report"]);
  assert.ok(d["connect-src"].includes("https://api.example.com"));
  assert.deepEqual(d["frame-ancestors"], ["'none'"]);
  assert.deepEqual(d["object-src"], ["'none'"]);
  assert.ok(d["script-src"].includes("https://clerk.pathwiseprep.com"));
  assert.ok(d["frame-src"].includes("https://challenges.cloudflare.com"));
});

test("omits report-uri when the API URL is missing or invalid", () => {
  for (const url of [undefined, "", "not a url"]) {
    const d = directives(buildCsp(url));
    assert.equal(d["report-uri"], undefined);
    assert.ok(d["default-src"].includes("'self'"));
  }
});
