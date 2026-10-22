/**
 * PostHog product analytics, off unless NEXT_PUBLIC_POSTHOG_KEY is set and the visitor opted in
 * to analytics (hasAnalyticsConsent). Events carry ids, paths and feature names only, never
 * emails, names or resume text. See analytics-core.ts for the capture client.
 */
import { hasAnalyticsConsent } from "@/lib/consent";
import { aiReferrerSource, createAnalytics, pageUrl, type Properties } from "@/lib/analytics-core";

export type AnalyticsEvent = "onboarding_complete" | "checkout_start" | "acquisition_survey";

const client = createAnalytics({
  key: process.env.NEXT_PUBLIC_POSTHOG_KEY ?? "",
  host: process.env.NEXT_PUBLIC_POSTHOG_HOST || "https://us.i.posthog.com",
  hasConsent: () => typeof window !== "undefined" && hasAnalyticsConsent(),
  storage: () => {
    try {
      return window.localStorage;
    } catch {
      return null;
    }
  },
  // keepalive lets events fired right before a redirect (checkout) still arrive; text/plain
  // keeps it a simple CORS request with no preflight.
  send: (url, body) => {
    void fetch(url, {
      method: "POST",
      body,
      keepalive: true,
      headers: { "Content-Type": "text/plain;charset=UTF-8" },
    }).catch(() => {});
  },
  context: () => {
    const referrer = document.referrer ? new URL(document.referrer) : null;
    return {
      $current_url: pageUrl(window.location),
      $host: window.location.host,
      $pathname: window.location.pathname,
      $referrer: referrer ? pageUrl(referrer) : null,
      $referring_domain: referrer?.host ?? null,
      ai_source: aiReferrerSource(referrer?.host, new URLSearchParams(window.location.search).get("utm_source")),
      $screen_width: window.screen.width,
      $screen_height: window.screen.height,
      $browser_language: navigator.language,
      $raw_user_agent: navigator.userAgent,
    };
  },
});

export function analyticsConfigured(): boolean {
  return Boolean(process.env.NEXT_PUBLIC_POSTHOG_KEY);
}

export function track(event: AnalyticsEvent, properties?: Properties): void {
  client.capture(event, properties);
}

export function trackPageview(): void {
  client.capture("$pageview");
}

export const identify = client.identify;
export const resetIdentity = client.reset;
export const forgetAnalytics = client.forget;
