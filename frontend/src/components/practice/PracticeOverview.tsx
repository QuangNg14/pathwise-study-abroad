"use client";

import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Boxes,
  Code2,
  GitBranch,
  Layers,
  MessageSquare,
  Network,
  Wand,
  Workflow,
} from "lucide-react";
import Link from "next/link";

import { mockInterviewApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import type { MockInterviewTrackCard } from "@/types/mock-interview";
import { useI18n } from "@/lib/i18n";

const TRACK_ICONS: Record<string, React.ComponentType<{ className?: string }>> = {
  "swe-coding-patterns": Code2,
  "swe-system-design": Network,
  "swe-coding": Workflow,
  "swe-behavioral": MessageSquare,
  "ds-ml": Wand,
  "pm-behavioral": MessageSquare,
  "pathwise-swe-2026": GitBranch,
};

const TRACK_ACCENTS: Record<string, string> = {
  "swe-coding-patterns": "bg-primary/15 text-primary ring-primary/30",
  "swe-system-design": "bg-sky-100 text-sky-700 ring-sky-200",
  "swe-coding": "bg-emerald-100 text-emerald-700 ring-emerald-200",
  "swe-behavioral": "bg-orange-100 text-orange-700 ring-orange-200",
  "ds-ml": "bg-violet-100 text-violet-700 ring-violet-200",
  "pm-behavioral": "bg-rose-100 text-rose-700 ring-rose-200",
  "pathwise-swe-2026": "bg-amber-100 text-amber-700 ring-amber-200",
};

const TRACK_CTAS = new Set(["swe-coding-patterns", "swe-system-design", "swe-behavioral", "swe-coding"]);

export function PracticeOverview() {
  const { t } = useI18n();
  const ctaFor = (slug: string, title: string) =>
    TRACK_CTAS.has(slug) ? t(`practice.cta.${slug}`) : t("practice.cta.generic", { title });
  const { data: tracks, isLoading, isError } = useQuery({
    queryKey: queryKeys.mockInterview.tracks,
    queryFn: mockInterviewApi.listTracks,
    retry: 1,
  });

  if (isLoading) {
    return (
      <div className="mx-auto w-full max-w-6xl px-6 py-10 lg:px-10 lg:py-12">
        <div className="grid grid-cols-1 lg:grid-cols-[2fr_1fr] gap-5">
          <Skeleton className="h-[480px] rounded-2xl" />
          <div className="space-y-4">
            {Array.from({ length: 3 }).map((_, i) => (
              <Skeleton key={i} className="h-[150px] rounded-2xl" />
            ))}
          </div>
        </div>
      </div>
    );
  }

  if (isError || !tracks || tracks.length === 0) {
    return (
      <div className="mx-auto w-full max-w-6xl px-6 py-10 lg:px-10 lg:py-12">
        <div className="mb-12 max-w-3xl">
          <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-primary mb-3">
            {t("practice.overview.eyebrow")}
          </p>
          <h1 className="text-4xl md:text-5xl font-bold tracking-tight leading-[1.05] mb-4">
            {t("practice.overview.title")}
          </h1>
          <p className="text-base text-muted-foreground leading-relaxed">
            {t("practice.overview.subtitle")}
          </p>
        </div>
        <Card className="p-8 border border-dashed text-center">
          <p className="text-sm font-medium text-muted-foreground">
            {isError ? t("practice.overview.loadFailed") : t("practice.overview.empty")}
          </p>
        </Card>
      </div>
    );
  }

  const visibleTracks = tracks.filter((t) => t.problem_count > 0);
  const popular = visibleTracks.find((t) => t.is_popular) ?? visibleTracks[0];
  const others = visibleTracks.filter((t) => t.slug !== popular?.slug);

  return (
    <div className="mx-auto w-full max-w-6xl px-6 py-10 lg:px-10 lg:py-12">
      {/* Hero */}
      <div className="mb-12 max-w-3xl">
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-primary mb-3">
          {t("practice.overview.eyebrow")}
        </p>
        <h1 className="text-4xl md:text-5xl font-bold tracking-tight leading-[1.05] mb-4">
          {t("practice.overview.title")}
        </h1>
        <p className="text-base text-muted-foreground leading-relaxed">
          {t("practice.overview.subtitle")}
        </p>
        <Link
          href="/practice/history"
          className="mt-4 flex w-fit items-center gap-1.5 text-sm font-medium text-primary hover:underline"
        >
          {t("practice.history.link")}
        </Link>
      </div>

      {/* How it works strip */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mb-12">
        {[
          {
            n: 1,
            title: t("practice.overview.step1Title"),
            body: t("practice.overview.step1Body"),
            Icon: Boxes,
          },
          {
            n: 2,
            title: t("practice.overview.step2Title"),
            body: t("practice.overview.step2Body"),
            Icon: Layers,
          },
          {
            n: 3,
            title: t("practice.overview.step3Title"),
            body: t("practice.overview.step3Body"),
            Icon: Wand,
          },
        ].map(({ n, title, body, Icon }) => (
          <Card key={n} className="p-5 border bg-card">
            <div className="flex items-center gap-3 mb-3">
              <div className="h-8 w-8 rounded-lg bg-primary/10 text-primary grid place-items-center text-sm font-bold">
                {n}
              </div>
              <Icon className="h-4 w-4 text-muted-foreground" />
            </div>
            <h3 className="text-sm font-semibold mb-1.5">{title}</h3>
            <p className="text-[13px] text-muted-foreground leading-relaxed">{body}</p>
          </Card>
        ))}
      </div>

      <div className="mb-10">
        <h2 className="text-2xl font-bold tracking-tight mb-2">
          {t("practice.overview.everyType")}
        </h2>
        <p className="text-sm text-muted-foreground max-w-2xl">
          {t("practice.overview.everyTypeBody")}
        </p>
      </div>

      {/* Featured + side cards grid */}
      <div className="grid grid-cols-1 lg:grid-cols-[2fr_1fr] gap-5">
        {popular && (
          <FeaturedTrackCard
            track={popular}
            Icon={TRACK_ICONS[popular.slug] ?? Code2}
            accent={TRACK_ACCENTS[popular.slug] ?? TRACK_ACCENTS["swe-coding-patterns"]}
            primaryCta={ctaFor(popular.slug, popular.title)}
          />
        )}

        <div className="grid grid-cols-1 gap-4">
          {others.map((tr) => (
            <SideTrackCard
              key={tr.slug}
              track={tr}
              Icon={TRACK_ICONS[tr.slug] ?? Code2}
              accent={TRACK_ACCENTS[tr.slug] ?? "bg-muted text-foreground ring-border"}
              primaryCta={ctaFor(tr.slug, tr.title)}
            />
          ))}
        </div>
      </div>
    </div>
  );
}

// ── Featured track card (left big one) ───────────────────────────────────────

function FeaturedTrackCard({
  track,
  Icon,
  accent,
  primaryCta,
}: {
  track: MockInterviewTrackCard;
  Icon: React.ComponentType<{ className?: string }>;
  accent: string;
  primaryCta: string;
}) {
  const { t } = useI18n();
  return (
    <Card className="relative p-7 border bg-card">
      <div className="flex items-center gap-3 mb-4">
        <div className={cn("h-12 w-12 rounded-xl grid place-items-center ring-2", accent)}>
          <Icon className="h-6 w-6" />
        </div>
        {track.is_popular && (
          <span className="inline-flex items-center px-2.5 py-1 rounded-full bg-primary/10 text-primary text-[10.5px] font-semibold tracking-wider uppercase">
            {t("practice.mostPopular")}
          </span>
        )}
      </div>

      <h3 className="text-3xl font-bold tracking-tight mb-3">{track.title}</h3>
      <p className="text-sm text-muted-foreground max-w-2xl mb-5 leading-relaxed">
        {track.description}
      </p>

      <ul className="space-y-2 mb-6">
        {[
          t("practice.bulletFeedback"),
          t("practice.bulletReport"),
        ].map((b) => (
          <li key={b} className="flex items-start gap-2.5 text-sm text-foreground">
            <span className="mt-0.5 h-4 w-4 rounded-full bg-primary/15 text-primary grid place-items-center text-[10px] font-bold shrink-0">
              ✓
            </span>
            {b}
          </li>
        ))}
      </ul>

      <div className="flex flex-wrap gap-2 mb-6">
        {track.sample_problem_titles.map((title) => (
          <span
            key={title}
            className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border bg-background text-xs text-foreground"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-primary" />
            {title}
          </span>
        ))}
        <Link
          href={`/practice/track/${track.slug}`}
          className="inline-flex items-center px-2.5 py-1 rounded-full border bg-muted/40 text-xs text-muted-foreground hover:text-primary hover:border-primary/40 transition-colors"
        >
          {t("practice.viewAllProblems", { n: track.problem_count })}
        </Link>
      </div>

      <div className="border-t pt-5 flex items-center justify-between">
        <div className="text-xs text-muted-foreground">
          <span className="font-semibold text-foreground">{track.problem_count}</span>{" "}
          {t("practice.problemsEach", { n: track.minutes_per_problem })}
        </div>
        <Link href={`/practice/track/${track.slug}`}>
          <Button size="default" className="gap-1.5">
            {primaryCta}
            <ArrowRight className="h-4 w-4" />
          </Button>
        </Link>
      </div>
    </Card>
  );
}

// ── Side track card (compact) ────────────────────────────────────────────────

function SideTrackCard({
  track,
  Icon,
  accent,
  primaryCta,
}: {
  track: MockInterviewTrackCard;
  Icon: React.ComponentType<{ className?: string }>;
  accent: string;
  primaryCta: string;
}) {
  const { t } = useI18n();
  return (
    <Card className="p-5 border bg-card">
      <div className="flex items-start gap-3 mb-2">
        <div className={cn("h-10 w-10 rounded-lg grid place-items-center ring-2 shrink-0", accent)}>
          <Icon className="h-5 w-5" />
        </div>
        <div className="min-w-0">
          <h3 className="text-lg font-semibold leading-tight">{track.title}</h3>
        </div>
      </div>
      <p className="text-[13px] text-muted-foreground leading-relaxed mb-3 line-clamp-3">
        {track.description}
      </p>
      <div className="text-[11px] text-muted-foreground mb-3 flex items-center gap-3">
        <span>
          <span className="font-semibold text-foreground">{track.problem_count}</span>{" "}
          {t("practice.problems")}
        </span>
        <span className="opacity-50">·</span>
        <span>{t("practice.minEach", { n: track.minutes_per_problem })}</span>
      </div>
      <div className="flex items-center gap-3">
        <Link href={`/practice/track/${track.slug}`}>
          <Button size="sm" className="gap-1.5">
            {primaryCta}
            <ArrowRight className="h-3.5 w-3.5" />
          </Button>
        </Link>
        <Link
          href={`/practice/track/${track.slug}`}
          className="text-xs font-medium text-muted-foreground hover:text-primary transition-colors"
        >
          {t("practice.viewAll")}
        </Link>
      </div>
    </Card>
  );
}
