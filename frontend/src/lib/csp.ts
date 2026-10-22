/**
 * Content-Security-Policy, shipped as Report-Only first. Violations go to the API's
 * POST /csp-report; tighten (drop 'unsafe-*', switch to enforcing) once reports are clean.
 */

const CLERK = ["https://clerk.pathwiseprep.com", "https://*.clerk.accounts.dev", "https://img.clerk.com"];
const TURNSTILE = "https://challenges.cloudflare.com";
// @monaco-editor/react loads the editor from jsDelivr by default.
const MONACO_CDN = "https://cdn.jsdelivr.net";
const VERCEL_LIVE = "https://vercel.live";
const FILE_HOSTS = ["https://*.r2.cloudflarestorage.com", "https://*.r2.dev", "https://*.blob.core.windows.net"];

function origin(url: string | undefined): string | null {
  if (!url) return null;
  try {
    return new URL(url).origin;
  } catch {
    return null;
  }
}

export function buildCsp(apiUrl: string | undefined): string {
  const api = origin(apiUrl);
  const apiSources = api ? [api] : [];
  const directives: Record<string, string[]> = {
    "default-src": ["'self'"],
    "base-uri": ["'self'"],
    "object-src": ["'none'"],
    "frame-ancestors": ["'none'"],
    "form-action": ["'self'", ...CLERK],
    // Next.js inline bootstrap scripts need 'unsafe-inline' until nonces are wired.
    "script-src": ["'self'", "'unsafe-inline'", "'unsafe-eval'", ...CLERK, TURNSTILE, MONACO_CDN, VERCEL_LIVE],
    "style-src": ["'self'", "'unsafe-inline'", MONACO_CDN],
    "img-src": ["'self'", "data:", "blob:", "https:"],
    "font-src": ["'self'", "data:", MONACO_CDN],
    "connect-src": [
      "'self'",
      ...apiSources,
      ...CLERK,
      "https://clerk-telemetry.com",
      // Sentry error ingest (NEXT_PUBLIC_SENTRY_DSN).
      "https://*.ingest.sentry.io",
      "https://*.ingest.us.sentry.io",
      "https://*.ingest.de.sentry.io",
      ...FILE_HOSTS,
      MONACO_CDN,
      VERCEL_LIVE,
      "wss://ws-us3.pusher.com",
    ],
    "frame-src": ["'self'", "blob:", ...CLERK, TURNSTILE, VERCEL_LIVE, ...FILE_HOSTS],
    "worker-src": ["'self'", "blob:", MONACO_CDN],
    "media-src": ["'self'", "blob:", "data:"],
    "manifest-src": ["'self'"],
  };
  if (api) directives["report-uri"] = [`${api}/csp-report`];
  return Object.entries(directives)
    .map(([name, values]) => `${name} ${values.join(" ")}`)
    .join("; ");
}
