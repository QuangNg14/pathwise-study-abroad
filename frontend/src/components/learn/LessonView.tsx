"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, ChevronLeft, ChevronRight, Clock, Lock } from "lucide-react";
import Link from "next/link";
import { useMemo } from "react";
import { learningApi } from "@/lib/api";
import { AI_WORK_CAREER_TRACK, errorCode } from "@/lib/ai-work-api";
import { queryKeys } from "@/lib/query-keys";
import { useI18n } from "@/lib/i18n";
import { cleanMarkdown } from "@/lib/markdown";
import { cn } from "@/lib/utils";
import { Button, buttonVariants } from "@/components/ui/button";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { CourseLocked } from "@/components/learn/CourseLocked";
import { LessonMarkdown } from "@/components/learn/LessonMarkdown";
import { LessonToC } from "@/components/learn/LessonToC";

interface LessonViewProps {
  slug: string;
  trackSlug: string;
  moduleSlug: string;
}

type LessonLink = { slug: string; title: string; moduleSlug: string };

export function LessonView({ slug, trackSlug, moduleSlug }: LessonViewProps) {
  const { t } = useI18n();
  const queryClient = useQueryClient();

  const { data: lesson, isLoading, isError, error } = useQuery({
    queryKey: queryKeys.learning.lesson(slug, moduleSlug),
    queryFn: () => learningApi.getLesson(slug, moduleSlug),
    enabled: !!slug,
  });

  const { data: moduleData } = useQuery({
    queryKey: queryKeys.learning.module(moduleSlug),
    queryFn: () => learningApi.getModule(moduleSlug),
    enabled: !!moduleSlug,
  });

  // Shared with LearningSidebar, so this is normally a cache hit.
  const { data: track } = useQuery({
    queryKey: queryKeys.learning.track(trackSlug),
    queryFn: () => learningApi.getTrack(trackSlug),
    enabled: !!trackSlug,
  });

  const completeMutation = useMutation({
    mutationFn: () => learningApi.completeLesson(slug),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.learning.lesson(slug, moduleSlug) });
      queryClient.invalidateQueries({ queryKey: queryKeys.learning.module(moduleSlug) });
      queryClient.invalidateQueries({ queryKey: queryKeys.learning.progress });
      queryClient.invalidateQueries({ queryKey: queryKeys.learning.tracks });
    },
  });

  const { prevLesson, nextLesson } = useMemo(() => {
    // Prev/next follow the whole track so the last lesson of a module leads into the next module.
    const ordered: LessonLink[] = track
      ? track.modules.flatMap((m) =>
          m.lessons.map((l) => ({ slug: l.slug, title: l.title, moduleSlug: m.slug })),
        )
      : (moduleData?.lessons ?? []).map((l) => ({ slug: l.slug, title: l.title, moduleSlug }));
    const idx = ordered.findIndex((l) => l.slug === slug && l.moduleSlug === moduleSlug);
    return {
      prevLesson: idx > 0 ? ordered[idx - 1] : null,
      nextLesson: idx >= 0 && idx < ordered.length - 1 ? ordered[idx + 1] : null,
    };
  }, [track, moduleData, slug, moduleSlug]);

  const position = useMemo(() => {
    const lessons = moduleData?.lessons ?? [];
    const idx = lessons.findIndex((l) => l.slug === slug);
    return idx >= 0 ? { n: idx + 1, total: lessons.length } : null;
  }, [moduleData, slug]);

  const cleanedContent = useMemo(() => {
    return lesson?.content ? cleanMarkdown(lesson.content) : "";
  }, [lesson]);

  const courseHref = `/learn/${trackSlug}`;
  const moduleHref = `/learn/${trackSlug}/${moduleSlug}`;
  const lessonHref = (l: LessonLink) => `/learn/${trackSlug}/${l.moduleSlug}/${l.slug}`;

  if (isLoading) {
    return (
      <div className="flex-1 overflow-y-auto bg-background">
        <div className="mx-auto w-full max-w-[72ch] animate-pulse space-y-4 px-5 py-10 sm:px-8">
          <div className="h-3 w-48 rounded-sm bg-muted" />
          <div className="h-9 w-3/4 rounded-sm bg-muted" />
          <div className="h-3 w-40 rounded-sm bg-muted" />
          <div className="space-y-3 pt-8">
            <div className="h-3 w-full rounded-sm bg-muted" />
            <div className="h-3 w-full rounded-sm bg-muted" />
            <div className="h-3 w-2/3 rounded-sm bg-muted" />
          </div>
          <div className="h-48 w-full rounded-md bg-muted" />
        </div>
      </div>
    );
  }

  if (isError && track?.career_track === AI_WORK_CAREER_TRACK && errorCode(error).status === 402) {
    return (
      <div className="flex flex-1 items-center justify-center p-6">
        <div className="w-full max-w-md">
          <CourseLocked />
          <Link href={courseHref} className={cn(buttonVariants({ variant: "ghost", size: "sm" }), "mt-4")}>
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("learn.backToCourse")}
          </Link>
        </div>
      </div>
    );
  }

  if (isError || !lesson) {
    return (
      <div className="flex flex-1 items-center justify-center p-6">
        <div className="w-full max-w-md rounded-md border bg-card p-8 text-center">
          <h2 className="text-lg font-semibold text-foreground">{t("learn.notFoundTitle")}</h2>
          <p className="mt-1 text-sm text-muted-foreground">{t("learn.notFoundBody")}</p>
          <Link href={courseHref} className={cn(buttonVariants({ variant: "outline", size: "sm" }), "mt-6")}>
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("learn.backToCourse")}
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-1 overflow-hidden bg-background">
      <div id="lesson-content" className="flex-1 overflow-y-auto scroll-smooth">
        <article className="mx-auto w-full max-w-[72ch] px-5 pb-16 pt-6 sm:px-8 lg:pt-10">
          <BackToDashboard className="mb-4 text-xs lg:hidden" />
          <nav aria-label={t("learn.breadcrumbAria")} className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
            <Link href="/learn" className="hover:text-foreground">
              {t("nav.learn")}
            </Link>
            <ChevronRight className="h-3 w-3 shrink-0" aria-hidden />
            <Link href={courseHref} className="hover:text-foreground">
              {track?.title ?? t("learn.backToCourse")}
            </Link>
            {moduleData && (
              <>
                <ChevronRight className="h-3 w-3 shrink-0" aria-hidden />
                <Link href={moduleHref} className="hover:text-foreground">
                  {moduleData.title}
                </Link>
              </>
            )}
          </nav>

          <header className="mt-5 border-b pb-6">
            <h1 className="text-3xl font-bold leading-tight tracking-tight text-foreground sm:text-4xl">
              {lesson.title}
            </h1>
            <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-2 text-sm text-muted-foreground">
              {lesson.estimated_minutes ? (
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="h-4 w-4" aria-hidden />
                  {t("learn.minRead", { n: lesson.estimated_minutes })}
                </span>
              ) : null}
              {position && <span>{t("learn.lessonOf", position)}</span>}
              {lesson.is_completed && (
                <span className="inline-flex items-center gap-1 rounded-sm border border-primary/30 bg-primary/10 px-2 py-0.5 text-xs font-medium text-primary">
                  <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
                  {t("learn.completed")}
                </span>
              )}
            </div>
          </header>

          <div className="mt-8">
            {cleanedContent ? (
              <LessonMarkdown content={cleanedContent} />
            ) : (
              <div className="rounded-md border bg-card px-6 py-10 text-center">
                <Lock className="mx-auto h-6 w-6 text-primary" aria-hidden />
                <h2 className="mt-3 text-lg font-semibold text-foreground">{t("learn.premiumTitle")}</h2>
                <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">{t("learn.premiumBody")}</p>
                <Link href="/pricing" className={cn(buttonVariants({ size: "sm" }), "mt-5")}>
                  {t("learn.viewPlans")}
                </Link>
              </div>
            )}
          </div>

          <footer className="mt-12 space-y-4 border-t pt-8">
            {cleanedContent && (
              <div className="flex flex-col gap-3 rounded-md border bg-card px-4 py-3 sm:flex-row sm:items-center sm:justify-between">
                <p className="text-sm text-muted-foreground">
                  {lesson.is_completed ? t("learn.completedHint") : t("learn.completeHint")}
                </p>
                {lesson.is_completed ? (
                  <span className="inline-flex items-center gap-1.5 text-sm font-medium text-primary">
                    <CheckCircle2 className="h-4 w-4" aria-hidden />
                    {t("learn.completed")}
                  </span>
                ) : (
                  <Button
                    size="sm"
                    onClick={() => completeMutation.mutate()}
                    disabled={completeMutation.isPending}
                    className="shrink-0"
                  >
                    <CheckCircle2 className="h-4 w-4" aria-hidden />
                    {completeMutation.isPending ? t("learn.saving") : t("learn.markComplete")}
                  </Button>
                )}
              </div>
            )}

            {(prevLesson || nextLesson) && (
              <nav aria-label={t("learn.lessonsAria")} className="grid gap-3 sm:grid-cols-2">
                {prevLesson && (
                  <Link
                    href={lessonHref(prevLesson)}
                    className="group rounded-md border bg-card px-4 py-3 transition-colors hover:border-primary/40"
                  >
                    <span className="flex items-center gap-1 text-xs text-muted-foreground">
                      <ChevronLeft className="h-3.5 w-3.5" aria-hidden />
                      {t("learn.previous")}
                    </span>
                    <span className="mt-1 line-clamp-2 block text-sm font-medium text-foreground group-hover:text-primary">
                      {prevLesson.title}
                    </span>
                  </Link>
                )}
                {nextLesson && (
                  <Link
                    href={lessonHref(nextLesson)}
                    className="group rounded-md border bg-card px-4 py-3 text-right transition-colors hover:border-primary/40 sm:col-start-2"
                  >
                    <span className="flex items-center justify-end gap-1 text-xs text-muted-foreground">
                      {t("learn.next")}
                      <ChevronRight className="h-3.5 w-3.5" aria-hidden />
                    </span>
                    <span className="mt-1 line-clamp-2 block text-sm font-medium text-foreground group-hover:text-primary">
                      {nextLesson.title}
                    </span>
                  </Link>
                )}
              </nav>
            )}
          </footer>
        </article>
      </div>

      {cleanedContent && <LessonToC content={cleanedContent} className="hidden xl:flex" />}
    </div>
  );
}
