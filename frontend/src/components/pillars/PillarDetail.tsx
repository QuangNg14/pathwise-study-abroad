"use client";

import { use, useEffect } from "react";
import Link from "next/link";
import { useAuth } from "@clerk/nextjs";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Compass, PenSquare } from "lucide-react";
import { Skeleton } from "@/components/ui/skeleton";
import { rememberPillar } from "@/hooks/usePreferredPillar";
import { pillarsApi } from "@/lib/pillars-api";
import { PILLAR_SLUGS } from "@/lib/pillars";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { PillarEntryCard } from "./PillarEntryCard";

export function PillarDetail({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params);
  const { t } = useI18n();
  const { isSignedIn } = useAuth();
  useEffect(() => rememberPillar(slug), [slug]);
  const { data, isLoading, isError } = useQuery({
    queryKey: ["pillars", slug, { signedIn: !!isSignedIn }],
    queryFn: () => pillarsApi.get(slug),
    retry: false,
  });

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b bg-card px-6">
        <div className="flex min-w-0 items-center gap-3">
          <Link
            href="/pillars"
            aria-label={t("pillar.allPillars")}
            className="text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <Compass className="h-4 w-4 shrink-0 text-primary" />
          <h1 className="truncate text-sm font-semibold">{t(`pillar.name.${slug}`)}</h1>
        </div>
        {data?.can_edit && (
          <Link
            href={`/expert/pillars/${slug}`}
            className="inline-flex shrink-0 items-center gap-1.5 rounded-md border px-3 py-1.5 text-xs font-medium hover:bg-muted"
          >
            <PenSquare className="h-3.5 w-3.5" />
            {t("pillar.manage")}
          </Link>
        )}
      </header>

      <nav aria-label={t("pillar.allPillars")} className="flex shrink-0 gap-1.5 overflow-x-auto border-b px-6 py-2">
        {PILLAR_SLUGS.map((s) => (
          <Link
            key={s}
            href={`/pillars/${s}`}
            aria-current={s === slug ? "page" : undefined}
            className={cn(
              "whitespace-nowrap rounded-full px-3 py-1 text-xs transition-colors",
              s === slug ? "bg-primary text-primary-foreground" : "bg-muted/60 text-muted-foreground hover:text-foreground"
            )}
          >
            {t(`pillar.name.${s}`)}
          </Link>
        ))}
      </nav>

      <main className="flex-1 overflow-y-auto p-6">
        {isError && <p className="text-sm text-muted-foreground">{t("pillar.notFound")}</p>}
        {isLoading && (
          <div className="grid gap-4 lg:grid-cols-2 2xl:grid-cols-4">
            {Array.from({ length: 4 }, (_, i) => (
              <Skeleton key={i} className="h-64 rounded-xl" />
            ))}
          </div>
        )}
        {data && (
          <div className="grid gap-6 lg:grid-cols-2 2xl:grid-cols-4">
            {data.stages.map(({ stage, entries }, i) => (
              <section key={stage} aria-labelledby={`stage-${stage}`} className="space-y-3">
                <div>
                  <h2 id={`stage-${stage}`} className="flex items-center gap-2 text-sm font-semibold">
                    <span className="flex h-5 w-5 items-center justify-center rounded-full bg-primary/10 text-[11px] text-primary">
                      {i + 1}
                    </span>
                    {t(`pillar.stage.${stage}`)}
                  </h2>
                  <p className="mt-0.5 text-xs text-muted-foreground">{t(`pillar.stageHint.${stage}`)}</p>
                </div>
                {entries.length === 0 ? (
                  <p className="rounded-md border border-dashed px-3 py-4 text-xs text-muted-foreground">
                    {t("pillar.empty")}
                  </p>
                ) : (
                  entries.map((entry) => <PillarEntryCard key={entry.id} entry={entry} />)
                )}
              </section>
            ))}
          </div>
        )}
      </main>
    </div>
  );
}
