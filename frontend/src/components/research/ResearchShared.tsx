"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Info, Loader2, ShieldCheck, TriangleAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { researchApi, researchErrorKey, researchKeys, type SourceNote } from "@/lib/research-api";
import { studyAbroadFeaturesApi } from "@/lib/study-abroad-features";

const TABS = [
  { href: "/research/advisors", key: "research.nav.advisors" },
  { href: "/research/outreach", key: "research.nav.outreach" },
  { href: "/research/citations", key: "research.nav.citations" },
];

export function ResearchHeader({ title, subtitle }: { title: string; subtitle: string }) {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <header className="mb-6">
      <nav className="mb-6 flex flex-wrap gap-1 border-b" aria-label={t("research.title")}>
        {TABS.map((tab) => {
          const active = pathname?.startsWith(tab.href);
          return (
            <Link
              key={tab.href}
              href={tab.href}
              className={cn(
                "-mb-px border-b-2 px-3 py-2 text-sm transition-colors",
                active ? "border-primary font-medium text-foreground" : "border-transparent text-muted-foreground hover:text-foreground",
              )}
            >
              {t(tab.key)}
            </Link>
          );
        })}
      </nav>
      <p className="mb-2 text-[11px] font-semibold uppercase tracking-[0.18em] text-primary">{t("research.eyebrow")}</p>
      <h1 className="mb-2 text-3xl font-bold tracking-tight">{title}</h1>
      <p className="max-w-3xl text-sm leading-relaxed text-muted-foreground">{subtitle}</p>
      <p className="mt-3 flex max-w-3xl items-start gap-2 rounded-md bg-muted/50 px-3 py-2 text-xs text-muted-foreground">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" />
        {t("research.verifyDisclaimer")}
      </p>
    </header>
  );
}

export function useResearchQuota() {
  return useQuery({ queryKey: researchKeys.quota, queryFn: researchApi.quota, staleTime: 30_000 });
}

/** Renders the research tools only while the "research" pillar is enabled for this account. */
export function ResearchGate({ children }: { children: React.ReactNode }) {
  const { t } = useI18n();
  const features = useQuery({ queryKey: ["journey-features"], queryFn: studyAbroadFeaturesApi.get });
  if (features.isLoading) return <Loader2 className="m-10 h-5 w-5 animate-spin text-muted-foreground" />;
  if (!features.data?.pillars.research) {
    return (
      <div className="mx-auto max-w-xl px-6 py-16 text-center text-sm text-muted-foreground">
        {t("research.closed")}
      </div>
    );
  }
  return <>{children}</>;
}

/** Asks for the research_tools consent (PDP Law: one consent per purpose) before data is stored. */
export function ResearchConsentCard() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const quota = useResearchQuota();
  const grant = useMutation({
    mutationFn: researchApi.grantConsent,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: researchKeys.quota }),
  });
  if (!quota.data || quota.data.research_consent) return null;
  return (
    <Card className="mb-6 border-primary/40 p-4">
      <div className="flex items-start gap-3">
        <ShieldCheck className="mt-0.5 h-5 w-5 shrink-0 text-primary" />
        <div className="flex-1 space-y-2 text-sm">
          <p className="font-semibold">{t("research.consent.title")}</p>
          <p className="text-muted-foreground">{t("research.consent.body")}</p>
          <div className="flex flex-wrap items-center gap-3">
            <Button size="sm" onClick={() => grant.mutate()} disabled={grant.isPending}>
              {grant.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
              {t("research.consent.agree")}
            </Button>
            <Link href="/privacy" className="text-xs underline">
              {t("research.consent.privacy")}
            </Link>
          </div>
          {grant.isError && <ErrorText error={grant.error} />}
        </div>
      </div>
    </Card>
  );
}

export function ErrorText({ error }: { error: unknown }) {
  const { t } = useI18n();
  const { key, vars } = researchErrorKey(error);
  return (
    <p role="alert" className="flex items-center gap-1.5 text-xs text-destructive">
      <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
      {t(key, vars)}
      {key === "research.error.credits" && (
        <Link href="/billing" className="ml-1 underline">
          {t("research.buyCredits")}
        </Link>
      )}
    </p>
  );
}

export function SourceNotes({ notes }: { notes: SourceNote[] | undefined }) {
  const { t } = useI18n();
  if (!notes?.length) return null;
  return (
    <div className="space-y-1">
      {notes.map((n) => (
        <p key={n.source} className="flex items-center gap-1.5 text-xs text-amber-700 dark:text-amber-400">
          <TriangleAlert className="h-3.5 w-3.5 shrink-0" />
          {t("research.notes.unavailable", { source: t(`research.source.${n.source}`), reason: n.reason })}
        </p>
      ))}
    </div>
  );
}

export function QuotaLine({ feature }: { feature: "advisor_search" | "outreach_check" | "citation_check" }) {
  const { t } = useI18n();
  const quota = useResearchQuota();
  const cap = quota.data?.caps[feature];
  if (!cap) return null;
  const window = t(cap.window_days === 1 ? "research.window.day" : "research.window.week");
  return (
    <p className="text-xs text-muted-foreground">
      {t("research.credits.free", { left: cap.free_left, free: cap.free, window })},{" "}
      {t("research.credits.after", { credits: cap.credits })}
    </p>
  );
}

export function formatDate(value: string | null | undefined, locale: string): string {
  if (!value) return "";
  const d = new Date(value.length === 10 ? `${value}T00:00:00` : value);
  return Number.isNaN(d.getTime()) ? value : d.toLocaleDateString(locale === "vi" ? "vi-VN" : "en-US");
}

export function ExternalSource({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="underline decoration-dotted underline-offset-2 hover:text-primary">
      {children}
    </a>
  );
}
