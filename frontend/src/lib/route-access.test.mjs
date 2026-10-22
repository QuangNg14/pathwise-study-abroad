// Run with: npm run test:unit (Node 22.6+ strips the TypeScript types).
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync } from "node:fs";
import { join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";
import { isProtectedPath, isPublicPath } from "./route-access.ts";

const appDir = fileURLToPath(new URL("../app", import.meta.url));

function pageRoutes(dir) {
  const routes = [];
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name);
    if (entry.isDirectory()) routes.push(...pageRoutes(full));
    else if (entry.name === "page.tsx") {
      const segments = relative(appDir, dir)
        .split(sep)
        .filter((s) => s && !(s.startsWith("(") && s.endsWith(")")))
        .map((s) => (s.startsWith("[") ? "x" : s));
      routes.push(`/${segments.join("/")}`);
    }
  }
  return routes;
}

test("every app page is classified as either public or protected", () => {
  const routes = pageRoutes(appDir);
  assert.ok(routes.length > 10);
  for (const route of routes) {
    const isPublic = isPublicPath(route);
    const isProtected = isProtectedPath(route);
    assert.ok(isPublic !== isProtected, `${route} must be exactly one of public/protected`);
  }
});

test("unknown and crawler paths do not require sign-in", () => {
  for (const path of ["/does-not-exist", "/robots.txt", "/sitemap.xml", "/opengraph-image", "/dashboards"]) {
    assert.equal(isProtectedPath(path), false, path);
  }
});

test("known sections are protected including nested and trailing-slash paths", () => {
  for (const path of ["/dashboard", "/dashboard/", "/research/abc", "/admin/users", "/api/x"]) {
    assert.equal(isProtectedPath(path), true, path);
  }
  for (const path of ["/", "/study-abroad/a", "/account/delete", "/sign-in/factor-one"]) {
    assert.equal(isPublicPath(path), true, path);
  }
});
