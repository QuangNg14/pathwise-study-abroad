"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, Compass } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { pillarsApi } from "@/lib/pillars-api";
import { PILLAR_STAGES } from "@/lib/pillars";
import { useI18n } from "@/lib/i18n";

export function PillarHub() {
  const { t } = useI18n();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["pillars"],
    queryFn: pillarsApi.list,
    staleTime: 5 * 60_000,
  });

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <header className="flex h-14 shrink-0 items-center border-b bg-card px-6">
        <div className="flex items-center gap-2">
          <Compass className="h-4 w-4 text-primary" />
          <h1 className="text-sm font-semibold">{t("pillar.hubTitle")}</h1>
        </div>
      </header>
      <main className="flex-1 overflow-y-auto p-6">
        <p className="mb-6 max-w-3xl text-sm text-muted-foreground">{t("pillar.hubSubtitle")}</p>
        {isError && <p className="text-sm text-destructive">{t("pillar.loadError")}</p>}
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {isLoading &&
            Array.from({ length: 6 }, (_, i) => <Skeleton key={i} className="h-40 rounded-xl" />)}
          {data?.pillars.map((p) => (
            <Link key={p.slug} href={`/pillars/${p.slug}`} className="group">
              <Card className="flex h-full flex-col gap-3 p-5 transition-colors group-hover:border-primary/40">
                <div>
                  <h2 className="text-base font-semibold">{t(`pillar.name.${p.slug}`)}</h2>
                  <p className="mt-1 text-xs leading-relaxed text-muted-foreground">
                    {t(`pillar.blurb.${p.slug}`)}
                  </p>
                </div>
                <ol className="mt-auto grid grid-cols-4 gap-1 text-center">
                  {PILLAR_STAGES.map((stage) => (
                    <li key={stage} className="rounded-md bg-muted/50 px-1 py-1.5">
                      <div className="text-sm font-semibold">{p.stages[stage] ?? 0}</div>
                      <div className="text-[10px] leading-tight text-muted-foreground">
                        {t(`pillar.stage.${stage}`)}
                      </div>
                    </li>
                  ))}
                </ol>
                <div className="flex items-center justify-between text-[11px] text-muted-foreground">
                  <span>{t("pillar.entries", { n: p.entry_count })}</span>
                  <span className="inline-flex items-center gap-1">
                    <BadgeCheck className="h-3 w-3" />
                    {t("pillar.verifiedCount", { n: p.verified_count })}
                  </span>
                </div>
              </Card>
            </Link>
          ))}
        </div>
      </main>
    </div>
  );
}
