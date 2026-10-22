// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { DRAFTS_KEY_PREFIX, clearDrafts, loadDrafts, saveDrafts } from "./interview-drafts.ts";

function memoryStorage() {
  const data = new Map();
  return {
    data,
    getItem: (k) => (data.has(k) ? data.get(k) : null),
    setItem: (k, v) => data.set(k, String(v)),
    removeItem: (k) => data.delete(k),
  };
}

test("drafts round-trip per session", () => {
  const storage = memoryStorage();
  saveDrafts("s1", { clarify: "n up to 1e5", code: "def solve(): pass" }, storage);
  saveDrafts("s2", { clarify: "other" }, storage);
  assert.deepEqual(loadDrafts("s1", storage), { clarify: "n up to 1e5", code: "def solve(): pass" });
  assert.deepEqual(loadDrafts("s2", storage), { clarify: "other" });
  clearDrafts("s1", storage);
  assert.deepEqual(loadDrafts("s1", storage), {});
  assert.deepEqual(loadDrafts("s2", storage), { clarify: "other" });
});

test("missing, corrupt or non-object entries load as empty", () => {
  const storage = memoryStorage();
  assert.deepEqual(loadDrafts("none", storage), {});
  storage.setItem(DRAFTS_KEY_PREFIX + "bad", "{not json");
  assert.deepEqual(loadDrafts("bad", storage), {});
  storage.setItem(DRAFTS_KEY_PREFIX + "arr", "[1,2]");
  assert.deepEqual(loadDrafts("arr", storage), {});
  storage.setItem(DRAFTS_KEY_PREFIX + "mixed", JSON.stringify({ clarify: "ok", code: 7 }));
  assert.deepEqual(loadDrafts("mixed", storage), { clarify: "ok" });
});

test("storage failures and no storage are ignored", () => {
  const throwing = {
    getItem: () => {
      throw new Error("denied");
    },
    setItem: () => {
      throw new Error("quota");
    },
    removeItem: () => {
      throw new Error("denied");
    },
  };
  assert.doesNotThrow(() => saveDrafts("s", { clarify: "x" }, throwing));
  assert.doesNotThrow(() => clearDrafts("s", throwing));
  assert.deepEqual(loadDrafts("s", throwing), {});
  assert.deepEqual(loadDrafts("s", null), {});
});
