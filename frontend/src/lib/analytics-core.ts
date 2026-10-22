/**
 * Minimal PostHog capture client with no SDK, no third-party script and no cookies.
 *
 * Kept free of runtime imports so it can be unit tested with `node --test`; analytics.ts wires
 * it to the env key and the cookie-consent helper. Nothing is sent or stored until
 * `hasConsent()` is true. The anonymous id lives in localStorage only after consent and is
 * removed by `forget()`.
 */

export type Properties = Record<string, string | number | boolean | null | undefined>;

export type AnalyticsDeps = {
  key: string;
  host: string;
  hasConsent: () => boolean;
  storage: () => Pick<Storage, "getItem" | "setItem" | "removeItem"> | null;
  send: (url: string, body: string) => void;
  context?: () => Properties;
  newId?: () => string;
};

export const ANON_ID_KEY = "pw-analytics-id";

export function createAnalytics(deps: AnalyticsDeps) {
  let userId: string | null = null;
  let announced: string | null = null;
  const newId = deps.newId ?? (() => crypto.randomUUID());
  const endpoint = `${deps.host.replace(/\/+$/, "")}/i/v0/e/`;

  function enabled(): boolean {
    return deps.key !== "" && deps.hasConsent();
  }

  function anonymousId(): string {
    const store = deps.storage();
    let id = store?.getItem(ANON_ID_KEY) ?? null;
    if (!id) {
      id = newId();
      store?.setItem(ANON_ID_KEY, id);
    }
    return id;
  }

  function post(event: string, distinctId: string, properties: Properties): void {
    const body = {
      api_key: deps.key,
      event,
      distinct_id: distinctId,
      timestamp: new Date().toISOString(),
      properties: { $lib: "pathwise-web", ...deps.context?.(), ...properties },
    };
    deps.send(endpoint, JSON.stringify(body));
  }

  return {
    enabled,

    capture(event: string, properties: Properties = {}): void {
      if (!enabled()) return;
      if (userId) {
        post(event, userId, properties);
      } else {
        // Anonymous visitors do not get a person profile.
        post(event, anonymousId(), { ...properties, $process_person_profile: false });
      }
    },

    /** Links later events (and the anonymous history) to the signed-in Clerk user id. */
    identify(id: string): void {
      userId = id;
      if (!enabled() || announced === id) return;
      announced = id;
      post("$identify", id, { $anon_distinct_id: anonymousId() });
    },

    /** Sign-out: later events are anonymous again under a fresh id. */
    reset(): void {
      userId = null;
      announced = null;
      deps.storage()?.removeItem(ANON_ID_KEY);
    },

    /** Consent withdrawn: drop the stored id; capture already stops via hasConsent(). */
    forget(): void {
      announced = null;
      deps.storage()?.removeItem(ANON_ID_KEY);
    },
  };
}

/** Strips query strings and fragments, which can carry tokens or search text. */
export function pageUrl(location: { origin: string; pathname: string }): string {
  return `${location.origin}${location.pathname}`;
}

const AI_REFERRERS: [RegExp, string][] = [
  [/(^|\.)chatgpt\.com$|(^|\.)chat\.openai\.com$/, "chatgpt"],
  [/(^|\.)perplexity\.ai$/, "perplexity"],
  [/(^|\.)gemini\.google\.com$|(^|\.)bard\.google\.com$/, "gemini"],
  [/(^|\.)claude\.ai$/, "claude"],
  [/(^|\.)copilot\.microsoft\.com$/, "copilot"],
];

/** Names the AI assistant a visit came from, by referrer host or the utm_source some assistants append. */
export function aiReferrerSource(referrerHost: string | null | undefined, utmSource?: string | null): string | null {
  for (const candidate of [referrerHost, utmSource]) {
    const host = candidate?.toLowerCase().trim();
    if (!host) continue;
    const match = AI_REFERRERS.find(([pattern]) => pattern.test(host));
    if (match) return match[1];
  }
  return null;
}
