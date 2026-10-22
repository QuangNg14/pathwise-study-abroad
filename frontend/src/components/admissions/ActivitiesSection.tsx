"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Pencil, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  ACTIVITY_CATEGORIES,
  LIMITS,
  admissionsApi,
  admissionsKeys,
  charCount,
  errorKey,
  type Activity,
  type ActivityCategory,
  type ActivityInput,
} from "@/lib/admissions-api";
import { useI18n } from "@/lib/i18n";

import { CharField, GradePicker, NumberField, SelectField } from "./fields";

const EMPTY: ActivityInput = {
  category: "academic",
  role: "",
  org: "",
  grades: [],
  hours_week: null,
  weeks_year: null,
  desc_150: "",
  impact_metric: null,
};

export function ActivitiesSection({ canWrite }: { canWrite: boolean }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { data, isLoading, isError } = useQuery({
    queryKey: admissionsKeys.activities,
    queryFn: admissionsApi.activities,
  });
  const items = data?.items ?? [];
  const refresh = () => queryClient.invalidateQueries({ queryKey: admissionsKeys.activities });

  const save = useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: ActivityInput }) =>
      id ? admissionsApi.updateActivity(id, body) : admissionsApi.createActivity(body),
    onSuccess: () => {
      setEditing(null);
      setError(null);
      refresh();
    },
    onError: (err) => setError(errorKey(err)),
  });
  const remove = useMutation({
    mutationFn: admissionsApi.deleteActivity,
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError: (err) => setError(errorKey(err)),
  });
  const reorder = useMutation({
    mutationFn: admissionsApi.reorderActivities,
    onMutate: async (ids: string[]) => {
      await queryClient.cancelQueries({ queryKey: admissionsKeys.activities });
      const previous = queryClient.getQueryData<{ items: Activity[] }>(admissionsKeys.activities);
      const byId = new Map(items.map((a) => [a.id, a]));
      queryClient.setQueryData(admissionsKeys.activities, {
        items: ids.map((id) => byId.get(id)).filter((a): a is Activity => !!a),
      });
      return { previous };
    },
    onError: (err, _ids, context) => {
      if (context?.previous) queryClient.setQueryData(admissionsKeys.activities, context.previous);
      setError(errorKey(err));
    },
    onSettled: refresh,
  });

  const move = (index: number, delta: -1 | 1) => {
    const ids = items.map((a) => a.id);
    const target = index + delta;
    [ids[index], ids[target]] = [ids[target], ids[index]];
    reorder.mutate(ids);
  };
  const full = items.length >= LIMITS.activities;

  return (
    <section aria-labelledby="activities-heading" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="activities-heading" className="text-lg font-semibold">
            {t("admissions.activities.heading")}
          </h2>
          <p className="text-sm text-muted-foreground">
            {t("admissions.activities.count", { n: items.length, max: LIMITS.activities })}
          </p>
        </div>
        <Button
          size="sm"
          className="gap-1.5"
          onClick={() => setEditing("new")}
          disabled={!canWrite || full || editing !== null}
        >
          <Plus className="h-4 w-4" aria-hidden /> {t("admissions.activities.add")}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">{t("admissions.activities.hint")}</p>
      {full && <p className="text-sm font-medium">{t("admissions.activities.limitReached")}</p>}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t(error)}
        </p>
      )}

      {editing === "new" && (
        <ActivityForm
          heading={t("admissions.activities.new")}
          initial={EMPTY}
          saving={save.isPending}
          onCancel={() => setEditing(null)}
          onSave={(body) => save.mutate({ id: null, body })}
        />
      )}

      {isLoading ? (
        <Skeleton className="h-24 w-full" />
      ) : isError ? (
        <p role="alert" className="text-sm text-destructive">
          {t("admissions.loadError")}
        </p>
      ) : items.length === 0 && editing !== "new" ? (
        <p className="text-sm text-muted-foreground">{t("admissions.activities.empty")}</p>
      ) : (
        <ol className="space-y-3">
          {items.map((activity, index) => {
            const name = activity.role || activity.org || t("admissions.untitled");
            return (
              <li key={activity.id}>
                {editing === activity.id ? (
                  <ActivityForm
                    heading={name}
                    initial={activity}
                    saving={save.isPending}
                    onCancel={() => setEditing(null)}
                    onSave={(body) => save.mutate({ id: activity.id, body })}
                  />
                ) : (
                  <Card className="flex gap-3 p-4">
                    <div className="flex flex-col gap-1">
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("admissions.moveUp", { name })}
                        disabled={!canWrite || index === 0 || reorder.isPending}
                        onClick={() => move(index, -1)}
                      >
                        <ArrowUp className="h-4 w-4" aria-hidden />
                      </Button>
                      <Button
                        variant="ghost"
                        size="icon"
                        aria-label={t("admissions.moveDown", { name })}
                        disabled={!canWrite || index === items.length - 1 || reorder.isPending}
                        onClick={() => move(index, 1)}
                      >
                        <ArrowDown className="h-4 w-4" aria-hidden />
                      </Button>
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                        {index + 1}. {t(`admissions.category.${activity.category}`)}
                      </p>
                      <h3 className="mt-0.5 font-medium">
                        {[activity.role, activity.org].filter(Boolean).join(", ") || t("admissions.untitled")}
                      </h3>
                      {activity.desc_150 && <p className="mt-1 text-sm">{activity.desc_150}</p>}
                      <p className="mt-1 text-xs text-muted-foreground">
                        {activity.grades.map((g) => t(`admissions.grade.${g}`)).join(", ")}
                        {activity.hours_week !== null && activity.weeks_year !== null && (
                          <>
                            {activity.grades.length > 0 && " | "}
                            {t("admissions.activities.hoursSummary", {
                              hours: activity.hours_week,
                              weeks: activity.weeks_year,
                            })}
                          </>
                        )}
                      </p>
                    </div>
                    <div className="flex shrink-0 items-start gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        className="gap-1"
                        disabled={!canWrite || editing !== null}
                        onClick={() => setEditing(activity.id)}
                      >
                        <Pencil className="h-3.5 w-3.5" aria-hidden /> {t("admissions.edit")}
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        className="gap-1 text-destructive"
                        disabled={remove.isPending}
                        onClick={() => {
                          if (window.confirm(t("admissions.deleteConfirm"))) remove.mutate(activity.id);
                        }}
                      >
                        <Trash2 className="h-3.5 w-3.5" aria-hidden /> {t("admissions.delete")}
                      </Button>
                    </div>
                  </Card>
                )}
              </li>
            );
          })}
        </ol>
      )}
    </section>
  );
}

