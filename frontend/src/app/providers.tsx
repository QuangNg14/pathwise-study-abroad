"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useEffect, useState, type ReactNode } from "react";
import { I18nProvider, type Locale } from "@/lib/i18n";
import { CREDITS_CHANGED_EVENT } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { AiConsentProvider } from "@/components/consent/AiConsent";
import { SignupConsentProvider } from "@/components/consent/SignupConsent";
import { AgeGateProvider } from "@/components/journey/AgeGate";
import { AnalyticsProvider } from "@/components/analytics/AnalyticsProvider";
import { FirstTouchCapture } from "@/components/analytics/FirstTouchCapture";
import { CookieConsentBanner } from "@/components/consent/CookieConsent";

export function Providers({ children, initialLocale }: { children: ReactNode; initialLocale: Locale }) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: {
            staleTime: 30_000,
            retry: 1,
            refetchOnWindowFocus: false,
          },
        },
      })
  );

  useEffect(() => {
    const refresh = () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.billing.balance });
      queryClient.invalidateQueries({ queryKey: queryKeys.profile.current });
    };
    window.addEventListener(CREDITS_CHANGED_EVENT, refresh);
    return () => window.removeEventListener(CREDITS_CHANGED_EVENT, refresh);
  }, [queryClient]);

  return (
    <QueryClientProvider client={queryClient}>
      <I18nProvider initialLocale={initialLocale}>
        <AiConsentProvider>
          <SignupConsentProvider>
            <AgeGateProvider>{children}</AgeGateProvider>
          </SignupConsentProvider>
          <CookieConsentBanner />
        </AiConsentProvider>
        <AnalyticsProvider />
        <FirstTouchCapture />
      </I18nProvider>
    </QueryClientProvider>
  );
}
