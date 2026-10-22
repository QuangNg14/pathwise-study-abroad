// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { FILTERED, scrubEvent, scrubUrl } from "./sentry-scrub.ts";

test("strips bodies, cookies, credentials and sensitive query params", () => {
  const event = scrubEvent({
    request: {
      url: "https://www.pathwiseprep.com/questions?token=abc&page=2#top",
      data: { resume: "text" },
      cookies: { __session: "x" },
      env: { REMOTE_ADDR: "1.2.3.4" },
      headers: { Authorization: "Bearer x", Cookie: "a=b", "User-Agent": "ua" },
      query_string: "code=123&tab=all",
    },
    user: { id: "user_1", email: "a@b.com", ip_address: "1.2.3.4" },
    breadcrumbs: [{ data: { url: "/api/x?session=s&ok=1" } }],
    message: "failed for jane.doe@example.com",
  });

  assert.equal(event.request.data, undefined);
  assert.equal(event.request.cookies, undefined);
  assert.equal(event.request.env, undefined);
  assert.deepEqual(event.request.headers, { "User-Agent": "ua" });
  assert.equal(event.request.url, `https://www.pathwiseprep.com/questions?token=${encodeURIComponent(FILTERED)}&page=2#top`);
  assert.equal(event.request.query_string, `code=${encodeURIComponent(FILTERED)}&tab=all`);
  assert.deepEqual(event.user, { id: "user_1" });
  assert.match(event.breadcrumbs[0].data.url, /^\/api\/x\?session=.+&ok=1$/);
  assert.ok(!event.breadcrumbs[0].data.url.includes("session=s&"));
  assert.equal(event.message, `failed for ${FILTERED}`);
});

test("leaves URLs without a query alone and handles users without an id", () => {
  assert.equal(scrubUrl("https://x.test/a/b"), "https://x.test/a/b");
  assert.deepEqual(scrubEvent({ user: { email: "a@b.com" } }).user, {});
});
