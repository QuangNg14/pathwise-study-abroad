"use client";

import { Badge } from "@/components/ui/badge";
import { useI18n, type Locale } from "@/lib/i18n";
import { translateEnum } from "@/lib/i18n-dict";

const TYPE_STYLES: Record<string, string> = {
  coding: "bg-teal-100 text-teal-800 border-teal-200",
  behavioral: "bg-amber-100 text-amber-800 border-amber-200",
  system_design: "bg-purple-100 text-purple-800 border-purple-200",
  sql: "bg-emerald-100 text-emerald-800 border-emerald-200",
};

const DIFFICULTY_STYLES: Record<string, string> = {
  easy: "bg-emerald-50 text-emerald-700 border-emerald-200",
  medium: "bg-amber-50 text-amber-700 border-amber-200",
  hard: "bg-red-50 text-red-700 border-red-200",
};

/** Colour classes for a difficulty pill; neutral for unknown values. */
export function difficultyClass(difficulty: string): string {
  return DIFFICULTY_STYLES[difficulty.toLowerCase()] ?? "bg-slate-50 text-slate-600 border-slate-200";
}

/** "medium" -> "Medium", so pills read as a level rather than a raw enum. */
export function difficultyLabel(difficulty: string, locale: Locale = "en"): string {
  const d = difficulty.trim();
  if (!d) return d;
  return translateEnum(locale, "questions.difficulty", d.toLowerCase(), d[0].toUpperCase() + d.slice(1).toLowerCase());
}

interface QuestionTypeBadgeProps {
  type: string;
  difficulty?: string;
  className?: string;
}

export function QuestionTypeBadge({
  type,
  difficulty,
  className = "",
}: QuestionTypeBadgeProps) {
  const typeStyle =
    TYPE_STYLES[type] ??
    "bg-slate-100 text-slate-700 border-slate-200";
  const { locale, t } = useI18n();
  const label = translateEnum(locale, "questions.type", type, type.replace(/_/g, " "));

  return (
    <div className={`flex items-center gap-1.5 ${className}`}>
      <Badge
        variant="outline"
        title={t("questions.questionType")}
        className={`cursor-default text-[10px] font-semibold tracking-wide uppercase ${typeStyle}`}
      >
        {label}
      </Badge>
      {difficulty && (
        <Badge
          variant="outline"
          title={t("questions.difficulty")}
          className={`cursor-default text-[10px] font-medium ${difficultyClass(difficulty)}`}
        >
          {difficultyLabel(difficulty, locale)}
        </Badge>
      )}
    </div>
  );
}
