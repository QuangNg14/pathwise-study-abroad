"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { Eye, KeyRound, Lock, LogIn, Sparkles } from "lucide-react";
import { apiErrorMessage } from "@/lib/api";
import { BETA_MODE } from "@/lib/beta";
import { useEntitlements } from "@/components/premium/LockedContent";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n";
import type { SolutionRevealState } from "@/types/interview";

const BUTTON =
  "inline-flex items-center gap-2 rounded-lg px-4 py-2 text-sm font-semibold transition disabled:opacity-50";

/** Gate in front of a withheld solution: free daily reveals, then points, unlimited on paid plans. */
export function SolutionReveal<T>({
  state,
  onReveal,
  onRevealed,
  className,
}: {
  state: SolutionRevealState;
  onReveal: () => Promise<T>;
  onRevealed: (data: T) => void;
  className?: string;
}) {
  const queryClient = useQueryClient();
  const { t } = useI18n();
  const { data: ent } = useEntitlements();
  const signedOut = ent?.level === "anonymous";
  const reveal = useMutation({
    mutationFn: onReveal,
    onSuccess: (data) => {
      onRevealed(data);
      queryClient.invalidateQueries({ queryKey: ["me"] });
      queryClient.invalidateQueries({ queryKey: ["points"] });
    },
  });

  const free = state.unlimited || state.free_left > 0;
  const affordable = state.balance >= state.cost;

  return (
    <div
      className={cn(
        "rounded-xl border border-dashed border-teal-500/40 bg-teal-500/[0.03] p-5 text-center",
        className
      )}
    >
      <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-teal-500/10">
        <Lock className="h-5 w-5 text-teal-600" />
      </div>
      <p className="mt-3 text-sm font-semibold">{t("solutions.reveal.hidden")}</p>
      <p className="mx-auto mt-1 max-w-md text-xs text-muted-foreground">
        {state.unlimited
          ? t("solutions.reveal.unlimited")
          : state.free_left > 0
            ? t("solutions.reveal.freeLeft", { left: state.free_left, daily: state.free_daily })
            : t("solutions.reveal.usedUp", { daily: state.free_daily, cost: state.cost, balance: state.balance })}
      </p>
      <div className="mt-4 flex flex-wrap items-center justify-center gap-2">
        {signedOut ? (
          <Link href="/sign-in" className={cn(BUTTON, "bg-teal-600 text-white hover:bg-teal-700")}>
            <LogIn className="h-4 w-4" /> {t("solutions.reveal.signIn")}
          </Link>
        ) : free ? (
          <button
            type="button"
            onClick={() => reveal.mutate()}
            disabled={reveal.isPending}
            className={cn(BUTTON, "bg-teal-600 text-white hover:bg-teal-700")}
          >
            <Eye className="h-4 w-4" /> {reveal.isPending ? t("solutions.reveal.revealing") : t("solutions.reveal.reveal")}
          </button>
        ) : (
          <button
            type="button"
            onClick={() => reveal.mutate()}
            disabled={reveal.isPending || !affordable}
            className={cn(BUTTON, "bg-teal-600 text-white hover:bg-teal-700")}
          >
            <KeyRound className="h-4 w-4" /> {t("solutions.reveal.unlockWith", { n: state.cost })}
          </button>
        )}
        {!free && !signedOut && (
          <Link
            href="/settings"
            className={cn(BUTTON, "border border-teal-500/40 bg-card text-teal-700 hover:bg-teal-500/5")}
          >
            <Sparkles className="h-4 w-4" /> {t("solutions.reveal.earn")}
          </Link>
        )}
        {!free && !signedOut && !BETA_MODE && (
          <Link href="/pricing" className="text-xs font-medium text-primary underline-offset-2 hover:underline">
            {t("solutions.reveal.pro")}
          </Link>
        )}
      </div>
      {reveal.isError && (
        <p className="mt-2 text-xs text-destructive">
          {apiErrorMessage(reveal.error, t("solutions.reveal.failed"))}
        </p>
      )}
    </div>
  );
}
