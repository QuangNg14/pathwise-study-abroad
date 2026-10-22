"use client";

import Link from "next/link";
import { useAuth } from "@clerk/nextjs";
import { ArrowLeft } from "lucide-react";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/**
 * Top-left way back to the dashboard for pages outside the AppSidebar shell. ``publicPage``
 * is for routes reachable while signed out: visitors without a session go back home instead.
 */
export function BackToDashboard({
  publicPage = false,
  className,
}: {
  publicPage?: boolean;
  className?: string;
}) {
  const { t } = useI18n();
  const { isSignedIn } = useAuth();
  const toHome = publicPage && !isSignedIn;

  return (
    <Link
      href={toHome ? "/" : "/dashboard"}
      className={cn(
        "inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground",
        className,
      )}
    >
      <ArrowLeft className="h-[1.1em] w-[1.1em] shrink-0" aria-hidden />
      {t(toHome ? "nav.backToHome" : "nav.backToDashboard")}
    </Link>
  );
}
