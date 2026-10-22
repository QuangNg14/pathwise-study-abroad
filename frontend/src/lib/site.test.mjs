// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test, afterEach } from "node:test";
import assert from "node:assert/strict";
import { AI_CRAWLERS, SITEMAP_PATHS, isIndexable } from "./site.ts";
import { isProtectedPath, isPublicPath } from "./route-access.ts";

const originalEnv = process.env.VERCEL_ENV;
afterEach(() => {
  if (originalEnv === undefined) delete process.env.VERCEL_ENV;
  else process.env.VERCEL_ENV = originalEnv;
});

test("only production on the public domain is indexable", () => {
  process.env.VERCEL_ENV = "production";
  assert.equal(isIndexable("www.pathwiseprep.com"), true);
  assert.equal(isIndexable("PathwisePrep.com"), true);
  assert.equal(isIndexable("dev.pathwiseprep.com"), false);
  assert.equal(isIndexable("resumes-ai-project.vercel.app"), false);
  assert.equal(isIndexable(null), false);

  process.env.VERCEL_ENV = "preview";
  assert.equal(isIndexable("www.pathwiseprep.com"), false);
});

test("sitemap lists only public, unprotected pages", () => {
  for (const path of SITEMAP_PATHS) {
    assert.equal(isPublicPath(path), true, path);
    assert.equal(isProtectedPath(path), false, path);
  }
});

test("public SEO pages are public and AI search crawlers are opted in", () => {
  for (const path of ["/study-abroad", "/scholarships", "/privacy"]) {
    assert.equal(isPublicPath(path), true, path);
    assert.equal(isProtectedPath(path), false, path);
  }
  for (const bot of ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "PerplexityBot", "Google-Extended", "Bingbot"]) {
    assert.ok(AI_CRAWLERS.includes(bot), bot);
  }
});
