// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { ANON_ID_KEY, aiReferrerSource, createAnalytics, pageUrl } from "./analytics-core.ts";

function setup({ key = "phc_test", consent = true } = {}) {
  const data = new Map();
  const sent = [];
  const state = { consent };
  let n = 0;
  const client = createAnalytics({
    key,
    host: "https://eu.i.posthog.com/",
    hasConsent: () => state.consent,
    storage: () => ({
      getItem: (k) => (data.has(k) ? data.get(k) : null),
      setItem: (k, v) => data.set(k, String(v)),
      removeItem: (k) => data.delete(k),
    }),
    send: (url, body) => sent.push({ url, body: JSON.parse(body) }),
    context: () => ({ $pathname: "/dashboard" }),
    newId: () => `anon-${++n}`,
  });
  return { client, sent, data, state };
}

test("nothing is sent or stored without consent", () => {
  const { client, sent, data } = setup({ consent: false });
  client.capture("$pageview");
  client.identify("user_1");
  assert.equal(sent.length, 0);
  assert.equal(data.size, 0);
  assert.equal(client.enabled(), false);
});

test("nothing is sent without a key", () => {
  const { client, sent } = setup({ key: "" });
  client.capture("$pageview");
  assert.equal(sent.length, 0);
});

test("anonymous events use a stored id and skip person profiles", () => {
  const { client, sent, data } = setup();
  client.capture("$pageview");
  client.capture("checkout_start", { plan_id: "pro_monthly" });
  assert.equal(sent[0].url, "https://eu.i.posthog.com/i/v0/e/");
  assert.equal(sent[0].body.api_key, "phc_test");
  assert.equal(sent[0].body.distinct_id, "anon-1");
  assert.equal(sent[1].body.distinct_id, "anon-1");
  assert.equal(sent[1].body.properties.$process_person_profile, false);
  assert.equal(sent[1].body.properties.plan_id, "pro_monthly");
  assert.equal(sent[1].body.properties.$pathname, "/dashboard");
  assert.equal(data.get(ANON_ID_KEY), "anon-1");
});

test("identify links the anonymous id once, then events use the user id", () => {
  const { client, sent } = setup();
  client.capture("$pageview");
  client.identify("user_1");
  client.identify("user_1");
  client.capture("onboarding_complete");
  const identifies = sent.filter((s) => s.body.event === "$identify");
  assert.equal(identifies.length, 1);
  assert.equal(identifies[0].body.distinct_id, "user_1");
  assert.equal(identifies[0].body.properties.$anon_distinct_id, "anon-1");
  const last = sent.at(-1).body;
  assert.equal(last.distinct_id, "user_1");
  assert.equal(last.properties.$process_person_profile, undefined);
});

test("identify made before consent is announced once consent is given", () => {
  const { client, sent, state } = setup({ consent: false });
  client.identify("user_1");
  state.consent = true;
  client.identify("user_1");
  assert.deepEqual(
    sent.map((s) => s.body.event),
    ["$identify"],
  );
});

test("reset and forget drop the stored id", () => {
  const { client, sent, data, state } = setup();
  client.identify("user_1");
  client.reset();
  client.capture("$pageview");
  assert.equal(sent.at(-1).body.distinct_id, "anon-2");
  client.forget();
  assert.equal(data.has(ANON_ID_KEY), false);
  state.consent = false;
  client.capture("$pageview");
  assert.equal(data.has(ANON_ID_KEY), false);
});

test("pageUrl drops query and fragment", () => {
  assert.equal(
    pageUrl({ origin: "https://www.example.test", pathname: "/jobs" }),
    "https://www.example.test/jobs",
  );
});

test("AI assistant referrals are tagged by host or utm_source", () => {
  assert.equal(aiReferrerSource("chatgpt.com"), "chatgpt");
  assert.equal(aiReferrerSource("chat.openai.com"), "chatgpt");
  assert.equal(aiReferrerSource("www.perplexity.ai"), "perplexity");
  assert.equal(aiReferrerSource("gemini.google.com"), "gemini");
  assert.equal(aiReferrerSource("claude.ai"), "claude");
  assert.equal(aiReferrerSource("copilot.microsoft.com"), "copilot");
  assert.equal(aiReferrerSource(null, "chatgpt.com"), "chatgpt");
  assert.equal(aiReferrerSource("www.google.com"), null);
  assert.equal(aiReferrerSource("notchatgpt.com"), null);
  assert.equal(aiReferrerSource(undefined, null), null);
});
