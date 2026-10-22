/**
 * Signed-in app sections. The proxy requires auth only for these, so unknown paths
 * render the 404 page instead of redirecting to sign-in. Add new authenticated
 * sections here (route-access.test.mjs fails when an app page is unclassified).
 */
export const PROTECTED_PREFIXES = [
  "/admin",
  "/dashboard",
  "/expert",
  "/learn",
  "/onboarding",
  "/practice",
  "/review",
  "/settings",
  "/journey",
  "/research",
  "/apply",
  "/admissions",
  "/mentor",
  "/parent",
  "/api",
  "/trpc",
] as const;

/** Anonymous pages; kept in sync with the backend's anonymous surface. */
export const PUBLIC_PREFIXES = [
  "/",
  "/sign-in",
  "/sign-up",
  "/pillars",
  "/privacy",
  "/terms",
  "/account/delete",
  "/feedback",
  "/study-abroad",
  "/scholarships",
] as const;

function matchesPrefix(pathname: string, prefix: string): boolean {
  if (prefix === "/") return pathname === "/";
  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function isProtectedPath(pathname: string): boolean {
  return PROTECTED_PREFIXES.some((p) => matchesPrefix(pathname, p));
}

export function isPublicPath(pathname: string): boolean {
  return PUBLIC_PREFIXES.some((p) => matchesPrefix(pathname, p));
}
