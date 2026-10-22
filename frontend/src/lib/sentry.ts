import type * as Sentry from "@sentry/nextjs";
import { scrubEvent } from "./sentry-scrub";

/** Shared Sentry options; returns null (Sentry stays off) when no DSN is configured. */
export function sentryOptions(dsn: string | undefined): Parameters<typeof Sentry.init>[0] | null {
  if (!dsn) return null;
  const rate = Number(process.env.NEXT_PUBLIC_SENTRY_TRACES_SAMPLE_RATE ?? "0");
  return {
    dsn,
    environment: process.env.NEXT_PUBLIC_VERCEL_ENV || process.env.VERCEL_ENV || process.env.NODE_ENV,
    tracesSampleRate: Number.isFinite(rate) ? rate : 0,
    // No user info, cookies, HTTP bodies, DB query data or local variables; scrubEvent filters the rest.
    dataCollection: {
      userInfo: false,
      cookies: false,
      httpBodies: [],
      databaseQueryData: false,
      stackFrameVariables: false,
      genAI: { inputs: false, outputs: false },
    },
    beforeSend: scrubEvent,
    beforeSendTransaction: scrubEvent,
  };
}
