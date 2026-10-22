"use client";

import Link from "next/link";
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarDays, Compass, ExternalLink, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { JourneyProfileForm } from "@/components/journey/JourneyProfileForm";
import { CopyField, MinorNotice, formatDay } from "@/components/journey/shared";
import {
  BUDGET_BANDS,
  JOURNEY_STAGES,
  calendarFeedUrl,
  journeyApi,
  journeyKeys,
  type BudgetBand,
  type JourneyProfile,
  type JourneyProfileState,
  type JourneyStage,
  type PlanStep,
} from "@/lib/journey-api";
import { useI18n } from "@/lib/i18n";

const COUNTRY_RE = /^[A-Z]{2}$/;

function intakeOptions(): string[] {
  const year = new Date().getFullYear();
  return [0, 1, 2, 3].flatMap((i) => [`spring_${year + i}`, `fall_${year + i}`]);
}

function splitList(text: string): string[] {
  return text
    .split(",")
    .map((s) => s.trim())
    .filter(Boolean);
}

export function JourneyHub() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [editingGoal, setEditingGoal] = useState(false);
  const { data, isLoading, isError, error } = useQuery({
    queryKey: journeyKeys.profile,
    queryFn: journeyApi.profile,
    retry: false,
  });

  function onSaved(state: JourneyProfileState) {
    queryClient.setQueryData(journeyKeys.profile, state);
    queryClient.invalidateQueries({ queryKey: journeyKeys.plan });
    setEditingGoal(false);
  }

  const profile = data?.profile ?? null;
  const blocked = !!profile?.is_minor && !data?.minors_allowed;

  let body;
  if (isLoading) {
    body = <Skeleton className="h-64 rounded-xl" />;
  } else if (isError || !data) {
    body =
      (error as { response?: { status?: number } } | null)?.response?.status === 404 ? (
        <p className="text-sm text-muted-foreground">
          {t("journey.unavailable")}{" "}
          <Link href="/study-abroad#waitlist" className="font-medium text-primary hover:underline">
            {t("journey.landing.join")}
          </Link>
        </p>
      ) : (
        <p role="alert" className="text-sm text-destructive">
          {t("journey.loadError")}
        </p>
      );
  } else if (blocked) {
    body = <MinorNotice />;
  } else if (!profile?.goal || editingGoal) {
    body = (
      <Card className="max-w-2xl p-6">
        <JourneyProfileForm
          initialBirthYear={profile?.birth_year ?? null}
          initialGoal={profile?.goal ?? null}
          consentGranted={data.consent}
          onSaved={onSaved}
          onBack={editingGoal ? () => setEditingGoal(false) : undefined}
        />
      </Card>
    );
  } else {
    body = <PlanView profile={profile} onChangeGoal={() => setEditingGoal(true)} />;
  }

  return (
    <div className="flex flex-1 flex-col overflow-hidden">
      <header className="flex h-14 shrink-0 items-center border-b bg-card px-6">
        <div className="flex items-center gap-2">
          <Compass className="h-4 w-4 text-primary" aria-hidden="true" />
          <h1 className="text-sm font-semibold">{t("nav.journey")}</h1>
        </div>
      </header>
      <main className="flex-1 overflow-y-auto p-6">
        <p className="mb-6 max-w-3xl text-sm text-muted-foreground">{t("journey.hub.subtitle")}</p>
        {body}
      </main>
    </div>
  );
}

