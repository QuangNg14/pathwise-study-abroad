"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { Loader2 } from "lucide-react";
import type { ReactNode } from "react";

import { useI18n } from "@/lib/i18n";
import { studyAbroadFeaturesApi } from "@/lib/study-abroad-features";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/admissions", key: "admissions.nav.studio" },
  { href: "/admissions/schools", key: "admissions.nav.schools" },
  { href: "/parent", key: "admissions.nav.parent" },
] as const;

/** Page frame for the undergrad pillar; hides the content while the pillar is off. */
export function StudioShell({
  titleKey,
  subtitleKey,
  children,
}: {
  titleKey: string;
  subtitleKey: string;
  children: ReactNode;
}) {
  const { t } = useI18n();
  const pathname = usePathname();
  const { data, isLoading, isError } = useQuery({
    queryKey: ["journey-features"],
    queryFn: studyAbroadFeaturesApi.get,
    staleTime: 5 * 60_000,
    retry: false,
  });
  const enabled = !!data?.pillars.undergrad;

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <header className="border-b bg-card px-6 pt-5">
        <h1 className="text-xl font-bold tracking-tight">{t(titleKey)}</h1>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{t(subtitleKey)}</p>
        <nav aria-label={t("admissions.title")} className="mt-4 flex flex-wrap gap-1">
          {NAV.map((item) => {
            const active = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "rounded-t-md border-b-2 px-4 py-2 text-sm transition-colors",
                  active
                    ? "border-primary font-medium text-foreground"
                    : "border-transparent text-muted-foreground hover:text-foreground"
                )}
              >
                {t(item.key)}
              </Link>
            );
          })}
        </nav>
      </header>
      <main className="flex-1 overflow-y-auto">
        <div className="mx-auto max-w-5xl px-6 py-6">
          {isLoading ? (
            <p className="flex items-center gap-2 text-sm text-muted-foreground" role="status">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {t("admissions.loading")}
            </p>
          ) : isError ? (
            <p role="alert" className="text-sm text-destructive">
              {t("admissions.loadError")}
            </p>
          ) : enabled ? (
            children
          ) : (
            <p className="text-sm text-muted-foreground">{t("admissions.unavailable")}</p>
          )}
        </div>
      </main>
    </div>
  );
}
