"use client";

import { useEffect, useSyncExternalStore } from "react";
import * as Sentry from "@sentry/nextjs";
import { isLocale, LOCALE_COOKIE, type Locale } from "@/lib/i18n-config";
import { translate } from "@/lib/i18n-dict";
import "./globals.css";

// No I18nProvider here, so the locale comes from the cookie, else the browser language like the
// server's Accept-Language fallback; the server snapshot keeps hydration stable.
function readCookieLocale(): Locale {
  const value = document.cookie.match(new RegExp(`(?:^|;\\s*)${LOCALE_COOKIE}=([^;]*)`))?.[1];
  if (isLocale(value)) return value;
  return navigator.language?.toLowerCase().startsWith("vi") ? "vi" : "en";
}

const subscribeNoop = () => () => {};

// Replaces the root layout when it fails, so it renders its own html/body and no providers.
export default function GlobalError({
  error,
  unstable_retry,
}: {
  error: Error & { digest?: string };
  unstable_retry: () => void;
}) {
  const locale = useSyncExternalStore<Locale>(subscribeNoop, readCookieLocale, () => "en");

  useEffect(() => {
    Sentry.captureException(error);
  }, [error]);

  return (
    <html lang={locale}>
      <body className="flex min-h-screen items-center justify-center bg-background px-6 text-foreground antialiased">
        <title>{`${translate(locale, "shell.error.title")} | Pathwise Prep`}</title>
        <div role="alert" className="max-w-md text-center">
          <h1 className="text-2xl font-bold tracking-tight">{translate(locale, "shell.error.title")}</h1>
          <p className="mt-3 text-sm text-muted-foreground">
            {translate(locale, "shell.error.globalBody")}
          </p>
          {error.digest && (
            <p className="mt-2 text-xs text-muted-foreground">
              {translate(locale, "shell.error.reference", { id: error.digest })}
            </p>
          )}
          <div className="mt-6 flex justify-center gap-3">
            <button
              type="button"
              onClick={() => unstable_retry()}
              className="inline-flex h-9 items-center rounded-md bg-primary px-4 text-sm font-medium text-primary-foreground hover:bg-primary/90"
            >
              {translate(locale, "shell.error.retry")}
            </button>
            {/* Plain anchor: a full reload is the safest recovery when the root layout failed. */}
            {/* eslint-disable-next-line @next/next/no-html-link-for-pages */}
            <a href="/" className="inline-flex h-9 items-center rounded-md border px-4 text-sm font-medium">
              {translate(locale, "shell.error.home")}
            </a>
          </div>
        </div>
      </body>
    </html>
  );
}
