"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Loader2, PenSquare } from "lucide-react";
import { Card } from "@/components/ui/card";
import { adminApi } from "@/lib/api";
import { editablePillars } from "@/lib/pillars";
import { useI18n } from "@/lib/i18n";

export function ExpertPillarIndex() {
  const { t } = useI18n();
  const me = useQuery({ queryKey: ["admin-me"], queryFn: adminApi.me, staleTime: 5 * 60_000 });
  const pillars = editablePillars(me.data?.roles ?? []);

  return (
    <div className="container mx-auto max-w-4xl space-y-5 px-6 py-8">
      <div>
        <h1 className="text-2xl font-bold tracking-tight">{t("community.expert.title")}</h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("community.expert.subtitle")}</p>
      </div>
      {me.isLoading && <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />}
      {me.data && pillars.length === 0 && (
        <Card className="p-6 text-sm text-muted-foreground">{t("community.expert.notExpert")}</Card>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        {pillars.map((slug) => (
          <Link key={slug} href={`/expert/pillars/${slug}`}>
            <Card className="flex items-center justify-between p-4 transition-colors hover:border-primary/40">
              <span className="text-sm font-semibold">{t(`pillar.name.${slug}`)}</span>
              <PenSquare className="h-4 w-4 text-muted-foreground" />
            </Card>
          </Link>
        ))}
      </div>
    </div>
  );
}
