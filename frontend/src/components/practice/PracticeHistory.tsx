"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";

import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { apiErrorMessage, mockInterviewApi } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { toHistoryRows } from "@/lib/mock-history";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";

export function PracticeHistory() {
  const { locale, t } = useI18n();
  const dateLocale = locale === "vi" ? "vi-VN" : "en-US";

  const sessions = useQuery({
    queryKey: queryKeys.mockInterview.sessions,
    queryFn: mockInterviewApi.listSessions,
  });
  const { data: tracks } = useQuery({
    queryKey: queryKeys.mockInterview.tracks,
    queryFn: mockInterviewApi.listTracks,
  });

  const trackTitle = (slug: string) => tracks?.find((tr) => tr.slug === slug)?.title ?? slug;
  const rows = toHistoryRows(sessions.data ?? []);

  return (
    <div className="mx-auto w-full max-w-5xl px-6 py-10 lg:px-10 lg:py-12">
      <Link
        href="/practice"
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground mb-4 transition-colors"
      >
        {t("practice.track.allTracks")}
      </Link>
      <h1 className="text-4xl font-bold tracking-tight leading-[1.05] mb-3">
        {t("practice.history.title")}
      </h1>
      <p className="text-base text-muted-foreground mb-8">{t("practice.history.subtitle")}</p>

      {sessions.isLoading ? (
        <div className="space-y-3">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </div>
      ) : sessions.isError ? (
        <div
          role="alert"
          className="rounded-lg border border-destructive/30 bg-destructive/5 px-4 py-3 text-sm"
        >
          <p className="font-medium">{t("practice.history.loadFailed")}</p>
          <p className="text-muted-foreground">
            {apiErrorMessage(sessions.error, t("practice.session.actionFailed"))}
          </p>
          <button
            type="button"
            onClick={() => sessions.refetch()}
            className="mt-2 text-sm font-medium text-primary hover:underline"
          >
            {t("practice.session.retry")}
          </button>
        </div>
      ) : rows.length === 0 ? (
        <Card className="p-10 text-center">
          <p className="text-sm text-muted-foreground mb-3">{t("practice.history.empty")}</p>
          <Link href="/practice" className="text-sm font-medium text-primary hover:underline">
            {t("practice.history.startFirst")}
          </Link>
        </Card>
      ) : (
        <ul className="rounded-xl border bg-card divide-y overflow-hidden">
          {rows.map((row) => (
            <li key={row.id}>
              <Link
                href={row.href}
                className="flex items-center gap-4 px-5 py-4 hover:bg-muted/20 transition-colors"
              >
                <div className="min-w-0 flex-1">
                  <p className="text-sm font-medium truncate">
                    {row.problemTitle || trackTitle(row.trackSlug)}
                  </p>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {trackTitle(row.trackSlug)} ·{" "}
                    {new Date(row.startedAt).toLocaleDateString(dateLocale)}
                  </p>
                </div>
                <span
                  className={cn(
                    "inline-flex items-center px-2.5 py-0.5 rounded-full text-[10.5px] font-semibold tracking-wide",
                    row.finished ? "bg-emerald-100 text-emerald-700" : "bg-amber-100 text-amber-700"
                  )}
                >
                  {row.finished ? t("practice.history.finished") : t("practice.history.inProgress")}
                </span>
                <span className="w-14 text-right text-sm tabular-nums">
                  {row.score !== null ? `${row.score}/10` : "—"}
                </span>
                <span className="w-24 text-right text-xs font-medium text-primary">
                  {row.finished ? t("practice.history.viewReport") : t("practice.history.resume")}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
