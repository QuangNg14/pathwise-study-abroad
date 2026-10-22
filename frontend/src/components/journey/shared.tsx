"use client";

import Link from "next/link";
import { useState } from "react";
import { Check, Copy, ShieldAlert } from "lucide-react";
import { Button } from "@/components/ui/button";
import { LEGAL_CONTACT } from "@/components/legal/LegalPage";
import { JOURNEY_GOALS, type JourneyGoal } from "@/lib/journey-api";
import { useI18n, type Locale } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** "2026-12-01" as a calendar day, formatted in UTC so server and client agree. */
export function formatDay(iso: string, locale: Locale): string {
  const day = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(day.getTime())) return iso;
  return new Intl.DateTimeFormat(locale === "vi" ? "vi-VN" : "en-US", {
    dateStyle: "medium",
    timeZone: "UTC",
  }).format(day);
}

export function GoalPicker({
  value,
  onChange,
  goals = JOURNEY_GOALS,
  name = "journey-goal",
}: {
  value: JourneyGoal | null;
  onChange: (goal: JourneyGoal) => void;
  goals?: JourneyGoal[];
  name?: string;
}) {
  const { t } = useI18n();
  return (
    <fieldset className="space-y-3">
      <legend className="sr-only">{t("journey.goalQuestion")}</legend>
      <div className="grid gap-3 sm:grid-cols-2">
        {goals.map((goal) => (
          <label
            key={goal}
            className={cn(
              "flex cursor-pointer items-start gap-3 rounded-xl border px-4 py-3 text-sm transition-colors focus-within:ring-2 focus-within:ring-primary/40",
              value === goal
                ? "border-primary bg-primary/10 ring-2 ring-primary/20"
                : "border-border bg-card hover:border-primary/40"
            )}
          >
            <input
              type="radio"
              name={name}
              value={goal}
              checked={value === goal}
              onChange={() => onChange(goal)}
              className="mt-1 h-4 w-4 accent-primary"
            />
            <span>
              <span className="block font-semibold">{t(`journey.goal.${goal}`)}</span>
              <span className="mt-0.5 block text-xs text-muted-foreground">{t(`journey.goalHint.${goal}`)}</span>
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function MinorNotice() {
  const { t } = useI18n();
  return (
    <section role="status" className="space-y-3 rounded-xl border border-amber-500/40 bg-amber-500/5 p-5">
      <h2 className="flex items-center gap-2 text-base font-semibold">
        <ShieldAlert className="h-4 w-4 text-amber-600" aria-hidden="true" />
        {t("journey.minor.title")}
      </h2>
      <p className="text-sm leading-relaxed text-muted-foreground">{t("journey.minor.body")}</p>
      <div className="flex flex-wrap items-center gap-3 text-sm">
        <Link href="/study-abroad#waitlist" className="font-medium text-primary hover:underline">
          {t("journey.minor.parentLink")}
        </Link>
        <span className="text-xs text-muted-foreground">
          {t("journey.minor.mistake", { email: LEGAL_CONTACT.supportEmail })}
        </span>
      </div>
    </section>
  );
}

export function CopyField({ id, label, value }: { id: string; label: string; value: string }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div className="space-y-1">
      <label htmlFor={id} className="text-xs font-medium text-muted-foreground">
        {label}
      </label>
      <div className="flex gap-2">
        <input
          id={id}
          readOnly
          value={value}
          onFocus={(e) => e.currentTarget.select()}
          className="h-9 min-w-0 flex-1 rounded-md border bg-muted/40 px-3 font-mono text-xs"
        />
        <Button type="button" variant="outline" size="sm" onClick={copy}>
          {copied ? (
            <Check className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
          ) : (
            <Copy className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
          )}
          {copied ? t("journey.calendar.copied") : t("journey.calendar.copy")}
        </Button>
      </div>
      <span aria-live="polite" className="sr-only">
        {copied ? t("journey.calendar.copied") : ""}
      </span>
    </div>
  );
}
