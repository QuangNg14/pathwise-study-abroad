"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Lock, ShieldCheck, Wand, LogIn, KeyRound } from "lucide-react";
import Link from "next/link";
import { apiErrorMessage, entitlementsApi, pointsApi } from "@/lib/api";
import { BETA_MODE } from "@/lib/beta";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n";
import type { AccessLevel, Entitlements, GatedContent } from "@/types/entitlements";
import type { UnlockItemType } from "@/types/points";

const UNLOCK_TYPES: Partial<Record<GatedContent, UnlockItemType>> = {
  resumes: "resume",
  interview_questions: "interview_question",
  structured_question_details: "structured_question",
};

export function useEntitlements() {
  return useQuery({
    queryKey: ["me", "entitlements"] as const,
    queryFn: entitlementsApi.get,
    staleTime: 60_000,
  });
}

/** How many times more a contribution unlocks for this content, e.g. 3 for 12 to 36. */
export function contributionMultiplier(ent: Entitlements | undefined, content: GatedContent): number | null {
  const free = ent?.ladder.free[content];
  const contributor = ent?.ladder.contributor[content];
  if (!free || !contributor) return null;
  return Math.round(contributor / free);
}

interface LockedContentProps {
  content: GatedContent;
  /** List case: rows hidden by the caller's level. */
  lockedCount?: number;
  /** Detail case: level named by a 403 upgrade_required body. */
  requiredLevel?: AccessLevel;
  /** Detail case: the locked item, so it can be unlocked with points. */
  itemId?: string;
  /** Opens the existing contribution modal; without it the CTA links to the resume gallery. */
  onContribute?: () => void;
  className?: string;
}

export function LockedContent({
  content,
  lockedCount,
  requiredLevel,
  itemId,
  onContribute,
  className,
}: LockedContentProps) {
  const { data: ent } = useEntitlements();
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const unlockType = UNLOCK_TYPES[content];
  const unlock = useMutation({
    mutationFn: () => pointsApi.unlock(unlockType!, itemId!),
    onSuccess: () => queryClient.invalidateQueries(),
  });
  const pts = ent?.points;
  const canUnlock = !!itemId && !!unlockType && !!pts && ent?.level !== "anonymous";
  const noun = t(`premium.noun.${content}`);
  const level = ent?.level;
  const signedOut = level === "anonymous" || requiredLevel === "free";
  const canContribute = ent ? ent.can_upgrade_via_contribution : !signedOut;
  const multiplier = contributionMultiplier(ent, content);
  const limit = ent?.limits[content];
  const unit = ent ? t(`premium.unit.${ent.limit_units[content]}`) : "";

  const title =
    lockedCount && lockedCount > 0
      ? t("premium.locked.moreLocked", { n: lockedCount.toLocaleString(), noun })
      : t("premium.locked.unlockMore", { noun });
  const removal = BETA_MODE ? t("premium.locked.removalBeta") : t("premium.locked.removalPaid");
  const subtitle =
    level && limit != null
      ? t("premium.locked.levelIncludes", { level: t(`premium.level.${level}`), limit, noun, unit, removal })
      : BETA_MODE
        ? t("premium.locked.earnMore", { noun })
        : t("premium.locked.paidRemoves", { noun });

  return (
    <div
      className={cn(
        "relative overflow-hidden rounded-2xl border border-primary/30 bg-gradient-to-b from-primary/5 to-primary/10 p-8 text-center",
        className
      )}
    >
      <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-full bg-primary/10">
        <Lock className="h-6 w-6 text-primary" />
      </div>
      <h3 className="mt-4 text-xl font-bold">{title}</h3>
      <p className="mx-auto mt-1 max-w-md text-sm text-muted-foreground">{subtitle}</p>
      <div className="mt-5 flex flex-wrap items-center justify-center gap-3">
        {signedOut && (
          <Link
            href="/sign-in"
            className="inline-flex items-center gap-2 rounded-lg border border-primary/40 bg-card px-5 py-2.5 text-sm font-semibold text-primary transition hover:bg-primary/5"
          >
            <LogIn className="h-4 w-4" /> {t("premium.locked.signIn")}
          </Link>
        )}
        {BETA_MODE ? (
          <Link
            href="/settings"
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90"
          >
            <Wand className="h-4 w-4" /> {t("premium.locked.howToEarn")}
          </Link>
        ) : (
          <Link
            href="/pricing"
            className="inline-flex items-center gap-2 rounded-lg bg-primary px-5 py-2.5 text-sm font-semibold text-primary-foreground shadow-sm transition hover:opacity-90"
          >
            <Wand className="h-4 w-4" /> {t("premium.upgrade")}
          </Link>
        )}
        {canUnlock && pts && (
          <button
            onClick={() => unlock.mutate()}
            disabled={unlock.isPending || pts.balance < pts.unlock_cost}
            className="inline-flex items-center gap-2 rounded-lg border border-primary/40 bg-card px-5 py-2.5 text-sm font-semibold text-primary transition hover:bg-primary/5 disabled:opacity-50"
          >
            <KeyRound className="h-4 w-4" /> {t("premium.locked.unlockFor", { n: pts.unlock_cost })}
          </button>
        )}
        {canContribute &&
          (onContribute ? (
            <button
              onClick={onContribute}
              className="inline-flex items-center gap-2 rounded-lg border border-primary/40 bg-card px-5 py-2.5 text-sm font-semibold text-primary transition hover:bg-primary/5"
            >
              <ShieldCheck className="h-4 w-4" /> {t("premium.contributeToUnlock")}
            </button>
          ) : (
            <Link
              href="/explore"
              className="inline-flex items-center gap-2 rounded-lg border border-primary/40 bg-card px-5 py-2.5 text-sm font-semibold text-primary transition hover:bg-primary/5"
            >
              <ShieldCheck className="h-4 w-4" /> {t("premium.contributeToUnlock")}
            </Link>
          ))}
      </div>
      {canContribute && (
        <p className="mx-auto mt-3 max-w-md text-xs text-muted-foreground">
          {t("premium.locked.contributeHint", {
            amount: multiplier ? t("premium.locked.multiplierMore", { n: multiplier }) : t("premium.locked.more"),
          })}
        </p>
      )}
      {pts && ent?.level !== "anonymous" && (
        <p className="mx-auto mt-2 max-w-md text-xs text-muted-foreground">
          {t("premium.locked.balance", { n: pts.balance })}
          {pts.points_to_next != null && pts.next_level_name
            ? t("premium.locked.toNext", { n: pts.points_to_next, level: pts.next_level_name })
            : "."}
        </p>
      )}
      {unlock.isError && (
        <p className="mx-auto mt-2 max-w-md text-xs text-destructive">
          {apiErrorMessage(unlock.error, t("premium.locked.unlockFailed"))}
        </p>
      )}
    </div>
  );
}