function ActivityForm({
  heading,
  initial,
  saving,
  onCancel,
  onSave,
}: {
  heading: string;
  initial: ActivityInput;
  saving: boolean;
  onCancel: () => void;
  onSave: (body: ActivityInput) => void;
}) {
  const { t } = useI18n();
  const [form, setForm] = useState<ActivityInput>({
    category: initial.category,
    role: initial.role,
    org: initial.org,
    grades: initial.grades,
    hours_week: initial.hours_week,
    weeks_year: initial.weeks_year,
    desc_150: initial.desc_150,
    impact_metric: initial.impact_metric,
  });
  const set = <K extends keyof ActivityInput>(key: K, value: ActivityInput[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const tooLong =
    charCount(form.role) > LIMITS.role ||
    charCount(form.org) > LIMITS.org ||
    charCount(form.desc_150) > LIMITS.desc ||
    charCount(form.impact_metric ?? "") > LIMITS.impact;
  const outOfRange =
    (form.hours_week !== null && (form.hours_week < 0 || form.hours_week > LIMITS.hoursWeek)) ||
    (form.weeks_year !== null && (form.weeks_year < 0 || form.weeks_year > LIMITS.weeksYear));

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (tooLong || outOfRange) return;
    onSave({ ...form, impact_metric: form.impact_metric?.trim() ? form.impact_metric : null });
  };

  return (
    <Card className="p-4">
      <form onSubmit={submit} className="space-y-4" aria-label={heading}>
        <h3 className="font-medium">{heading}</h3>
        <SelectField<ActivityCategory>
          label={t("admissions.field.category")}
          value={form.category}
          onChange={(v) => set("category", v)}
          options={ACTIVITY_CATEGORIES.map((c) => ({ value: c, label: t(`admissions.category.${c}`) }))}
        />
        <div className="grid gap-4 sm:grid-cols-2">
          <CharField
            label={t("admissions.field.role")}
            value={form.role}
            onChange={(v) => set("role", v)}
            max={LIMITS.role}
          />
          <CharField
            label={t("admissions.field.org")}
            value={form.org}
            onChange={(v) => set("org", v)}
            max={LIMITS.org}
          />
        </div>
        <CharField
          label={t("admissions.field.desc")}
          help={t("admissions.field.descHelp")}
          value={form.desc_150}
          onChange={(v) => set("desc_150", v)}
          max={LIMITS.desc}
          multiline
        />
        <GradePicker value={form.grades} onChange={(v) => set("grades", v)} />
        <div className="grid gap-4 sm:grid-cols-2">
          <NumberField
            label={t("admissions.field.hoursWeek")}
            value={form.hours_week}
            onChange={(v) => set("hours_week", v === null ? null : Math.round(v))}
            min={0}
            max={LIMITS.hoursWeek}
          />
          <NumberField
            label={t("admissions.field.weeksYear")}
            value={form.weeks_year}
            onChange={(v) => set("weeks_year", v === null ? null : Math.round(v))}
            min={0}
            max={LIMITS.weeksYear}
          />
        </div>
        <CharField
          label={t("admissions.field.impact")}
          help={t("admissions.field.impactHelp")}
          value={form.impact_metric ?? ""}
          onChange={(v) => set("impact_metric", v)}
          max={LIMITS.impact}
          optional
        />
        <div className="flex gap-2">
          <Button type="submit" size="sm" disabled={saving || tooLong || outOfRange}>
            {saving ? t("admissions.saving") : t("admissions.save")}
          </Button>
          <Button type="button" size="sm" variant="outline" onClick={onCancel}>
            {t("admissions.cancel")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
