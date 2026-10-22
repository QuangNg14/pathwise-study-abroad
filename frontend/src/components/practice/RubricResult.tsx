"use client";

import { CheckCircle2, CircleAlert, PenLine } from "lucide-react";
import { Card } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import type { RubricGradeResult, RubricInfo } from "@/lib/ai-work-api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

function NoteList({ title, items }: { title: string; items: string[] }) {
  if (!items.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h4>
      <ul className="list-disc space-y-1 pl-5">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

/** The rubric a lab is graded against: criteria and their maximum points. */
export function RubricSummary({ rubric }: { rubric: RubricInfo }) {
  const { locale, t } = useI18n();
  return (
    <Card className="mb-6 p-5">
      <h3 className="text-sm font-semibold">{t("practice.lab.rubricTitle")}</h3>
      <p className="mt-1 text-xs text-muted-foreground">
        {t("practice.lab.rubricMeta", {
          id: rubric.rubric_id,
          version: rubric.version,
          threshold: rubric.pass_threshold,
        })}
      </p>
      <ul className="mt-3 space-y-1.5 text-sm">
        {rubric.criteria.map((c) => (
          <li key={c.key} className="flex items-center justify-between gap-3">
            <span>{locale === "vi" ? c.label_vi : c.label_en}</span>
            <span className="shrink-0 text-xs text-muted-foreground">
              {t("practice.lab.points", { n: c.max_score })}
            </span>
          </li>
        ))}
      </ul>
      {rubric.is_writing && (
        <p className="mt-3 flex items-start gap-2 text-xs text-muted-foreground">
          <PenLine className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {t("practice.lab.writingNote")}
        </p>
      )}
    </Card>
  );
}

/** Per-criterion bars, total /100, pass or fail and the rubric version of one graded submission. */
export function RubricResult({ result }: { result: RubricGradeResult }) {
  const { locale, t } = useI18n();
  return (
    <Card className="p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-semibold">{t("practice.lab.resultTitle")}</h3>
          <p className="mt-0.5 text-xs text-muted-foreground">
            {t("practice.lab.version", { id: result.rubric_id, version: result.rubric_version })}
          </p>
        </div>
        <div className="text-right">
          <p className="text-2xl font-bold tabular-nums">
            {t("practice.lab.total", { n: result.total_score })}
          </p>
          <p
            className={cn(
              "mt-1 inline-flex items-center gap-1 rounded-sm px-2 py-0.5 text-xs font-medium",
              result.passed
                ? "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400"
                : "bg-amber-100 text-amber-700 dark:bg-amber-900/30 dark:text-amber-400",
            )}
          >
            {result.passed ? (
              <CheckCircle2 className="h-3.5 w-3.5" aria-hidden />
            ) : (
              <CircleAlert className="h-3.5 w-3.5" aria-hidden />
            )}
            {result.passed ? t("practice.lab.passed") : t("practice.lab.notPassed")}
          </p>
          <p className="mt-1 text-[11px] text-muted-foreground">
            {t("practice.lab.passMark", { n: result.pass_threshold })}
          </p>
        </div>
      </div>

      <ul className="mt-5 space-y-4">
        {result.criteria.map((c) => {
          const label = locale === "vi" ? c.label_vi : c.label_en;
          return (
            <li key={c.key}>
              <div className="mb-1 flex items-center justify-between gap-3 text-sm">
                <span className="font-medium">{label}</span>
                <span className="shrink-0 tabular-nums text-muted-foreground">
                  {t("practice.lab.criterionScore", { score: c.score, max: c.max_score })}
                </span>
              </div>
              <Progress
                value={c.max_score > 0 ? (c.score / c.max_score) * 100 : 0}
                className="h-1.5"
                aria-label={label}
              />
              {c.comment && <p className="mt-1.5 text-xs text-muted-foreground">{c.comment}</p>}
            </li>
          );
        })}
      </ul>

      <div className="mt-5 space-y-4 text-sm leading-relaxed">
        <NoteList title={t("practice.problem.strengths")} items={result.strengths} />
        <NoteList title={t("practice.problem.improvements")} items={result.improvements} />
      </div>

      {result.is_writing && (
        <p className="mt-5 flex items-start gap-2 rounded-md border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
          <PenLine className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
          {t("practice.lab.writingNote")}
        </p>
      )}
    </Card>
  );
}
