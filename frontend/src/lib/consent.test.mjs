// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import {
  CONSENT_STORAGE_KEY,
  CONSENT_VERSION,
  clearConsent,
  getConsent,
  hasAnalyticsConsent,
  hasConsentChoice,
  onConsentChange,
  parseConsent,
  setConsent,
} from "./consent.ts";

function installWindow() {
  const data = new Map();
  const win = new EventTarget();
  win.localStorage = {
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
  globalThis.window = win;
  return win;
}

beforeEach(() => {
  delete globalThis.window;
});

test("no window (server render) means no consent", () => {
  assert.equal(getConsent(), null);
  assert.equal(hasAnalyticsConsent(), false);
  assert.equal(hasConsentChoice(), false);
  assert.doesNotThrow(() => onConsentChange(() => {})());
});

test("analytics is off until the visitor opts in", () => {
  installWindow();
  assert.equal(hasConsentChoice(), false);
  assert.equal(hasAnalyticsConsent(), false);

  setConsent({ analytics: false });
  assert.equal(hasConsentChoice(), true);
  assert.equal(hasAnalyticsConsent(), false);

  setConsent({ analytics: true });
  assert.equal(hasAnalyticsConsent(), true);

  clearConsent();
  assert.equal(hasConsentChoice(), false);
  assert.equal(hasAnalyticsConsent(), false);
});

test("listeners see local changes and stop after unsubscribe", () => {
  installWindow();
  const seen = [];
  const off = onConsentChange((c) => seen.push(c && c.analytics));
  setConsent({ analytics: true });
  clearConsent();
  off();
  setConsent({ analytics: false });
  assert.deepEqual(seen, [true, null]);
});

test("rejects malformed or outdated stored values", () => {
  assert.equal(parseConsent(null), null);
  assert.equal(parseConsent("not json"), null);
  assert.equal(parseConsent("[]"), null);
  assert.equal(parseConsent(JSON.stringify({ analytics: "yes", version: CONSENT_VERSION })), null);
  assert.equal(parseConsent(JSON.stringify({ analytics: true, version: CONSENT_VERSION + 1 })), null);
  assert.equal(parseConsent(JSON.stringify({ analytics: true, version: CONSENT_VERSION })).analytics, true);

  const win = installWindow();
  win.localStorage.setItem(CONSENT_STORAGE_KEY, JSON.stringify({ analytics: true, version: 0 }));
  assert.equal(hasAnalyticsConsent(), false);
});
