/** Canonical public origin; override per environment with NEXT_PUBLIC_SITE_URL. */
export const SITE_URL = (process.env.NEXT_PUBLIC_SITE_URL || "https://www.pathwiseprep.com").replace(/\/+$/, "");

export const SITE_NAME = "Pathwise Prep";

const INDEXABLE_HOSTS = new Set(["www.pathwiseprep.com", "pathwiseprep.com"]);

/** Only the production deployment on the public domain is indexed; previews and dev stay out of search. */
export function isIndexable(host: string | null | undefined): boolean {
  if (process.env.VERCEL_ENV !== "production" || !host) return false;
  return INDEXABLE_HOSTS.has(host.toLowerCase().replace(/:\d+$/, ""));
}

/** Anonymous pages worth indexing. Sign-in/up and the account-deletion page are excluded. */
export const SITEMAP_PATHS = [
  "/study-abroad",
  "/scholarships",
  "/feedback",
  "/privacy",
  "/terms",
] as const;

/** Crawlers that get the same allow/disallow rules as "*", listed explicitly so AI search and answer engines are opted in. */
export const AI_CRAWLERS = [
  "GPTBot",
  "OAI-SearchBot",
  "ChatGPT-User",
  "ClaudeBot",
  "Claude-User",
  "Claude-SearchBot",
  "PerplexityBot",
  "Google-Extended",
  "Applebot-Extended",
  "Bingbot",
] as const;
