"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BadgeCheck, CalendarDays, ExternalLink, List } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { CopyField, formatDay } from "@/components/journey/shared";
import {
  calendarFeedUrl,
  catalogApi,
  journeyKeys,
  type CalendarItem,
  type CatalogCoverage,
  type CatalogLevel,
  type Scholarship,
  type ScholarshipFilters,
} from "@/lib/journey-api";
import { useI18n } from "@/lib/i18n";

const COUNTRIES = ["US", "GB", "AU", "CA", "JP", "KR", "DE", "FR", "NL", "SE", "SG"];
const LEVELS: CatalogLevel[] = ["bachelor", "master", "phd"];
const COVERAGES: CatalogCoverage[] = ["full", "tuition", "stipend", "partial"];
const FIELDS = ["stem", "business", "public_policy", "social_sciences", "humanities", "health"];

export function ScholarshipsBrowser({
  initialScholarships,
  initialCalendar,
}: {
  initialScholarships: Scholarship[] | null;
  initialCalendar: CalendarItem[] | null;
}) {
  const { t } = useI18n();
  const [view, setView] = useState<"list" | "agenda">("list");
  const [filters, setFilters] = useState<ScholarshipFilters>({});
  const unfiltered = Object.values(filters).every((v) => v === undefined || v === false || v === "");

  const scholarships = useQuery({
    queryKey: journeyKeys.scholarships(filters),
    queryFn: () => catalogApi.scholarships(filters),
    initialData: unfiltered && initialScholarships ? { items: initialScholarships } : undefined,
  });
  const calendar = useQuery({
    queryKey: journeyKeys.calendar,
    queryFn: catalogApi.calendar,
    initialData: initialCalendar ? { items: initialCalendar } : undefined,
    enabled: view === "agenda",
  });

  const country = (code: string) => {
    const key = `journey.country.${code}`;
    const label = t(key);
    return label === key ? code : label;
  };
  const set = (patch: Partial<ScholarshipFilters>) => setFilters((f) => ({ ...f, ...patch }));
  const selectClass = "h-9 w-full rounded-md border bg-background px-2 text-sm";

  return (
    <div className="space-y-6">
      <form
        aria-label={t("journey.sch.filtersLabel")}
        className="grid gap-3 rounded-xl border bg-card p-4 sm:grid-cols-2 lg:grid-cols-5"
        onSubmit={(e) => e.preventDefault()}
      >
        <div className="space-y-1">
          <label htmlFor="sch-country" className="text-xs font-medium">
            {t("journey.sch.filter.country")}
          </label>
          <select
            id="sch-country"
            className={selectClass}
            value={filters.country ?? ""}
            onChange={(e) => set({ country: e.target.value || undefined })}
          >
            <option value="">{t("journey.sch.filter.any")}</option>
            {COUNTRIES.map((c) => (
              <option key={c} value={c}>
                {country(c)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label htmlFor="sch-level" className="text-xs font-medium">
            {t("journey.sch.filter.level")}
          </label>
          <select
            id="sch-level"
            className={selectClass}
            value={filters.level ?? ""}
            onChange={(e) => set({ level: (e.target.value || undefined) as CatalogLevel | undefined })}
          >
            <option value="">{t("journey.sch.filter.any")}</option>
            {LEVELS.map((l) => (
              <option key={l} value={l}>
                {t(`journey.level.${l}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label htmlFor="sch-field" className="text-xs font-medium">
            {t("journey.sch.filter.field")}
          </label>
          <select
            id="sch-field"
            className={selectClass}
            value={filters.field ?? ""}
            onChange={(e) => set({ field: e.target.value || undefined })}
          >
            <option value="">{t("journey.sch.filter.any")}</option>
            {FIELDS.map((f) => (
              <option key={f} value={f}>
                {t(`journey.field.${f}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="space-y-1">
          <label htmlFor="sch-coverage" className="text-xs font-medium">
            {t("journey.sch.filter.coverage")}
          </label>
          <select
            id="sch-coverage"
            className={selectClass}
            value={filters.coverage ?? ""}
            onChange={(e) => set({ coverage: (e.target.value || undefined) as CatalogCoverage | undefined })}
          >
            <option value="">{t("journey.sch.filter.any")}</option>
            {COVERAGES.map((c) => (
              <option key={c} value={c}>
                {t(`journey.coverage.${c}`)}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-col justify-end gap-2">
          <label className="flex items-center gap-2 text-xs font-medium">
            <input
              type="checkbox"
              className="h-4 w-4 accent-primary"
              checked={!!filters.upcoming}
              onChange={(e) => set({ upcoming: e.target.checked || undefined })}
            />
            {t("journey.sch.filter.upcoming")}
          </label>
          {!unfiltered && (
            <button type="button" className="text-left text-xs text-primary hover:underline" onClick={() => setFilters({})}>
              {t("journey.sch.filter.reset")}
            </button>
          )}
        </div>
      </form>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <div role="group" aria-label={t("journey.sch.title")} className="inline-flex rounded-lg border p-0.5">
          <Button
            type="button"
            size="sm"
            variant={view === "list" ? "default" : "ghost"}
            aria-pressed={view === "list"}
            onClick={() => setView("list")}
          >
            <List className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            {t("journey.sch.view.list")}
          </Button>
          <Button
            type="button"
            size="sm"
            variant={view === "agenda" ? "default" : "ghost"}
            aria-pressed={view === "agenda"}
            onClick={() => setView("agenda")}
          >
            <CalendarDays className="mr-1 h-3.5 w-3.5" aria-hidden="true" />
            {t("journey.sch.view.agenda")}
          </Button>
        </div>
        <a href={calendarFeedUrl()} className="text-sm font-medium text-primary hover:underline">
          {t("journey.sch.ics")}
        </a>
      </div>

      {view === "list" ? (
        <ScholarshipList
          loading={scholarships.isLoading}
          error={scholarships.isError}
          items={scholarships.data?.items ?? []}
          filtered={!unfiltered}
          country={country}
        />
      ) : (
        <Agenda loading={calendar.isLoading} error={calendar.isError} items={calendar.data?.items ?? []} />
      )}

      <div className="max-w-xl">
        <CopyField id="sch-ics-url" label={t("journey.sch.icsHint")} value={calendarFeedUrl()} />
      </div>
    </div>
  );
}

function ScholarshipList({
  loading,
  error,
  items,
  filtered,
  country,
}: {
  loading: boolean;
  error: boolean;
  items: Scholarship[];
  filtered: boolean;
  country: (code: string) => string;
}) {
  const { t, locale } = useI18n();
  if (loading) return <Skeleton className="h-48 rounded-xl" />;
  if (error) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {t("journey.sch.loadError")}
      </p>
    );
  }
  if (items.length === 0) {
    return (
      <p className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">
        {t(filtered ? "journey.sch.emptyFiltered" : "journey.sch.empty")}
      </p>
    );
  }
  return (
    <ul className="grid gap-4 md:grid-cols-2">
      {items.map((s) => (
        <li key={s.id}>
          <Card className="flex h-full flex-col gap-3 p-5">
            <div>
              <h2 className="text-base font-semibold">{s.name}</h2>
              {s.provider && <p className="text-xs text-muted-foreground">{s.provider}</p>}
            </div>
            <div className="flex flex-wrap gap-1.5 text-[11px]">
              {s.levels.map((l) => (
                <span key={l} className="rounded-full bg-primary/10 px-2 py-0.5 font-medium text-primary">
                  {t(`journey.level.${l}`)}
                </span>
              ))}
              {s.coverage && (
                <span className="rounded-full bg-emerald-500/10 px-2 py-0.5 font-medium text-emerald-700">
                  {t(`journey.coverage.${s.coverage}`)}
                </span>
              )}
              <span className="rounded-full bg-muted px-2 py-0.5">
                {t("journey.sch.countries")}:{" "}
                {s.countries.length ? s.countries.map(country).join(", ") : t("journey.sch.multiCountry")}
              </span>
            </div>
            {s.next_deadline ? (
              <p className="text-sm font-semibold">{t("journey.sch.deadline", { date: formatDay(s.next_deadline, locale) })}</p>
            ) : (
              s.deadline_rule && (
                <p className="text-sm">
                  <span className="font-medium">{t("journey.sch.rule")}: </span>
                  <span lang="en">{s.deadline_rule}</span>
                </p>
              )
            )}
            {s.amount_text && (
              <p className="text-xs text-muted-foreground" lang="en">
                {s.amount_text}
              </p>
            )}
            {s.eligibility_vn && (
              <p className="text-xs leading-relaxed" lang="vi">
                <span className="font-medium">{t("journey.sch.eligibility")}: </span>
                {s.eligibility_vn}
              </p>
            )}
            <div className="mt-auto flex flex-wrap items-center gap-3 border-t pt-3 text-xs">
              {s.url && (
                <a
                  href={s.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
                >
                  {t("journey.sch.official")}
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              )}
              {s.source_url && s.source_url !== s.url && (
                <a
                  href={s.source_url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 text-primary hover:underline"
                >
                  {t("journey.source")}
                  <ExternalLink className="h-3 w-3" aria-hidden="true" />
                </a>
              )}
              {s.verified_at && (
                <span className="inline-flex items-center gap-1 text-muted-foreground">
                  <BadgeCheck className="h-3 w-3" aria-hidden="true" />
                  {t("journey.verifiedOn", { date: formatDay(s.verified_at, locale) })}
                </span>
              )}
            </div>
          </Card>
        </li>
      ))}
    </ul>
  );
}

function Agenda({ loading, error, items }: { loading: boolean; error: boolean; items: CalendarItem[] }) {
  const { t, locale } = useI18n();
  if (loading) return <Skeleton className="h-48 rounded-xl" />;
  if (error) {
    return (
      <p role="alert" className="text-sm text-destructive">
        {t("journey.sch.loadError")}
      </p>
    );
  }
  if (items.length === 0) {
    return <p className="rounded-xl border border-dashed p-6 text-sm text-muted-foreground">{t("journey.sch.agendaEmpty")}</p>;
  }
  return (
    <ol className="divide-y rounded-xl border bg-card">
      {items.map((item) => {
        const kindKey = `journey.kind.${item.kind}`;
        const kind = t(kindKey);
        return (
          <li key={item.uid} className="flex flex-col gap-1 p-4 sm:flex-row sm:items-start sm:gap-6">
            <time dateTime={item.date} className="w-32 shrink-0 text-sm font-semibold">
              {formatDay(item.date, locale)}
            </time>
            <div className="flex-1 space-y-1">
              <p className="text-sm">{item.title}</p>
              <div className="flex flex-wrap gap-3 text-xs text-muted-foreground">
                <span>{kind === kindKey ? item.kind : kind}</span>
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
            </div>
          </li>
        );
      })}
    </ol>
  );
}
