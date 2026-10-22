import * as Sentry from "@sentry/nextjs";
import { sentryOptions } from "@/lib/sentry";

export async function register() {
  const options = sentryOptions(process.env.NEXT_PUBLIC_SENTRY_DSN);
  if (options && (process.env.NEXT_RUNTIME === "nodejs" || process.env.NEXT_RUNTIME === "edge")) {
    Sentry.init(options);
  }
}

export const onRequestError = Sentry.captureRequestError;
