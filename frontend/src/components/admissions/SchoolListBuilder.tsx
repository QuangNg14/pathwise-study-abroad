"use client";

import { useMutation } from "@tanstack/react-query";
import { ExternalLink, Info } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  BUDGET_BANDS,
  DESTINATIONS,
  GPA_BANDS,
  SCHOOL_BANDS,
  admissionsApi,
  errorKey,
  type BudgetBand,
  type ExamScores,
  type GpaBand,
  type Rule,
  type SchoolListResult,
  type SuggestedSchool,
} from "@/lib/admissions-api";
import { useI18n } from "@/lib/i18n";
import type { TranslateKey, TranslateVars } from "@/lib/i18n-dict";
import { cn } from "@/lib/utils";

import { NumberField, SelectField } from "./fields";
import { GateBanner, useAdmissionsStatus } from "./GateBanner";

type T = (key: TranslateKey, vars?: TranslateVars) => string;

const BAND_STYLE: Record<string, string> = {
  reach: "border-rose-500/30 bg-rose-500/5",
  target: "border-sky-500/30 bg-sky-500/5",
  likely: "border-emerald-500/30 bg-emerald-500/5",
  unrated: "border-border",
};

const TESTS: { key: keyof ExamScores; min: number; max: number; step: number }[] = [
  { key: "sat", min: 400, max: 1600, step: 10 },
  { key: "act", min: 1, max: 36, step: 1 },
  { key: "ielts", min: 0, max: 9, step: 0.5 },
  { key: "toefl", min: 0, max: 120, step: 1 },
  { key: "duolingo", min: 10, max: 160, step: 5 },
];

function usd(value: number, locale: string): string {
  return new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US", {
    style: "currency",
    currency: "USD",
    maximumFractionDigits: 0,
  }).format(value);
}

function countryName(code: string, t: T): string {
  const key = `admissions.country.${code}`;
  const label = t(key);
  return label === key ? code : label;
}

function safeHref(url: string | null): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null;
}

function ruleText(rule: Rule, t: T, locale: string): string {
  const vars: TranslateVars = {};
  for (const [name, value] of Object.entries(rule.params)) {
    if (name === "tier") vars[name] = t(`admissions.tier.${value}`);
    else if (name === "band" || name === "from" || name === "to") vars[name] = t(`admissions.band.${value}`);
    else if (name === "gpa_band") vars[name] = t(`admissions.schools.gpa.${value}`);
    else if (name === "test") vars[name] = t(`admissions.schools.${value}`);
    else if ((name === "usd" || name === "budget") && typeof value === "number") vars[name] = usd(value, locale);
    else vars[name] = value;
  }
  return t(`admissions.rule.${rule.code}`, vars);
}

function RuleList({ rules, t, locale }: { rules: Rule[]; t: T; locale: string }) {
  return (
    <ul className="list-disc space-y-1 pl-5 text-sm">
      {rules.map((rule, i) => (
        <li key={`${rule.code}-${i}`}>{ruleText(rule, t, locale)}</li>
      ))}
    </ul>
  );
}

