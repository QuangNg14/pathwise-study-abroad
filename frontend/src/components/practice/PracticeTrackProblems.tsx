"use client";

import { useState } from "react";
import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { ArrowRight, Clock, Code2, Shuffle } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { apiErrorMessage, mockInterviewApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { difficultyLabel } from "@/components/questions/QuestionTypeBadge";
import { useI18n } from "@/lib/i18n";

const DIFFICULTY_PILL: Record<string, string> = {
  easy: "bg-emerald-100 text-emerald-700",
  medium: "bg-amber-100 text-amber-700",
  hard: "bg-rose-100 text-rose-700",
};

/**
 * A fresh shuffle seed.
 *
 * Only ever called from a click handler, never during render, so the server and
 * client markup stay identical. The API hashes the seed into the row order, so
 * the same seed always produces the same shuffle.
 */
function newSeed(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID().slice(0, 12);
  }
  return Math.random().toString(36).slice(2, 14);
}

export function PracticeTrackProblems({ trackSlug }: { trackSlug: string }) {
  const router = useRouter();
  const { locale, t } = useI18n();
  const [shuffled, setShuffled] = useState(false);
  const [seed, setSeed] = useState("");

  const order = shuffled ? "random" : "default";

  const { data: tracks } = useQuery({
    queryKey: queryKeys.mockInterview.tracks,
    queryFn: mockInterviewApi.listTracks,
  });

  const {
    data: problems,
    isLoading,
    isFetching,
  } = useQuery({
    queryKey: queryKeys.mockInterview.problems(trackSlug, order, seed),
    queryFn: () => mockInterviewApi.listProblems(trackSlug, order, seed),
    // Hold the current list while a reshuffle is in flight, so the page does not
    // collapse to skeletons every time the order changes.
    placeholderData: keepPreviousData,
  });

  function toggleShuffle() {
    if (shuffled) {
      setShuffled(false);
      return;
    }
    // Reuse the existing seed so toggling back on returns the same shuffle.
    if (!seed) setSeed(newSeed());
    setShuffled(true);
  }

  const { data: phases } = useQuery({
    queryKey: queryKeys.mockInterview.phases(trackSlug),
    queryFn: () => mockInterviewApi.listPhases(trackSlug),
  });

  const track = tracks?.find((t) => t.slug === trackSlug);

  const start = useMutation({
    mutationFn: (problemId: string) => mockInterviewApi.createSession(problemId),
    onSuccess: (session) => {
      router.push(`/practice/track/${trackSlug}/${session.problem_id}?session=${session.id}`);
    },
  });

  return (
    <div className="mx-auto w-full max-w-5xl px-6 py-10 lg:px-10 lg:py-12">
      <Link
        href="/practice"
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground mb-4 transition-colors"
      >
        {t("practice.track.allTracks")}
      </Link>

      <div className="mb-10">
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-primary mb-2">
          {t("practice.track.eyebrow")}
        </p>
        <h1 className="text-4xl font-bold tracking-tight leading-[1.05] mb-3">
          {track?.title ?? trackSlug}
        </h1>
        <p className="text-base text-muted-foreground max-w-2xl leading-relaxed">
          {track?.description}
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-4 text-xs text-muted-foreground">
          <span>
            <span className="font-semibold text-foreground">{problems?.length ?? 0}</span>{" "}
            {t("practice.problems")}
          </span>
          <span className="opacity-50">·</span>
          <span>{t("practice.minEach", { n: track?.minutes_per_problem ?? 30 })}</span>
          {phases ? (
            <>
              <span className="opacity-50">·</span>
              <span>{t("practice.track.phasesPer", { n: phases.length })}</span>
            </>
          ) : null}
          <div className="ml-auto flex items-center gap-2">
            {shuffled && (
              <Button
                variant="ghost"
                size="sm"
                onClick={() => setSeed(newSeed())}
                disabled={isFetching}
              >
                {t("practice.track.reshuffle")}
              </Button>
            )}
            <Button
              variant={shuffled ? "default" : "outline"}
              size="sm"
              onClick={toggleShuffle}
              aria-pressed={shuffled}
              title={t("practice.track.shuffleTitle")}
            >
              <Shuffle className="h-3.5 w-3.5" aria-hidden="true" />
              {t("practice.track.shuffle")}
            </Button>
          </div>
        </div>
      </div>

      {phases && phases.length > 0 && (
        <Card className="mb-8 p-5 border bg-muted/30">
          <p className="text-[10.5px] font-semibold uppercase tracking-wider text-muted-foreground mb-3">
            {t("practice.track.sessionLooks")}
          </p>
          <div className="flex items-center gap-2 flex-wrap">
            {phases.map((p, i) => (
              <div key={p.key} className="flex items-center gap-2">
                <span className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-card border text-xs">
                  <span className="h-5 w-5 rounded-full bg-primary/15 text-primary grid place-items-center text-[10px] font-bold">
                    {i + 1}
                  </span>
                  <span className="font-medium">{p.label}</span>
                  <span className="inline-flex items-center gap-1 text-[10.5px] text-muted-foreground">
                    <Clock className="h-2.5 w-2.5" /> {p.minutes}m
                  </span>
                </span>
                {i < phases.length - 1 && (
                  <ArrowRight className="h-3 w-3 text-muted-foreground/50" />
                )}
              </div>
            ))}
          </div>
        </Card>
      )}

      {start.isError && (
        <div
          role="alert"
          className="mb-4 rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm"
        >
          <p className="font-medium">{t("practice.session.startFailed")}</p>
          <p className="text-muted-foreground">
            {apiErrorMessage(start.error, t("practice.session.actionFailed"))}
          </p>
        </div>
      )}

      <div className="rounded-xl border bg-card overflow-hidden">
        <div className="grid grid-cols-[60px_1fr_120px_140px] items-center gap-4 px-5 py-3 border-b bg-muted/40 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
          <span>#</span>
          <span>{t("practice.track.colProblem")}</span>
          <span>{t("practice.track.colDifficulty")}</span>
          <span className="text-right pr-2">{t("practice.track.colAction")}</span>
        </div>

        {isLoading ? (
          <div className="divide-y">
            {Array.from({ length: 6 }).map((_, i) => (
              <div key={i} className="px-5 py-4">
                <Skeleton className="h-4 w-1/2" />
              </div>
            ))}
          </div>
        ) : (
          <div className="divide-y">
            {problems?.map((p, i) => (
              <div
                key={p.id}
                className="grid grid-cols-[60px_1fr_120px_140px] items-center gap-4 px-5 py-4 hover:bg-muted/20 transition-colors"
              >
                <span className="text-xs text-muted-foreground tabular-nums">
                  {String(i + 1).padStart(2, "0")}
                </span>
                <div className="min-w-0">
                  <div className="flex items-center gap-2">
                    <Code2 className="h-3.5 w-3.5 text-muted-foreground shrink-0" />
                    <span className="text-sm font-medium truncate">{p.title}</span>
                  </div>
                  {p.category && (
                    <p className="text-[11px] text-muted-foreground mt-0.5 ml-5">
                      {p.category}
                    </p>
                  )}
                </div>
                <span
                  className={cn(
                    "inline-flex items-center justify-center w-fit px-2.5 py-0.5 rounded-full text-[10.5px] font-semibold tracking-wide",
                    DIFFICULTY_PILL[p.difficulty]
                  )}
                >
                  {locale === "en" ? p.difficulty : difficultyLabel(p.difficulty, locale)}
                </span>
                <div className="flex justify-end pr-2">
                  <Button
                    size="sm"
                    className="gap-1.5"
                    disabled={start.isPending}
                    onClick={() => start.mutate(p.id)}
                  >
                    {t("practice.start")}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </Button>
                </div>
              </div>
            ))}
            {problems && problems.length === 0 && (
              <div className="px-5 py-12 text-center text-sm text-muted-foreground">
                {t("practice.track.empty")}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
