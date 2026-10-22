"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { ReactNode } from "react";
import { Loader2 } from "lucide-react";

import { cn } from "@/lib/utils";
import { useI18n } from "@/lib/i18n";
import { errorStatus } from "@/lib/apply-api";

const TABS = [
  { href: "/apply", key: "apply.nav.board" },
  { href: "/apply/recommenders", key: "apply.nav.recommenders" },
  { href: "/apply/funding", key: "apply.nav.funding" },
] as const;

export function ApplyHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  const { t } = useI18n();
  const pathname = usePathname();
  return (
    <header className="border-b bg-card px-6 pt-5">
      <div className="flex flex-wrap items-start justify-between gap-4 pb-3">
        <div>
          <h1 className="text-xl font-bold tracking-tight">{title}</h1>
          {subtitle && <p className="mt-1 max-w-2xl text-xs text-muted-foreground">{subtitle}</p>}
        </div>
        {actions}
      </div>
      <nav className="flex gap-1" aria-label={t("apply.title")}>
        {TABS.map((tab) => (
          <Link
            key={tab.href}
            href={tab.href}
            className={cn(
              "rounded-t-md border-b-2 px-4 py-2 text-sm transition-colors",
              pathname === tab.href
                ? "border-primary font-medium text-foreground"
                : "border-transparent text-muted-foreground hover:text-foreground"
            )}
          >
            {t(tab.key)}
          </Link>
        ))}
      </nav>
    </header>
  );
}

/** Loading, "not available" (pillar off or not yours) and generic error states. */
export function QueryState({ isLoading, error }: { isLoading: boolean; error: unknown }) {
  const { t } = useI18n();
  if (isLoading) {
    return (
      <div className="flex justify-center py-16 text-muted-foreground">
        <Loader2 className="h-5 w-5 animate-spin" aria-label={t("apply.loading")} />
      </div>
    );
  }
  if (!error) return null;
  const status = errorStatus(error);
  const key =
    status === 404 ? "apply.error.notFound" : status === 403 ? "apply.error.forbidden" : "apply.error.generic";
  return <p className="py-16 text-center text-sm text-muted-foreground">{t(key)}</p>;
}

export function formatDate(iso: string | null | undefined, locale: string): string {
  if (!iso) return "";
  const date = iso.length === 10 ? new Date(`${iso}T00:00:00`) : new Date(iso);
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
  }).format(date);
}

export function daysUntil(iso: string): number {
  const target = new Date(`${iso.slice(0, 10)}T00:00:00`).getTime();
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  return Math.round((target - today.getTime()) / 86400000);
}

export function countWords(text: string): number {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/).length : 0;
}

export const SELECT_CLASS =
  "h-9 rounded-md border border-input bg-background px-2 text-sm outline-none focus-visible:ring-1 focus-visible:ring-ring";
