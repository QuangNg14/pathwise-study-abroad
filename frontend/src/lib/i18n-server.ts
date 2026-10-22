import "server-only";
import { cache } from "react";
import { cookies, headers } from "next/headers";
import { isLocale, localeFromAcceptLanguage, LOCALE_COOKIE, type Locale } from "./i18n-config";
import { translate, type TranslateKey, type TranslateVars } from "./i18n-dict";
import { LANDING_COPY, type LandingCopy } from "./i18n-landing";

/** Request locale: the pw-locale cookie, else Accept-Language. Cached per request. */
export const getLocale = cache(async (): Promise<Locale> => {
  const fromCookie = (await cookies()).get(LOCALE_COOKIE)?.value;
  if (isLocale(fromCookie)) return fromCookie;
  return localeFromAcceptLanguage((await headers()).get("accept-language"));
});

export async function getDictionary() {
  const locale = await getLocale();
  return {
    locale,
    t: (key: TranslateKey, vars?: TranslateVars) => translate(locale, key, vars),
  };
}

export async function getLandingCopy(): Promise<{ locale: Locale; copy: LandingCopy }> {
  const locale = await getLocale();
  return { locale, copy: LANDING_COPY[locale] };
}
