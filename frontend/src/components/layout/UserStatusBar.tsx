"use client";

import { useQuery } from "@tanstack/react-query";
import { UserButton, useAuth } from "@clerk/nextjs";
import { Crown, Wand, CreditCard, Loader2, Settings } from "lucide-react";
import Link from "next/link";
import { billingApi, profileApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n";

export function UserStatusBar() {
  const { t } = useI18n();
  const { isSignedIn } = useAuth();
  // Dev mode bypasses Clerk, so local runs still load account data.
  const enabled = !!isSignedIn || process.env.NODE_ENV === "development";
  const { data: profile, isLoading } = useQuery({
    queryKey: queryKeys.profile.current,
    queryFn: profileApi.get,
    staleTime: 5 * 60_000,
    enabled,
  });
  const { data: balance } = useQuery({
    queryKey: ["billing", "balance"] as const,
    queryFn: billingApi.getBalance,
    staleTime: 60_000,
    enabled,
  });

  if (isLoading) {
    return (
      <div className="border-t px-3 py-3 flex items-center gap-2">
        <Loader2 className="h-3.5 w-3.5 animate-spin text-muted-foreground" />
        <span className="text-xs text-muted-foreground">{t("common.loading")}</span>
      </div>
    );
  }

  if (!profile) return null;

  const isPro = balance ? balance.tier !== "free" : false;
  const planKey =
    balance?.tier === "max" ? "shell.status.planMax" : isPro ? "shell.status.planPro" : "shell.status.planFree";

  return (
    <div className="border-t p-3">
      <div className="mb-2 flex items-center gap-2 px-1">
        <UserButton />
        <span className="text-xs text-muted-foreground">{t("shell.status.account")}</span>
      </div>
      <div className="rounded-xl border bg-card p-3 shadow-sm">
        {/* Plan row */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2">
            <div
              className={cn(
                "flex h-7 w-7 items-center justify-center rounded-lg",
                isPro
                  ? "bg-primary/10 text-primary"
                  : "bg-muted text-muted-foreground"
              )}
            >
              {isPro ? <Crown className="h-4 w-4" /> : <Wand className="h-4 w-4" />}
            </div>
            <div className="leading-tight">
              <p className="text-sm font-semibold">{t(planKey)}</p>
              <p className="text-[11px] text-muted-foreground">
                {balance ? t("shell.status.credits", { n: balance.credits_remaining }) : t("shell.status.loadingCredits")}
              </p>
            </div>
          </div>
          {isPro && (
            <span className="rounded-full bg-primary/10 px-2 py-0.5 text-[10px] font-semibold text-primary">
              {t("shell.status.active")}
            </span>
          )}
        </div>

        {/* Upgrade CTA for free users */}
        {!isPro && (
          <Link href="/billing" className="mt-3 block">
            <Button size="sm" className="w-full gap-1.5">
              <Crown className="h-3.5 w-3.5" />
              {t("shell.status.upgrade")}
            </Button>
          </Link>
        )}

        {/* Credits / billing */}
        <Link
          href="/billing"
          className="mt-2.5 flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <CreditCard className="h-3.5 w-3.5" />
          {t("shell.status.billing")}
        </Link>
        <Link
          href="/settings"
          className="mt-1.5 flex items-center gap-1.5 text-xs text-muted-foreground transition-colors hover:text-foreground"
        >
          <Settings className="h-3.5 w-3.5" />
          {t("shell.status.settings")}
        </Link>
      </div>
    </div>
  );
}
