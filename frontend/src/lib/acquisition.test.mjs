// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  FIRST_TOUCH_KEY,
  buildFirstTouch,
  captureFirstTouch,
  clearFirstTouch,
  inferSource,
  readFirstTouch,
} from "./acquisition.ts";

function memoryStore() {
  const data = new Map();
  return {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
}

test("AI assistant referrers map to ai_assistant", () => {
  for (const host of [
    "chatgpt.com",
    "chat.openai.com",
    "perplexity.ai",
    "www.perplexity.ai",
    "gemini.google.com",
    "claude.ai",
    "copilot.microsoft.com",
  ]) {
    assert.equal(inferSource(null, host), "ai_assistant", host);
  }
});

test("other referrers map to their source", () => {
  const cases = {
    "www.google.com": "google",
    "google.com.vn": "google",
    "www.google.co.uk": "google",
    "news.ycombinator.com": "hackernews",
    "old.reddit.com": "reddit",
    "t.co": "x",
    "x.com": "x",
    "www.linkedin.com": "linkedin",
    "lnkd.in": "linkedin",
    "m.youtube.com": "youtube",
    "l.instagram.com": "instagram",
    "l.facebook.com": "facebook",
    "www.tiktok.com": "tiktok",
    "www.threads.net": "threads",
    "discord.com": "discord",
    "chat.zalo.me": "zalo",
  };
  for (const [host, source] of Object.entries(cases)) {
    assert.equal(inferSource(null, host), source, host);
  }
});

test("unknown or lookalike hosts stay unmapped", () => {
  assert.equal(inferSource(null, "example.com"), null);
  assert.equal(inferSource(null, "notchatgpt.com"), null);
  assert.equal(inferSource(null, "google.evil.com"), null);
  assert.equal(inferSource(null, null), null);
  assert.equal(inferSource("", ""), null);
});

test("utm_source wins over the referrer, including ChatGPT's host-style value", () => {
  assert.equal(inferSource("chatgpt.com", "www.google.com"), "ai_assistant");
  assert.equal(inferSource("Newsletter", "example.com"), "newsletter");
  assert.equal(inferSource("hn", null), "hackernews");
  assert.equal(inferSource("partner-site", "www.reddit.com"), "reddit");
});

test("buildFirstTouch keeps utm params, external referrer host and path only", () => {
  const touch = buildFirstTouch(
    "https://www.pathwiseprep.com/pricing?utm_source=chatgpt.com&utm_medium=referral&utm_campaign=fall&email=a@b.c",
    "https://chatgpt.com/c/abc123?secret=1"
  );
  assert.deepEqual(touch, {
    utm_source: "chatgpt.com",
    utm_medium: "referral",
    utm_campaign: "fall",
    referrer_host: "chatgpt.com",
    landing_path: "/pricing",
    inferred_source: "ai_assistant",
  });
});

test("same-site, non-http and malformed referrers are dropped", () => {
  const href = "https://www.pathwiseprep.com/";
  assert.equal(buildFirstTouch(href, "https://www.pathwiseprep.com/blog").referrer_host, null);
  assert.equal(buildFirstTouch(href, "android-app://com.google.android.gm").referrer_host, null);
  assert.equal(buildFirstTouch(href, "not a url").referrer_host, null);
  assert.equal(buildFirstTouch(href, "http://[::1]:3000/").referrer_host, null);
  assert.equal(buildFirstTouch(href, "").inferred_source, null);
});

test("first touch is captured once and cleared after submission", () => {
  const store = memoryStore();
  captureFirstTouch(store, "https://www.pathwiseprep.com/?utm_source=reddit", "");
  captureFirstTouch(store, "https://www.pathwiseprep.com/jobs", "https://www.google.com/");
  assert.equal(readFirstTouch(store).utm_source, "reddit");
  assert.equal(readFirstTouch(store).inferred_source, "reddit");
  assert.equal(readFirstTouch(store).landing_path, "/");
  clearFirstTouch(store);
  assert.equal(store.getItem(FIRST_TOUCH_KEY), null);
  assert.deepEqual(readFirstTouch(store), {});
  assert.equal(captureFirstTouch(null, "https://x.test/", ""), undefined);
});

test("corrupt stored values are ignored", () => {
  const store = memoryStore();
  store.setItem(FIRST_TOUCH_KEY, "{not json");
  assert.deepEqual(readFirstTouch(store), {});
  store.setItem(FIRST_TOUCH_KEY, JSON.stringify({ utm_source: 5, inferred_source: "myspace" }));
  assert.equal(readFirstTouch(store).utm_source, null);
  assert.equal(readFirstTouch(store).inferred_source, null);
});
