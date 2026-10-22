import * as Sentry from "@sentry/nextjs";
import { sentryOptions } from "@/lib/sentry";

const options = sentryOptions(process.env.NEXT_PUBLIC_SENTRY_DSN);
// Errors only, no session replay: replay records the page and would need cookie consent.
if (options) Sentry.init(options);

export const onRouterTransitionStart = Sentry.captureRouterTransitionStart;
