"use client";

import Link from "next/link";
import { ArrowRight } from "lucide-react";
import { buildPrepPlan, localizePlanStep } from "@/lib/prep-plan";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type { PrepContext } from "@/types/profile";

export function PrepPlan({ context, companies }: { context: PrepContext; companies: string[] }) {
  const { locale, t } = useI18n();
  const steps = buildPrepPlan({ context, companies }).map((s) => localizePlanStep(s, locale));

  return (
    <ol className="space-y-3">
      {steps.map((s, i) => (
        <li
          key={s.id + (s.company ?? "")}
          className={cn("flex gap-4 rounded-xl border bg-card p-4", i === 0 && "border-primary/40 ring-1 ring-primary/20")}
        >
          <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-primary/10 text-sm font-semibold text-primary">
            {i + 1}
          </span>
          <div className="min-w-0 flex-1">
            {i === 0 && (
              <p className="mb-0.5 text-[11px] font-semibold uppercase tracking-wide text-primary">
                {t("plan.next")}
              </p>
            )}
            <p className="font-semibold">{s.title}</p>
            <p className="mt-0.5 text-sm text-muted-foreground">{s.why}</p>
            {/^https?:\/\//.test(s.href) ? (
              <a
                href={s.href}
                target="_blank"
                rel="noopener noreferrer"
                className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
              >
                {s.cta}
                <ArrowRight className="h-3.5 w-3.5" />
              </a>
            ) : (
              <Link
                href={s.href}
                className="mt-2 inline-flex items-center gap-1 text-sm font-medium text-primary hover:underline"
              >
                {s.cta}
                <ArrowRight className="h-3.5 w-3.5" />
              </Link>
            )}
          </div>
        </li>
      ))}
    </ol>
  );
}
