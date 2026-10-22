"use client";

import { Lock } from "lucide-react";
import Link from "next/link";
import { buttonVariants } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Locked state for paid course content: Pro or the AI@Work pass, which is not on sale yet. */
export function CourseLocked({
  title,
  body,
  className,
}: {
  title?: string;
  body?: string;
  className?: string;
}) {
  const { t } = useI18n();
  return (
    <div className={cn("rounded-md border bg-card px-6 py-8 text-center", className)}>
      <Lock className="mx-auto h-6 w-6 text-primary" aria-hidden />
      <h2 className="mt-3 text-base font-semibold text-foreground">
        {title ?? t("learn.course.lockedTitle")}
      </h2>
      <p className="mx-auto mt-1 max-w-md text-sm text-muted-foreground">
        {body ?? t("learn.course.lockedBody")}
      </p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-2">
        <Link href="/pricing" className={buttonVariants({ size: "sm" })}>
          {t("learn.course.viewPlans")}
        </Link>
        <Link href="/study-abroad" className={buttonVariants({ size: "sm", variant: "outline" })}>
          {t("learn.course.joinWaitlist")}
        </Link>
      </div>
    </div>
  );
}
