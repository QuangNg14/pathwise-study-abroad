"use client";

import { useQuery } from "@tanstack/react-query";
import { BookOpen, BriefcaseBusiness, ChevronRight, Code2, Network, Database, Landmark } from "lucide-react";
import Link from "next/link";
import { learningApi } from "@/lib/api";
import { AI_WORK_CAREER_TRACK } from "@/lib/ai-work-api";
import { queryKeys } from "@/lib/query-keys";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Progress } from "@/components/ui/progress";
import { useI18n } from "@/lib/i18n";

type Track = {
  id: string;
  slug: string;
  title: string;
  description: string;
  icon?: string | null;
  career_track?: string;
  total_lessons: number;
  completed_lessons: number;
};

// The learning areas. Each track is placed into an area by slug; anything
// unmatched falls through to a heuristic so new tracks still appear.
const AREAS: { key: "software" | "coding" | "data" | "finance" | "aiWork"; icon: React.ReactNode; slugs: string[] }[] = [
  {
    key: "software",
    icon: <Network className="h-4 w-4" />,
    slugs: ["system-design", "swe-behavioral", "pm-behavioral"],
  },
  {
    key: "coding",
    icon: <Code2 className="h-4 w-4" />,
    slugs: ["swe-coding-patterns"],
  },
  {
    key: "data",
    icon: <Database className="h-4 w-4" />,
    slugs: ["data-engineering-science", "ds-ml"],
  },
  {
    key: "finance",
    icon: <Landmark className="h-4 w-4" />,
    slugs: ["finance-ib", "finance-interviews"],
  },
  {
    key: "aiWork",
    icon: <BriefcaseBusiness className="h-4 w-4" />,
    slugs: [],
  },
];

function areaFor(track: Track): string {
  // Shown only while the ai_work pillar is on for the caller (the API omits it otherwise).
  if (track.career_track === AI_WORK_CAREER_TRACK) return "aiWork";
  for (const a of AREAS) {
    if (a.slugs.includes(track.slug)) return a.key;
  }
  const s = `${track.slug} ${track.title}`.toLowerCase();
  if (/finance|invest|banking|ib\b/.test(s)) return "finance";
  if (/data|ml|machine|analytics|engineering & science/.test(s)) return "data";
  if (/coding|algorithm|dsa|leetcode|pattern/.test(s)) return "coding";
  return "software";
}

export function LearningTracksGrid() {
  const { t } = useI18n();
  const { data: tracks, isLoading, isError, error } = useQuery({
    queryKey: queryKeys.learning.tracks,
    queryFn: learningApi.listTracks,
  });

  if (isLoading) {
    return (
      <div className="space-y-8">
        {Array.from({ length: 2 }).map((_, s) => (
          <div key={s} className="space-y-3">
            <Skeleton className="h-5 w-48" />
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {Array.from({ length: 3 }).map((_, i) => (
                <Card key={i} className="space-y-3 p-5">
                  <Skeleton className="h-5 w-24" />
                  <Skeleton className="h-3 w-full" />
                  <Skeleton className="h-2 w-full" />
                </Card>
              ))}
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (isError) {
    return (
      <Card className="flex flex-col items-center justify-center border-dashed py-20">
        <p className="text-sm font-medium text-destructive">{t("learn.tracksLoadFailed")}</p>
        <p className="mt-1 text-xs text-muted-foreground">
          {error instanceof Error ? error.message : t("learn.unknownError")}
        </p>
      </Card>
    );
  }

  const list = (tracks ?? []) as Track[];
  if (list.length === 0) {
    return (
      <Card className="flex flex-col items-center justify-center border-dashed py-20">
        <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-xl bg-muted">
          <BookOpen className="h-6 w-6 text-muted-foreground" />
        </div>
        <p className="text-sm font-medium">{t("learn.noTracks")}</p>
      </Card>
    );
  }

  const byArea: Record<string, Track[]> = {};
  for (const track of list) {
    const k = areaFor(track);
    (byArea[k] ??= []).push(track);
  }

  return (
    <div className="space-y-10">
      {AREAS.filter((a) => (byArea[a.key]?.length ?? 0) > 0).map((area) => (
        <section key={area.key}>
          <div className="mb-4 flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-primary/10 text-primary">
              {area.icon}
            </div>
            <div>
              <h2 className="text-base font-bold tracking-tight">{t(`learn.area.${area.key}.title`)}</h2>
              <p className="text-xs text-muted-foreground">{t(`learn.area.${area.key}.blurb`)}</p>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {byArea[area.key].map((track) => (
              <TrackCard key={track.id} track={track} />
            ))}
          </div>
        </section>
      ))}
    </div>
  );
}

function TrackCard({ track }: { track: Track }) {
  const { t } = useI18n();
  const pct = track.total_lessons > 0 ? Math.round((track.completed_lessons / track.total_lessons) * 100) : 0;
  return (
    <Link href={`/learn/${track.slug}`}>
      <Card className="group h-full cursor-pointer p-5 transition-colors hover:border-primary/50">
        <div className="mb-3 flex items-start justify-between">
          <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-primary/10 text-lg text-primary">
            {track.icon || <BookOpen className="h-5 w-5" />}
          </div>
          <ChevronRight className="h-4 w-4 text-muted-foreground opacity-0 transition-opacity group-hover:opacity-100" />
        </div>
        <h3 className="mb-1 text-sm font-semibold">{track.title}</h3>
        <p className="mb-4 line-clamp-2 text-xs text-muted-foreground">{track.description}</p>
        <div className="space-y-1.5">
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span>{t("learn.lessonsDone", { done: track.completed_lessons, total: track.total_lessons })}</span>
            <span>{pct}%</span>
          </div>
          <Progress value={pct} className="h-1.5" aria-label={t("learn.progressAria", { title: track.title })} />
        </div>
      </Card>
    </Link>
  );
}
