"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { useState, type FormEvent } from "react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import {
  HONOR_LEVELS,
  LIMITS,
  admissionsApi,
  admissionsKeys,
  charCount,
  errorKey,
  type HonorInput,
  type HonorLevel,
} from "@/lib/admissions-api";
import { useI18n } from "@/lib/i18n";

import { CharField, GradePicker, SelectField } from "./fields";

const EMPTY: HonorInput = { title: "", level: "school", grades: [] };

export function HonorsSection({ canWrite }: { canWrite: boolean }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [editing, setEditing] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { data, isLoading, isError } = useQuery({
    queryKey: admissionsKeys.honors,
    queryFn: admissionsApi.honors,
  });
  const items = data?.items ?? [];
  const refresh = () => queryClient.invalidateQueries({ queryKey: admissionsKeys.honors });

  const save = useMutation({
    mutationFn: ({ id, body }: { id: string | null; body: HonorInput }) =>
      id ? admissionsApi.updateHonor(id, body) : admissionsApi.createHonor(body),
    onSuccess: () => {
      setEditing(null);
      setError(null);
      refresh();
    },
    onError: (err) => setError(errorKey(err)),
  });
  const remove = useMutation({
    mutationFn: admissionsApi.deleteHonor,
    onSuccess: () => {
      setError(null);
      refresh();
    },
    onError: (err) => setError(errorKey(err)),
  });
  const full = items.length >= LIMITS.honors;

  return (
    <section aria-labelledby="honors-heading" className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="honors-heading" className="text-lg font-semibold">
            {t("admissions.honors.heading")}
          </h2>
          <p className="text-sm text-muted-foreground">
            {t("admissions.honors.count", { n: items.length, max: LIMITS.honors })}
          </p>
        </div>
        <Button
          size="sm"
          className="gap-1.5"
          onClick={() => setEditing("new")}
          disabled={!canWrite || full || editing !== null}
        >
          <Plus className="h-4 w-4" aria-hidden /> {t("admissions.honors.add")}
        </Button>
      </div>
      <p className="text-sm text-muted-foreground">{t("admissions.honors.hint")}</p>
      {full && <p className="text-sm font-medium">{t("admissions.honors.limitReached")}</p>}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {t(error)}
        </p>
      )}

      {editing === "new" && (
        <HonorForm
          heading={t("admissions.honors.new")}
          initial={EMPTY}
          saving={save.isPending}
          onCancel={() => setEditing(null)}
          onSave={(body) => save.mutate({ id: null, body })}
        />
      )}

      {isLoading ? (
        <Skeleton className="h-16 w-full" />
      ) : isError ? (
        <p role="alert" className="text-sm text-destructive">
          {t("admissions.loadError")}
        </p>
      ) : items.length === 0 && editing !== "new" ? (
        <p className="text-sm text-muted-foreground">{t("admissions.honors.empty")}</p>
      ) : (
        <ol className="space-y-3">
          {items.map((honor, index) => (
            <li key={honor.id}>
              {editing === honor.id ? (
                <HonorForm
                  heading={honor.title}
                  initial={honor}
                  saving={save.isPending}
                  onCancel={() => setEditing(null)}
                  onSave={(body) => save.mutate({ id: honor.id, body })}
                />
              ) : (
                <Card className="flex gap-3 p-4">
                  <div className="min-w-0 flex-1">
                    <p className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      {index + 1}. {t(`admissions.level.${honor.level}`)}
                    </p>
                    <h3 className="mt-0.5 font-medium">{honor.title}</h3>
                    {honor.grades.length > 0 && (
                      <p className="mt-1 text-xs text-muted-foreground">
                        {honor.grades.map((g) => t(`admissions.grade.${g}`)).join(", ")}
                      </p>
                    )}
                  </div>
                  <div className="flex shrink-0 items-start gap-1">
                    <Button
                      variant="ghost"
                      size="sm"
                      className="gap-1"
                      disabled={!canWrite || editing !== null}
                      onClick={() => setEditing(honor.id)}
                    >
                      <Pencil className="h-3.5 w-3.5" aria-hidden /> {t("admissions.edit")}
                    </Button>
                    <Button
                      variant="ghost"
                      size="sm"
                      className="gap-1 text-destructive"
                      disabled={remove.isPending}
                      onClick={() => {
                        if (window.confirm(t("admissions.deleteConfirm"))) remove.mutate(honor.id);
                      }}
                    >
                      <Trash2 className="h-3.5 w-3.5" aria-hidden /> {t("admissions.delete")}
                    </Button>
                  </div>
                </Card>
              )}
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

function HonorForm({
  heading,
  initial,
  saving,
  onCancel,
  onSave,
}: {
  heading: string;
  initial: HonorInput;
  saving: boolean;
  onCancel: () => void;
  onSave: (body: HonorInput) => void;
}) {
  const { t } = useI18n();
  const [form, setForm] = useState<HonorInput>({
    title: initial.title,
    level: initial.level,
    grades: initial.grades,
  });
  const titleLength = charCount(form.title.trim());
  const invalid = titleLength === 0 || charCount(form.title) > LIMITS.honorTitle;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!invalid) onSave(form);
  };

  return (
    <Card className="p-4">
      <form onSubmit={submit} className="space-y-4" aria-label={heading || t("admissions.honors.new")}>
        <h3 className="font-medium">{heading || t("admissions.honors.new")}</h3>
        <CharField
          label={t("admissions.field.honorTitle")}
          value={form.title}
          onChange={(title) => setForm((f) => ({ ...f, title }))}
          max={LIMITS.honorTitle}
          required
        />
        <SelectField<HonorLevel>
          label={t("admissions.field.level")}
          value={form.level}
          onChange={(level) => setForm((f) => ({ ...f, level }))}
          options={HONOR_LEVELS.map((l) => ({ value: l, label: t(`admissions.level.${l}`) }))}
        />
        <GradePicker value={form.grades} onChange={(grades) => setForm((f) => ({ ...f, grades }))} />
        <div className="flex gap-2">
          <Button type="submit" size="sm" disabled={saving || invalid}>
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
