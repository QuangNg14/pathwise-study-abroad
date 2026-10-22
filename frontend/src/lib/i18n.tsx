"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useSyncExternalStore,
  type ReactNode,
} from "react";
import { useRouter } from "next/navigation";
import {
  isLocale,
  LEGACY_LOCALE_KEY,
  LOCALE_COOKIE,
  LOCALE_COOKIE_MAX_AGE,
  type Locale,
} from "./i18n-config";
import { translate, type TranslateKey, type TranslateVars } from "./i18n-dict";

export type { Locale } from "./i18n-config";
export type { DictKey } from "./i18n-dict";

interface I18nCtx {
  locale: Locale;
  setLocale: (l: Locale) => void;
  t: (key: TranslateKey, vars?: TranslateVars) => string;
}

const I18nContext = createContext<I18nCtx>({
  locale: "en",
  setLocale: () => undefined,
  t: (k, vars) => translate("en", k, vars),
});

// The cookie is shared with the server, so it is read through useSyncExternalStore: the
// server snapshot (the locale the server rendered with) keeps hydration stable, and a
// same-tab toggle notifies every subscriber without a setState-in-effect.
const localeListeners = new Set<() => void>();

// Covers browsers that block cookie writes so the toggle still works for the session.
let memoryLocale: Locale | null = null;

function subscribeLocale(cb: () => void) {
  localeListeners.add(cb);
  return () => {
    localeListeners.delete(cb);
  };
}

function readCookieLocale(): Locale | null {
  const match = document.cookie.match(new RegExp(`(?:^|;\\s*)${LOCALE_COOKIE}=([^;]*)`));
  const value = match?.[1];
  return isLocale(value) ? value : null;
}

function writeCookieLocale(l: Locale) {
  document.cookie = `${LOCALE_COOKIE}=${l}; Path=/; Max-Age=${LOCALE_COOKIE_MAX_AGE}; SameSite=Lax`;
}

export function I18nProvider({
  children,
  initialLocale = "en",
}: {
  children: ReactNode;
  initialLocale?: Locale;
}) {
  const router = useRouter();
  const locale = useSyncExternalStore(
    subscribeLocale,
    () => memoryLocale ?? readCookieLocale() ?? initialLocale,
    () => initialLocale,
  );

  const setLocale = useCallback(
    (l: Locale) => {
      memoryLocale = l;
      writeCookieLocale(l);
      localeListeners.forEach((cb) => cb());
      router.refresh();
    },
    [router],
  );

  // One-time migration from the pre-cookie localStorage key.
  useEffect(() => {
    if (readCookieLocale()) return;
    let legacy: string | null = null;
    try {
      legacy = localStorage.getItem(LEGACY_LOCALE_KEY);
      localStorage.removeItem(LEGACY_LOCALE_KEY);
    } catch {
      // storage unavailable; nothing to migrate
    }
    if (!isLocale(legacy)) return;
    if (legacy === initialLocale) writeCookieLocale(legacy);
    else setLocale(legacy);
  }, [initialLocale, setLocale]);

  const value = useMemo<I18nCtx>(
    () => ({ locale, setLocale, t: (key, vars) => translate(locale, key, vars) }),
    [locale, setLocale],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);
