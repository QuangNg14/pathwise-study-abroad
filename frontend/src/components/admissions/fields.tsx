"use client";

import { useId } from "react";

import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { charCount, GRADE_LEVELS } from "@/lib/admissions-api";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";

/** Text field with a live Common App character counter linked via aria-describedby. */
export function CharField({
  label,
  value,
  onChange,
  max,
  help,
  multiline = false,
  required = false,
  optional = false,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  max: number;
  help?: string;
  multiline?: boolean;
  required?: boolean;
  optional?: boolean;
}) {
  const { t } = useI18n();
  const id = useId();
  const n = charCount(value);
  const over = n > max;
  const describedBy = [help ? `${id}-help` : null, `${id}-count`].filter(Boolean).join(" ");
  const shared = {
    id,
    value,
    required,
    "aria-invalid": over || undefined,
    "aria-describedby": describedBy,
    className: cn(over && "border-destructive focus-visible:ring-destructive"),
  };

  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label} {optional && <span className="font-normal text-muted-foreground">{t("admissions.optional")}</span>}
      </label>
      {multiline ? (
        <Textarea {...shared} rows={3} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <Input {...shared} onChange={(e) => onChange(e.target.value)} />
      )}
      <div className="flex items-start justify-between gap-3 text-xs">
        {help ? (
          <p id={`${id}-help`} className="text-muted-foreground">
            {help}
          </p>
        ) : (
          <span />
        )}
        <p
          id={`${id}-count`}
          className={cn("shrink-0 tabular-nums", over ? "font-medium text-destructive" : "text-muted-foreground")}
        >
          {over
            ? t("admissions.counterOver", { n, max, over: n - max })
            : t("admissions.counter", { n, max })}
        </p>
      </div>
    </div>
  );
}

export function GradePicker({
  value,
  onChange,
}: {
  value: number[];
  onChange: (value: number[]) => void;
}) {
  const { t } = useI18n();
  const toggle = (grade: number) =>
    onChange(
      value.includes(grade) ? value.filter((g) => g !== grade) : [...value, grade].sort((a, b) => a - b)
    );
  return (
    <fieldset className="space-y-1.5">
      <legend className="text-sm font-medium">{t("admissions.field.grades")}</legend>
      <div className="flex flex-wrap gap-3">
        {GRADE_LEVELS.map((grade) => (
          <label key={grade} className="flex items-center gap-1.5 text-sm">
            <input
              type="checkbox"
              className="h-4 w-4"
              checked={value.includes(grade)}
              onChange={() => toggle(grade)}
            />
            {t(`admissions.grade.${grade}`)}
          </label>
        ))}
      </div>
    </fieldset>
  );
}

export function NumberField({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
}: {
  label: string;
  value: number | null;
  onChange: (value: number | null) => void;
  min: number;
  max: number;
  step?: number;
}) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <Input
        id={id}
        type="number"
        inputMode="decimal"
        min={min}
        max={max}
        step={step}
        value={value ?? ""}
        onChange={(e) => {
          const raw = e.target.value;
          onChange(raw === "" ? null : Number(raw));
        }}
      />
    </div>
  );
}

export function SelectField<T extends string>({
  label,
  value,
  onChange,
  options,
  help,
}: {
  label: string;
  value: T;
  onChange: (value: T) => void;
  options: { value: T; label: string }[];
  help?: string;
}) {
  const id = useId();
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      <select
        id={id}
        value={value}
        aria-describedby={help ? `${id}-help` : undefined}
        onChange={(e) => onChange(e.target.value as T)}
        className="flex h-9 w-full rounded-md border border-input bg-background px-3 py-1 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
      >
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
      {help && (
        <p id={`${id}-help`} className="text-xs text-muted-foreground">
          {help}
        </p>
      )}
    </div>
  );
}
