export type Locale = "en" | "vi";

export const LOCALES: readonly Locale[] = ["en", "vi"];

/** Cookie is the source of truth so server components render the chosen language. */
export const LOCALE_COOKIE = "pw-locale";
export const LOCALE_COOKIE_MAX_AGE = 60 * 60 * 24 * 365;

/** Pre-cookie storage key; migrated into the cookie on first client load. */
export const LEGACY_LOCALE_KEY = "hr-locale";

export function isLocale(value: unknown): value is Locale {
  return value === "en" || value === "vi";
}

/** Browser locale for code outside React such as API helpers: the cookie, else the server-rendered <html lang>; "en" on the server. */
export function cookieLocale(): Locale {
  if (typeof document === "undefined") return "en";
  const value = document.cookie.match(new RegExp(`(?:^|;\\s*)${LOCALE_COOKIE}=([^;]*)`))?.[1];
  if (isLocale(value)) return value;
  const lang = document.documentElement.lang;
  return isLocale(lang) ? lang : "en";
}

/** "vi" only when Vietnamese is the highest-weighted language in Accept-Language. */
export function localeFromAcceptLanguage(header: string | null | undefined): Locale {
  if (!header) return "en";
  let best: { lang: string; q: number } | null = null;
  for (const part of header.split(",")) {
    const [tag, ...params] = part.trim().split(";");
    if (!tag) continue;
    const qParam = params.map((p) => p.trim()).find((p) => p.startsWith("q="));
    const q = qParam ? Number(qParam.slice(2)) : 1;
    if (!Number.isFinite(q) || q <= 0) continue;
    if (!best || q > best.q) best = { lang: tag.toLowerCase(), q };
  }
  return best && (best.lang === "vi" || best.lang.startsWith("vi-")) ? "vi" : "en";
}
