"use client";

import { useAuth } from "@clerk/nextjs";
import { usePathname } from "next/navigation";
import { useEffect, useRef } from "react";
import { onConsentChange } from "@/lib/consent";
import {
  analyticsConfigured,
  forgetAnalytics,
  identify,
  resetIdentity,
  trackPageview,
} from "@/lib/analytics";

/** Sends pageviews and keeps the analytics identity in sync with Clerk and cookie consent. */
export function AnalyticsProvider() {
  const pathname = usePathname();
  const { isLoaded, userId } = useAuth();
  const lastUser = useRef<string | null>(null);

  useEffect(() => {
    if (!analyticsConfigured()) return;
    return onConsentChange((choice) => {
      if (choice?.analytics) {
        if (lastUser.current) identify(lastUser.current);
        trackPageview();
      } else {
        forgetAnalytics();
      }
    });
  }, []);

  useEffect(() => {
    if (!analyticsConfigured() || !isLoaded) return;
    if (userId) {
      identify(userId);
    } else if (lastUser.current) {
      resetIdentity();
    }
    lastUser.current = userId ?? null;
  }, [isLoaded, userId]);

  useEffect(() => {
    if (analyticsConfigured()) trackPageview();
  }, [pathname]);

  return null;
}