function PlanView({ profile, onChangeGoal }: { profile: JourneyProfile; onChangeGoal: () => void }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const { data: plan, isLoading, isError } = useQuery({ queryKey: journeyKeys.plan, queryFn: journeyApi.plan });
  const toggle = useMutation({
    mutationFn: ({ key, done }: { key: string; done: boolean }) => journeyApi.setStep(key, done),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: journeyKeys.plan }),
  });

  if (isLoading) return <Skeleton className="h-64 rounded-xl" />;
  if (isError || !plan) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {t("journey.loadError")}
      </p>
    );
  }

  const stepLabel = (step: PlanStep) => step.title[locale];

  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="space-y-6 xl:col-span-2">
        <div className="flex flex-wrap items-center gap-3">
          <h2 className="text-lg font-semibold">
            {t("journey.goal.current", { goal: t(`journey.goal.${profile.goal}`) })}
          </h2>
          <Button variant="outline" size="sm" onClick={onChangeGoal}>
            {t("journey.goal.change")}
          </Button>
        </div>

        <Card className="p-5">
          <h3 className="mb-3 text-sm font-semibold">{t("journey.next.title")}</h3>
          {plan.next_actions.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("journey.next.empty")}</p>
          ) : (
            <ol className="space-y-2">
              {plan.next_actions.map((step, i) => (
                <li key={step.key} className="flex items-start gap-3 text-sm">
                  <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-primary/10 text-xs font-semibold text-primary">
                    {i + 1}
                  </span>
                  <span className="flex-1">{stepLabel(step)}</span>
                  {step.href && (
                    <Link href={step.href} className="text-xs font-medium text-primary hover:underline">
                      {t("journey.step.open")}
                    </Link>
                  )}
                </li>
              ))}
            </ol>
          )}
        </Card>

        <section aria-labelledby="journey-checklist" className="space-y-4">
          <h3 id="journey-checklist" className="text-sm font-semibold">
            {t("journey.checklist.title")}
          </h3>
          {plan.stages.map((stage) => (
            <Card key={stage.key} className="p-5">
              <h4 className="mb-3 text-sm font-semibold">{stage.title[locale]}</h4>
              <ul className="space-y-2">
                {stage.steps.map((step) => (
                  <li key={step.key} className="flex items-start gap-3 text-sm">
                    <input
                      id={`step-${step.key}`}
                      type="checkbox"
                      className="mt-0.5 h-4 w-4 accent-primary"
                      checked={step.done}
                      disabled={toggle.isPending}
                      onChange={(e) => toggle.mutate({ key: step.key, done: e.target.checked })}
                      aria-label={t("journey.step.markDone", { step: stepLabel(step) })}
                    />
                    <label
                      htmlFor={`step-${step.key}`}
                      className={step.done ? "flex-1 text-muted-foreground line-through" : "flex-1"}
                    >
                      {stepLabel(step)}
                    </label>
                    {step.href && (
                      <Link href={step.href} className="text-xs font-medium text-primary hover:underline">
                        {t("journey.step.open")}
                      </Link>
                    )}
                  </li>
                ))}
              </ul>
            </Card>
          ))}
          <p className="text-[11px] text-muted-foreground">{t("journey.planVersion", { v: plan.version })}</p>
        </section>
      </div>

      <div className="space-y-6">
        <Card className="p-5">
          <h3 className="mb-1 text-sm font-semibold">{t("journey.deadlines.title")}</h3>
          {plan.deadlines_source && (
            <p className="mb-3 text-xs text-muted-foreground">
              {t(plan.deadlines_source === "shortlist" ? "journey.deadlines.shortlist" : "journey.deadlines.general")}
            </p>
          )}
          {plan.deadlines.length === 0 ? (
            <p className="text-sm text-muted-foreground">{t("journey.deadlines.empty")}</p>
          ) : (
            <ul className="space-y-3">
              {plan.deadlines.map((item) => (
                <li key={item.uid} className="text-sm">
                  <div className="font-medium">{formatDay(item.date, locale)}</div>
                  <div>{item.title}</div>
                  <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                    {item.verified_at && (
                      <span>{t("journey.verifiedOn", { date: formatDay(item.verified_at, locale) })}</span>
                    )}
                    {item.source_url && (
                      <a
                        href={item.source_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-primary hover:underline"
                      >
                        {t("journey.source")}
                        <ExternalLink className="h-3 w-3" aria-hidden="true" />
                      </a>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
          <Link href="/scholarships" className="mt-4 inline-block text-xs font-medium text-primary hover:underline">
            {t("journey.deadlines.all")}
          </Link>
        </Card>
        <CalendarCard hasToken={!!profile.has_calendar_token} />
        <DetailsCard profile={profile} />
      </div>
    </div>
  );
}

function CalendarCard({ hasToken }: { hasToken: boolean }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [token, setToken] = useState<string | null>(null);
  const create = useMutation({
    mutationFn: journeyApi.calendarToken,
    onSuccess: (res) => {
      setToken(res.token);
      queryClient.invalidateQueries({ queryKey: journeyKeys.profile });
    },
  });

  return (
    <Card className="space-y-3 p-5">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        <CalendarDays className="h-4 w-4 text-primary" aria-hidden="true" />
        {t("journey.calendar.title")}
      </h3>
      <p className="text-xs leading-relaxed text-muted-foreground">{t("journey.calendar.body")}</p>
      {token && (
        <>
          <CopyField id="journey-private-ics" label={t("journey.calendar.linkLabel")} value={calendarFeedUrl(token)} />
          <p className="text-xs font-medium text-amber-700">{t("journey.calendar.shownOnce")}</p>
        </>
      )}
      <Button variant="outline" size="sm" onClick={() => create.mutate()} disabled={create.isPending}>
        {create.isPending && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
        {hasToken || token ? t("journey.calendar.regenerate") : t("journey.calendar.create")}
      </Button>
      {create.isError && (
        <p role="alert" className="text-xs text-destructive">
          {t("journey.calendar.error")}
        </p>
      )}
      <CopyField id="journey-public-ics" label={t("journey.calendar.publicLabel")} value={calendarFeedUrl()} />
    </Card>
  );
}

function DetailsCard({ profile }: { profile: JourneyProfile }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState(false);
  const [stage, setStage] = useState<JourneyStage | "">(profile.stage ?? "");
  const [countries, setCountries] = useState((profile.target_countries ?? []).join(", "));
  const [intake, setIntake] = useState(profile.intake_term ?? "");
  const [fields, setFields] = useState((profile.fields ?? []).join(", "));
  const [budget, setBudget] = useState<BudgetBand | "">(profile.budget_band ?? "");
  const [error, setError] = useState<string | null>(null);

  const save = useMutation({
    mutationFn: () =>
      journeyApi.saveProfile({
        birth_year: profile.birth_year as number,
        stage: stage || null,
        target_countries: splitList(countries).map((c) => c.toUpperCase()),
        intake_term: intake || null,
        fields: splitList(fields),
        budget_band: budget || null,
      }),
    onSuccess: (state) => {
      queryClient.setQueryData(journeyKeys.profile, state);
      setEditing(false);
    },
    onError: () => setError(t("journey.saveError")),
  });

  function intakeLabel(term: string) {
    const [season, year] = term.split("_");
    return t(season === "fall" ? "journey.intake.fall" : "journey.intake.spring", { year });
  }

  const rows: [string, string][] = [
    [t("journey.stage.label"), profile.stage ? t(`journey.stage.${profile.stage}`) : t("journey.notSet")],
    [t("journey.countries.label"), profile.target_countries?.join(", ") || t("journey.notSet")],
    [t("journey.intake.label"), profile.intake_term ? intakeLabel(profile.intake_term) : t("journey.notSet")],
    [t("journey.fields.label"), profile.fields?.join(", ") || t("journey.notSet")],
    [t("journey.budget.label"), profile.budget_band ? t(`journey.budget.${profile.budget_band}`) : t("journey.notSet")],
  ];

  if (!editing) {
    return (
      <Card className="space-y-3 p-5">
        <h3 className="text-sm font-semibold">{t("journey.details.title")}</h3>
        <dl className="space-y-2 text-xs">
          {rows.map(([label, value]) => (
            <div key={label}>
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="font-medium">{value}</dd>
            </div>
          ))}
        </dl>
        <Button variant="outline" size="sm" onClick={() => setEditing(true)}>
          {t("journey.details.edit")}
        </Button>
      </Card>
    );
  }

  const countriesValid = splitList(countries).every((c) => COUNTRY_RE.test(c.toUpperCase()));
  const selectClass = "h-9 w-full rounded-md border bg-background px-2 text-sm";
  return (
    <Card className="p-5">
      <form
        className="space-y-3"
        onSubmit={(e) => {
          e.preventDefault();
          setError(null);
          if (!countriesValid) {
            setError(t("journey.countries.invalid"));
            return;
          }
          save.mutate();
        }}
      >
        <h3 className="text-sm font-semibold">{t("journey.details.title")}</h3>
        <div className="space-y-1">
          <label htmlFor="journey-stage" className="text-xs font-medium">
            {t("journey.stage.label")}
          </label>
          <select
            id="journey-stage"
            className={selectClass}
            value={stage}
            onChange={(e) => setStage(e.target.value as JourneyStage | "")}
          >
            <option value="">{t("journey.notSet")}</option>
            {JOURNEY_STAGES.map((s) => (
              <option key={s} value={s}>
                {t(`journey.stage.${s}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label htmlFor="journey-countries" className="text-xs font-medium">
            {t("journey.countries.label")}
          </label>
          <Input
            id="journey-countries"
            value={countries}
            maxLength={40}
            onChange={(e) => setCountries(e.target.value)}
            aria-invalid={!countriesValid || undefined}
          />
        </div>
        <div className="space-y-1">
          <label htmlFor="journey-intake" className="text-xs font-medium">
            {t("journey.intake.label")}
          </label>
          <select id="journey-intake" className={selectClass} value={intake} onChange={(e) => setIntake(e.target.value)}>
            <option value="">{t("journey.notSet")}</option>
            {intakeOptions().map((term) => (
              <option key={term} value={term}>
                {intakeLabel(term)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label htmlFor="journey-fields" className="text-xs font-medium">
            {t("journey.fields.label")}
          </label>
          <Input id="journey-fields" value={fields} maxLength={300} onChange={(e) => setFields(e.target.value)} />
        </div>
        <div className="space-y-1">
          <label htmlFor="journey-budget" className="text-xs font-medium">
            {t("journey.budget.label")}
          </label>
          <select
            id="journey-budget"
            className={selectClass}
            value={budget}
            onChange={(e) => setBudget(e.target.value as BudgetBand | "")}
          >
            <option value="">{t("journey.notSet")}</option>
            {BUDGET_BANDS.map((b) => (
              <option key={b} value={b}>
                {t(`journey.budget.${b}`)}
              </option>
            ))}
          </select>
        </div>
        {error && (
          <p role="alert" className="text-xs text-destructive">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <Button type="button" variant="outline" size="sm" onClick={() => setEditing(false)}>
            {t("journey.cancel")}
          </Button>
          <Button type="submit" size="sm" disabled={save.isPending}>
            {save.isPending && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
            {t("journey.details.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
