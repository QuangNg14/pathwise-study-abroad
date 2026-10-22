/**
 * "How did you hear about us?" survey options and first-visit attribution.
 *
 * Kept free of runtime imports so it can be unit tested with `node --test`. The first-touch
 * record (utm_*, referrer host, landing path) stays in localStorage until the signed-in user
 * answers or skips the survey, then travels with that submission to our own API only.
 */

export const ACQUISITION_SOURCES = [
  "google",
  "friend",
  "newsletter",
  "hackernews",
  "reddit",
  "x",
  "linkedin",
  "youtube",
  "instagram",
  "facebook",
  "tiktok",
  "threads",
  "discord",
  "zalo",
  "university",
  "billboard",
  "podcast",
  "ai_assistant",
  "other",
] as const;

export type AcquisitionSource = (typeof ACQUISITION_SOURCES)[number];

export const OTHER_TEXT_MAX = 200;
export const FIRST_TOUCH_KEY = "pw-first-touch";

export type FirstTouch = {
  utm_source: string | null;
  utm_medium: string | null;
  utm_campaign: string | null;
  referrer_host: string | null;
  landing_path: string | null;
  inferred_source: AcquisitionSource | null;
};

// Matched against the referrer host and its parent domains.
const HOST_SOURCES: Record<string, AcquisitionSource> = {
  "chatgpt.com": "ai_assistant",
  "chat.openai.com": "ai_assistant",
  "perplexity.ai": "ai_assistant",
  "gemini.google.com": "ai_assistant",
  "claude.ai": "ai_assistant",
  "copilot.microsoft.com": "ai_assistant",
  "news.ycombinator.com": "hackernews",
  "reddit.com": "reddit",
  "x.com": "x",
  "twitter.com": "x",
  "t.co": "x",
  "linkedin.com": "linkedin",
  "lnkd.in": "linkedin",
  "youtube.com": "youtube",
  "youtu.be": "youtube",
  "instagram.com": "instagram",
  "facebook.com": "facebook",
  "fb.com": "facebook",
  "tiktok.com": "tiktok",
  "threads.net": "threads",
  "threads.com": "threads",
  "discord.com": "discord",
  "discord.gg": "discord",
  "zalo.me": "zalo",
};

// utm_source values seen in the wild; host-like values fall through to HOST_SOURCES.
const UTM_SOURCES: Record<string, AcquisitionSource> = {
  chatgpt: "ai_assistant",
  openai: "ai_assistant",
  perplexity: "ai_assistant",
  gemini: "ai_assistant",
  claude: "ai_assistant",
  copilot: "ai_assistant",
  google: "google",
  hackernews: "hackernews",
  hn: "hackernews",
  reddit: "reddit",
  x: "x",
  twitter: "x",
  linkedin: "linkedin",
  youtube: "youtube",
  instagram: "instagram",
  ig: "instagram",
  facebook: "facebook",
  fb: "facebook",
  tiktok: "tiktok",
  threads: "threads",
  discord: "discord",
  zalo: "zalo",
  newsletter: "newsletter",
  email: "newsletter",
  podcast: "podcast",
};

function hostSource(host: string): AcquisitionSource | null {
  const labels = host.toLowerCase().replace(/\.$/, "").split(".");
  for (let i = 0; i < labels.length - 1; i++) {
    const hit = HOST_SOURCES[labels.slice(i).join(".")];
    if (hit) return hit;
  }
  // google.com, www.google.com.vn, google.co.uk (gemini.google.com is matched above).
  if (/(^|\.)google\.(com|co)(\.[a-z]{2})?$|(^|\.)google\.[a-z]{2}$/.test(host.toLowerCase())) {
    return "google";
  }
  return null;
}

/** Best-effort source from utm_source first, then the referrer host; null when unknown. */
export function inferSource(
  utmSource: string | null | undefined,
  referrerHost: string | null | undefined
): AcquisitionSource | null {
  const utm = utmSource?.trim().toLowerCase();
  if (utm) {
    const hit = UTM_SOURCES[utm] ?? hostSource(utm);
    if (hit) return hit;
  }
  return referrerHost ? hostSource(referrerHost) : null;
}

function clip(value: string | null | undefined, max: number): string | null {
  const clean = value?.trim();
  return clean ? clean.slice(0, max) : null;
}

/** Builds the first-touch record from the landing URL and document.referrer. */
export function buildFirstTouch(href: string, referrer: string): FirstTouch {
  const url = new URL(href);
  let referrerHost: string | null = null;
  try {
    const ref = referrer ? new URL(referrer) : null;
    if (ref && /^https?:$/.test(ref.protocol) && ref.hostname !== url.hostname) {
      const host = ref.hostname.toLowerCase();
      // Same shape the API accepts; IPv6 literals and odd hosts are dropped.
      referrerHost = /^[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?$/.test(host) ? host : null;
    }
  } catch {
    referrerHost = null;
  }
  const params = url.searchParams;
  const utmSource = clip(params.get("utm_source"), 100);
  return {
    utm_source: utmSource,
    utm_medium: clip(params.get("utm_medium"), 100),
    utm_campaign: clip(params.get("utm_campaign"), 100),
    referrer_host: clip(referrerHost, 255),
    landing_path: clip(url.pathname, 500),
    inferred_source: inferSource(utmSource, referrerHost),
  };
}

type Store = Pick<Storage, "getItem" | "setItem" | "removeItem">;

/** Stores the first touch once; later visits never overwrite it. */
export function captureFirstTouch(store: Store | null, href: string, referrer: string): void {
  if (!store || store.getItem(FIRST_TOUCH_KEY)) return;
  store.setItem(FIRST_TOUCH_KEY, JSON.stringify(buildFirstTouch(href, referrer)));
}

export function readFirstTouch(store: Store | null): Partial<FirstTouch> {
  try {
    const value: unknown = JSON.parse(store?.getItem(FIRST_TOUCH_KEY) ?? "null");
    if (!value || typeof value !== "object") return {};
    const v = value as Record<string, unknown>;
    const str = (k: keyof FirstTouch) => (typeof v[k] === "string" ? (v[k] as string) : null);
    const inferred = str("inferred_source");
    return {
      utm_source: str("utm_source"),
      utm_medium: str("utm_medium"),
      utm_campaign: str("utm_campaign"),
      referrer_host: str("referrer_host"),
      landing_path: str("landing_path"),
      inferred_source: ACQUISITION_SOURCES.includes(inferred as AcquisitionSource)
        ? (inferred as AcquisitionSource)
        : null,
    };
  } catch {
    return {};
  }
}

export function clearFirstTouch(store: Store | null): void {
  store?.removeItem(FIRST_TOUCH_KEY);
}
