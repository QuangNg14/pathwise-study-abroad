"use client";

import { useEffect } from "react";
import * as Sentry from "@sentry/nextjs";
import Link from "next/link";
import { Button, buttonVariants } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";

export default function Error({
  error,
  unstable_retry,
}: {
  error: Error & { digest?: string };
  unstable_retry: () => void;
}) {
  const { t } = useI18n();
  useEffect(() => {
    Sentry.captureException(error);
  }, [error]);

  return (
    <main className="flex min-h-[60vh] flex-1 items-center justify-center bg-background px-6">
      <div role="alert" className="max-w-md text-center">
        <h1 className="text-2xl font-bold tracking-tight">{t("shell.error.title")}</h1>
        <p className="mt-3 text-sm text-muted-foreground">
          {t("shell.error.body")}
        </p>
        {error.digest && (
          <p className="mt-2 text-xs text-muted-foreground">{t("shell.error.reference", { id: error.digest })}</p>
        )}
        <div className="mt-6 flex justify-center gap-3">
          <Button onClick={() => unstable_retry()}>{t("shell.error.retry")}</Button>
          <Link href="/dashboard" className={buttonVariants({ variant: "outline" })}>
            {t("nav.dashboard")}
          </Link>
        </div>
      </div>
    </main>
  );
}
