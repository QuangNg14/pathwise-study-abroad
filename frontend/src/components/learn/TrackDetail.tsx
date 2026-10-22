"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, BookOpen, CheckCircle2, ChevronRight, Circle, FlaskConical, Lock, LockOpen } from "lucide-react";
import Link from "next/link";
import { learningApi } from "@/lib/api";
import { AI_WORK_CAREER_TRACK, aiWorkApi, type CourseTrackDetail } from "@/lib/ai-work-api";
import { queryKeys } from "@/lib/query-keys";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Progress } from "@/components/ui/progress";
import { Button } from "@/components/ui/button";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { CourseLocked } from "@/components/learn/CourseLocked";
import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n";

function CourseLabs({ slug, hasAccess }: { slug: string; hasAccess: boolean }) {
  const { t } = useI18n();
  const { data: labs, isLoading } = useQuery({
    queryKey: queryKeys.practice.problems(slug),
    queryFn: () => aiWorkApi.listLabs(slug),
  });

  return (
    <section className="mt-8">
      <div className="mb-3 flex items-center gap-2">
        <FlaskConical className="h-4 w-4 text-primary" aria-hidden />
        <h2 className="text-sm font-semibold">{t("learn.course.labs")}</h2>
      </div>
      <p className="mb-3 text-xs text-muted-foreground">{t("learn.course.labsBlurb")}</p>
      {isLoading ? (
        <Skeleton className="h-24 w-full" />
      ) : !labs?.length ? (
        <Card className="border-dashed px-4 py-6 text-center text-sm text-muted-foreground">
          {t("learn.course.labsEmpty")}
        </Card>
      ) : (
        <Card className="divide-y overflow-hidden">
          {labs.map((lab) => (
            <Link
              key={lab.id}
              href={`/practice/${lab.id}`}
              className="flex items-center gap-3 px-4 py-3 text-sm transition-colors hover:bg-muted/50"
            >
              {lab.is_free || hasAccess ? (
                <FlaskConical className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              ) : (
                <Lock className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
              )}
              <span className="flex-1">{lab.title}</span>
              {lab.is_free ? (
                <span className="text-xs text-muted-foreground">{t("learn.course.labFree")}</span>
              ) : !hasAccess ? (
                <span className="text-xs text-muted-foreground">{t("learn.course.locked")}</span>
              ) : null}
              <ChevronRight className="h-4 w-4 shrink-0 text-muted-foreground" aria-hidden />
            </Link>
          ))}
        </Card>
      )}
    </section>
  );
}

export function TrackDetail({ slug }: { slug: string }) {
  const { t } = useI18n();
  const { data: track, isLoading, isError } = useQuery({
    queryKey: queryKeys.learning.track(slug),
    queryFn: () => learningApi.getTrack(slug),
    enabled: !!slug,
  });

  if (isLoading) {
    return (
      <div className="max-w-3xl mx-auto p-6 space-y-4">
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-3 w-full" />
        {Array.from({ length: 3 }).map((_, i) => (
          <Skeleton key={i} className="h-24 w-full" />
        ))}
      </div>
    );
  }

  if (isError || !track) {
    return (
      <div className="max-w-3xl mx-auto p-6">
        <Card className="flex flex-col items-center justify-center py-20 border-dashed">
          <p className="text-sm font-medium text-destructive">{t("learn.trackNotFound")}</p>
          <Link href="/learn" className="mt-3">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-3.5 w-3.5 mr-1.5" />
              {t("learn.backToTracks")}
            </Button>
          </Link>
        </Card>
      </div>
    );
  }

  const pct =
    track.total_lessons > 0
      ? Math.round((track.completed_lessons / track.total_lessons) * 100)
      : 0;
  // AI@Work is a course: non-free lessons open for Pro or a course pass (has_access).
  const isCourse = track.career_track === AI_WORK_CAREER_TRACK;
  const hasAccess = isCourse && (track as CourseTrackDetail).has_access === true;
  const canOpen = (isFree: boolean) => isFree || hasAccess;
  const showCourseLock = isCourse && !hasAccess && track.modules?.some((m) => !m.is_free);

  return (
    <div className="max-w-3xl mx-auto p-6">
      <BackToDashboard className="mb-3 flex w-fit text-xs lg:hidden" />
      <Link
        href="/learn"
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground mb-4 transition-colors"
      >
        <ArrowLeft className="h-3 w-3" />
        {t("learn.allTracksLink")}
      </Link>

      <div className="mb-8">
        <div className="flex items-center gap-3 mb-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10 text-primary text-lg">
            {track.icon || <BookOpen className="h-5 w-5" />}
          </div>
          <h1 className="text-xl font-bold">{track.title}</h1>
        </div>
        <p className="text-sm text-muted-foreground mb-4">{track.description}</p>
        <div className="flex items-center gap-4">
          <Progress value={pct} className="flex-1 max-w-xs" aria-label={t("learn.progressAria", { title: track.title })} />
          <span className="text-xs text-muted-foreground">
            {t("learn.lessonsPct", { done: track.completed_lessons, total: track.total_lessons, pct })}
          </span>
        </div>
      </div>

      <div className="space-y-3">
        {track.modules?.map((mod) => (
          <Card key={mod.id} className="overflow-hidden">
            <div className="p-4 border-b bg-muted/30">
              <div className="flex items-center justify-between">
                <div>
                  <h3 className="font-medium text-sm">{mod.title}</h3>
                  {mod.description && (
                    <p className="text-xs text-muted-foreground mt-0.5">
                      {mod.description}
                    </p>
                  )}
                </div>
                {!mod.is_free && !isCourse && (
                  <span className="flex items-center gap-1 text-xs text-muted-foreground">
                    <Lock className="h-3 w-3" />
                    {t("learn.pro")}
                  </span>
                )}
                {!mod.is_free && isCourse && (
                  <span className="flex shrink-0 items-center gap-1 text-xs text-muted-foreground">
                    {hasAccess ? <LockOpen className="h-3 w-3" /> : <Lock className="h-3 w-3" />}
                    {hasAccess ? t("learn.course.unlocked") : t("learn.course.locked")}
                  </span>
                )}
              </div>
            </div>
            <div className="divide-y">
              {mod.lessons?.map((lesson) => (
                <Link
                  key={lesson.id}
                  href={
                    canOpen(lesson.is_free)
                      ? `/learn/${slug}/${mod.slug}/${lesson.slug}`
                      : "#"
                  }
                  className={cn(
                    "flex items-center gap-3 px-4 py-3 text-sm transition-colors",
                    canOpen(lesson.is_free)
                      ? "hover:bg-muted/50"
                      : "cursor-not-allowed opacity-50"
                  )}
                >
                  {lesson.is_completed ? (
                    <CheckCircle2 className="h-4 w-4 text-green-500 shrink-0" />
                  ) : (
                    <Circle className="h-4 w-4 text-muted-foreground shrink-0" />
                  )}
                  <span className="flex-1">{lesson.title}</span>
                  <span className="text-xs text-muted-foreground">
                    {lesson.estimated_minutes
                      ? t("learn.minutes", { n: lesson.estimated_minutes })
                      : ""}
                  </span>
                </Link>
              ))}
            </div>
          </Card>
        ))}
      </div>

      {showCourseLock && <CourseLocked className="mt-6" />}
      {isCourse && <CourseLabs slug={slug} hasAccess={hasAccess} />}
    </div>
  );
}