export function SchoolListBuilder() {
  const { t, locale } = useI18n();
  const { data: status } = useAdmissionsStatus();
  const [gpa, setGpa] = useState<GpaBand>("8_to_9");
  const [budget, setBudget] = useState<BudgetBand>("30k_50k");
  const [scores, setScores] = useState<ExamScores>({});
  const [countries, setCountries] = useState<string[]>(["US"]);
  const [fields, setFields] = useState("");
  const [error, setError] = useState<string | null>(null);

  const suggest = useMutation({
    mutationFn: admissionsApi.suggestSchools,
    onSuccess: () => setError(null),
    onError: (err) => setError(errorKey(err)),
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const testScores = Object.fromEntries(
      Object.entries(scores).filter(([, v]) => v !== undefined && v !== null)
    ) as ExamScores;
    suggest.mutate({
      gpa_band: gpa,
      budget_band: budget,
      test_scores: Object.keys(testScores).length ? testScores : undefined,
      countries,
      intended_fields: fields
        .split(",")
        .map((f) => f.trim())
        .filter((f) => f.length >= 2)
        .slice(0, 5),
    });
  };
  const toggleCountry = (code: string) =>
    setCountries((c) => (c.includes(code) ? c.filter((x) => x !== code) : [...c, code]));

  return (
    <div className="space-y-6">
      <GateBanner status={status} />
      <Card className="p-5">
        <form onSubmit={submit} className="space-y-5" aria-labelledby="school-form-heading">
          <h2 id="school-form-heading" className="text-lg font-semibold">
            {t("admissions.schools.formHeading")}
          </h2>
          <div className="grid gap-4 sm:grid-cols-2">
            <SelectField<GpaBand>
              label={t("admissions.schools.gpa")}
              help={t("admissions.schools.gpaHelp")}
              value={gpa}
              onChange={setGpa}
              options={GPA_BANDS.map((b) => ({ value: b, label: t(`admissions.schools.gpa.${b}`) }))}
            />
            <SelectField<BudgetBand>
              label={t("admissions.schools.budget")}
              value={budget}
              onChange={setBudget}
              options={BUDGET_BANDS.map((b) => ({ value: b, label: t(`admissions.schools.budget.${b}`) }))}
            />
          </div>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">
              {t("admissions.schools.tests")}{" "}
              <span className="font-normal text-muted-foreground">{t("admissions.optional")}</span>
            </legend>
            <div className="grid gap-3 sm:grid-cols-5">
              {TESTS.map((test) => (
                <NumberField
                  key={test.key}
                  label={t(`admissions.schools.${test.key}`)}
                  value={scores[test.key] ?? null}
                  onChange={(v) => setScores((s) => ({ ...s, [test.key]: v ?? undefined }))}
                  min={test.min}
                  max={test.max}
                  step={test.step}
                />
              ))}
            </div>
          </fieldset>
          <fieldset className="space-y-2">
            <legend className="text-sm font-medium">{t("admissions.schools.countries")}</legend>
            <p className="text-xs text-muted-foreground">{t("admissions.schools.countriesHelp")}</p>
            <div className="flex flex-wrap gap-3">
              {DESTINATIONS.map((code) => (
                <label key={code} className="flex items-center gap-1.5 text-sm">
                  <input
                    type="checkbox"
                    className="h-4 w-4"
                    checked={countries.includes(code)}
                    onChange={() => toggleCountry(code)}
                  />
                  {t(`admissions.country.${code}`)}
                </label>
              ))}
            </div>
          </fieldset>
          <div className="space-y-1.5">
            <label htmlFor="intended-fields" className="text-sm font-medium">
              {t("admissions.schools.fields")}
            </label>
            <Input
              id="intended-fields"
              value={fields}
              maxLength={420}
              aria-describedby="intended-fields-help"
              onChange={(e) => setFields(e.target.value)}
            />
            <p id="intended-fields-help" className="text-xs text-muted-foreground">
              {t("admissions.schools.fieldsHelp")}
            </p>
          </div>
          <Button type="submit" disabled={!status?.can_write || suggest.isPending}>
            {suggest.isPending ? t("admissions.schools.submitting") : t("admissions.schools.submit")}
          </Button>
          {error && (
            <p role="alert" className="text-sm text-destructive">
              {t(error)}
            </p>
          )}
        </form>
      </Card>

      <div aria-live="polite">{suggest.data && <Results result={suggest.data} t={t} locale={locale} />}</div>
    </div>
  );
}

function Results({ result, t, locale }: { result: SchoolListResult; t: T; locale: string }) {
  return (
    <div className="space-y-6">
      <section
        aria-labelledby="school-notes-heading"
        className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-4"
      >
        <h2 id="school-notes-heading" className="flex items-center gap-2 text-sm font-semibold">
          <Info className="h-4 w-4" aria-hidden /> {t("admissions.schools.notes")}
        </h2>
        <div className="mt-2">
          <RuleList rules={result.notes} t={t} locale={locale} />
        </div>
      </section>
      <div className="grid gap-4 sm:grid-cols-2">
        <section aria-labelledby="profile-rules-heading">
          <h2 id="profile-rules-heading" className="mb-2 text-sm font-semibold">
            {t("admissions.schools.profileRules")}
          </h2>
          <RuleList rules={result.profile_rules} t={t} locale={locale} />
        </section>
        <section aria-labelledby="list-rules-heading">
          <h2 id="list-rules-heading" className="mb-2 text-sm font-semibold">
            {t("admissions.schools.listRules")}
          </h2>
          <RuleList rules={result.list_rules} t={t} locale={locale} />
        </section>
      </div>
      {result.truncated && <p className="text-sm text-muted-foreground">{t("admissions.schools.truncated")}</p>}
      {result.schools.length === 0 ? (
        <p className="text-sm text-muted-foreground">{t("admissions.schools.empty")}</p>
      ) : (
        SCHOOL_BANDS.map((band) => {
          const schools = result.schools.filter((s) => s.band === band);
          if (schools.length === 0) return null;
          return (
            <section key={band} aria-labelledby={`band-${band}`} className="space-y-3">
              <div>
                <h2 id={`band-${band}`} className="text-lg font-semibold">
                  {t(`admissions.band.${band}`)} ({schools.length})
                </h2>
                <p className="text-sm text-muted-foreground">{t(`admissions.bandHelp.${band}`)}</p>
              </div>
              <ul className="space-y-3">
                {schools.map((school) => (
                  <li key={school.institution_id}>
                    <SchoolCard school={school} t={t} locale={locale} />
                  </li>
                ))}
              </ul>
            </section>
          );
        })
      )}
    </div>
  );
}

function SchoolCard({ school, t, locale }: { school: SuggestedSchool; t: T; locale: string }) {
  const facts = [
    school.cost_of_attendance_usd !== null &&
      t("admissions.schools.coa", { usd: usd(school.cost_of_attendance_usd, locale) }),
    school.admission_rate !== null &&
      t("admissions.schools.admitRate", { pct: Math.round(school.admission_rate * 1000) / 10 }),
    school.size !== null &&
      t("admissions.schools.size", { n: new Intl.NumberFormat(locale === "vi" ? "vi-VN" : "en-US").format(school.size) }),
  ].filter(Boolean) as string[];
  const website = safeHref(school.website);
  const source = safeHref(school.source_url);

  return (
    <Card className={cn("p-4", BAND_STYLE[school.band])}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h3 className="font-semibold">{school.name}</h3>
          <p className="text-xs text-muted-foreground">
            {[school.city, countryName(school.country, t)].filter(Boolean).join(", ")}
            {school.verified_at && ` | ${t("admissions.schools.verified", { date: school.verified_at })}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Badge variant="outline" title={t("admissions.schools.aidLabel")}>
            <span className="sr-only">{t("admissions.schools.aidLabel")}: </span>
            {t(`admissions.aid.${school.intl_aid_policy}`)}
          </Badge>
          <Badge variant={school.affordability === "over_budget" ? "destructive" : "secondary"}>
            {t(`admissions.afford.${school.affordability}`)}
          </Badge>
        </div>
      </div>
      {facts.length > 0 && <p className="mt-2 text-sm">{facts.join(" | ")}</p>}
      {school.matched_programs.length > 0 && (
        <p className="mt-1 text-sm">
          {t("admissions.schools.programs", { names: school.matched_programs.join(", ") })}
        </p>
      )}
      <details className="mt-3">
        <summary className="cursor-pointer text-sm font-medium">
          {t("admissions.schools.rulesFired", { n: school.rules.length })}
        </summary>
        <div className="mt-2">
          <RuleList rules={school.rules} t={t} locale={locale} />
        </div>
      </details>
      <div className="mt-3 flex flex-wrap gap-4 text-sm">
        {website && (
          <a href={website} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 underline">
            {t("admissions.schools.website")} <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        )}
        {source && (
          <a href={source} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 underline">
            {t("admissions.schools.source")} <ExternalLink className="h-3 w-3" aria-hidden />
          </a>
        )}
      </div>
    </Card>
  );
}
