"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Copy, Loader2, Plus, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Markdown } from "@/components/ui/markdown";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import {
  RECOMMENDER_STATUSES,
  applyApi,
  applyKeys,
  errorStatus,
  type Recommender,
  type RecommenderStatus,
  type ShortlistItem,
} from "@/lib/apply-api";
import { ApplyHeader, QueryState, SELECT_CLASS, formatDate } from "./ApplyShared";

export function RecommendersBoard() {
  const { t } = useI18n();
  const recommenders = useQuery({ queryKey: applyKeys.recommenders, queryFn: applyApi.recommenders });
  const shortlist = useQuery({ queryKey: applyKeys.shortlist, queryFn: applyApi.shortlist });
  const programs = (shortlist.data ?? []).filter((i) => i.kind === "program");

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <ApplyHeader title={t("apply.rec.title")} subtitle={t("apply.rec.subtitle")} />
      <div className="flex-1 space-y-6 overflow-y-auto px-6 py-6">
        <p className="rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs">{t("apply.rec.integrity")}</p>
        <QueryState isLoading={recommenders.isLoading} error={recommenders.error} />
        <div className="space-y-4">
          {(recommenders.data ?? []).map((r) => (
            <RecommenderCard key={r.id} rec={r} programs={programs} />
          ))}
        </div>
        {recommenders.data && <NewRecommender programs={programs} />}
      </div>
    </div>
  );
}

function ProgramChecklist({
  programs,
  value,
  onChange,
}: {
  programs: ShortlistItem[];
  value: string[];
  onChange: (ids: string[]) => void;
}) {
  const { t } = useI18n();
  if (programs.length === 0) return <p className="text-xs text-muted-foreground">{t("apply.rec.noPrograms")}</p>;
  return (
    <fieldset className="flex flex-wrap gap-3 text-xs">
      <legend className="mb-1 text-muted-foreground">{t("apply.rec.programs")}</legend>
      {programs.map((p) => (
        <label key={p.ref_id} className="flex items-center gap-1">
          <input
            type="checkbox"
            checked={value.includes(p.ref_id)}
            onChange={(e) =>
              onChange(e.target.checked ? [...value, p.ref_id] : value.filter((id) => id !== p.ref_id))
            }
          />
          {p.name}
          {p.institution_name ? `, ${p.institution_name}` : ""}
        </label>
      ))}
    </fieldset>
  );
}

function NewRecommender({ programs }: { programs: ShortlistItem[] }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [relationship, setRelationship] = useState("");
  const [email, setEmail] = useState("");
  const [due, setDue] = useState("");
  const [programIds, setProgramIds] = useState<string[]>([]);
  const create = useMutation({
    mutationFn: () =>
      applyApi.createRecommender({
        display_name: name.trim(),
        relationship: relationship.trim() || null,
        contact_email: email.trim() || null,
        due_on: due || null,
        program_ids: programIds,
      }),
    onSuccess: () => {
      setName("");
      setRelationship("");
      setEmail("");
      setDue("");
      setProgramIds([]);
      queryClient.invalidateQueries({ queryKey: applyKeys.recommenders });
      queryClient.invalidateQueries({ queryKey: applyKeys.shortlist });
    },
  });

  return (
    <form
      className="grid gap-2 rounded-lg border p-4 sm:grid-cols-2"
      onSubmit={(e) => {
        e.preventDefault();
        create.mutate();
      }}
    >
      <h2 className="text-sm font-semibold sm:col-span-2">{t("apply.rec.add")}</h2>
      <p className="text-xs text-muted-foreground sm:col-span-2">{t("apply.rec.minimal")}</p>
      <Input required value={name} onChange={(e) => setName(e.target.value)} placeholder={t("apply.rec.name")} aria-label={t("apply.rec.name")} maxLength={200} />
      <Input value={relationship} onChange={(e) => setRelationship(e.target.value)} placeholder={t("apply.rec.relationship")} aria-label={t("apply.rec.relationship")} maxLength={100} />
      <Input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder={t("apply.rec.email")} aria-label={t("apply.rec.email")} maxLength={320} />
      <Input type="date" value={due} onChange={(e) => setDue(e.target.value)} aria-label={t("apply.rec.due")} />
      <div className="sm:col-span-2">
        <ProgramChecklist programs={programs} value={programIds} onChange={setProgramIds} />
      </div>
      <div className="sm:col-span-2">
        <Button type="submit" size="sm" disabled={create.isPending || !name.trim()}>
          <Plus className="h-3.5 w-3.5" />
          {t("apply.rec.addButton")}
        </Button>
        {create.isError && <span className="ml-2 text-xs text-destructive">{t("apply.error.generic")}</span>}
      </div>
    </form>
  );
}

function RecommenderCard({ rec, programs }: { rec: Recommender; programs: ShortlistItem[] }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const [achievements, setAchievements] = useState("");
  const [emphasis, setEmphasis] = useState("");
  const [copied, setCopied] = useState(false);
  const refresh = () => queryClient.invalidateQueries({ queryKey: applyKeys.recommenders });

  const update = useMutation({
    mutationFn: (body: Parameters<typeof applyApi.updateRecommender>[1]) => applyApi.updateRecommender(rec.id, body),
    onSuccess: () => {
      refresh();
      queryClient.invalidateQueries({ queryKey: applyKeys.shortlist });
    },
  });
  const remove = useMutation({ mutationFn: () => applyApi.deleteRecommender(rec.id), onSuccess: refresh });
  const brief = useMutation({
    mutationFn: () =>
      applyApi.draftBrief(rec.id, {
        achievements: achievements.trim(),
        emphasis: emphasis.trim(),
        language: locale === "vi" ? "vi" : "en",
      }),
    onSuccess: refresh,
  });

  const programNames = programs.filter((p) => rec.program_ids.includes(p.ref_id)).map((p) => p.name);

  return (
    <Card className="space-y-3 p-4 text-sm">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-medium">{rec.display_name}</p>
          <p className="text-xs text-muted-foreground">
            {[rec.relationship, rec.contact_email].filter(Boolean).join(", ")}
          </p>
          {programNames.length > 0 && <p className="text-xs text-muted-foreground">{programNames.join("; ")}</p>}
          {rec.due_on && (
            <p className="text-xs">{t("apply.rec.dueOn", { date: formatDate(rec.due_on, locale) })}</p>
          )}
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label={t("apply.rec.status")}
            value={rec.status}
            onChange={(e) => update.mutate({ status: e.target.value as RecommenderStatus })}
            className={cn(SELECT_CLASS, "h-8 text-xs")}
          >
            {RECOMMENDER_STATUSES.map((s) => (
              <option key={s} value={s}>
                {t(`apply.rec.statusValue.${s}`)}
              </option>
            ))}
          </select>
          <Button
            size="icon"
            variant="ghost"
            aria-label={t("apply.rec.remove")}
            onClick={() => {
              if (window.confirm(t("apply.rec.confirmRemove"))) remove.mutate();
            }}
          >
            <Trash2 className="h-4 w-4" />
          </Button>
        </div>
      </div>

      <ProgramChecklist programs={programs} value={rec.program_ids} onChange={(ids) => update.mutate({ program_ids: ids })} />

      <details className="rounded-md bg-muted/40 p-3">
        <summary className="cursor-pointer text-xs font-medium">{t("apply.rec.briefTitle")}</summary>
        <div className="mt-2 space-y-2">
          <p className="text-xs text-muted-foreground">{t("apply.rec.briefIntro")}</p>
          <Textarea
            value={achievements}
            onChange={(e) => setAchievements(e.target.value)}
            placeholder={t("apply.rec.achievements")}
            aria-label={t("apply.rec.achievements")}
            maxLength={4000}
          />
          <Textarea
            value={emphasis}
            onChange={(e) => setEmphasis(e.target.value)}
            placeholder={t("apply.rec.emphasis")}
            aria-label={t("apply.rec.emphasis")}
            maxLength={2000}
          />
          <div className="flex items-center gap-2">
            <Button size="sm" onClick={() => brief.mutate()} disabled={brief.isPending || achievements.trim().length < 20}>
              {brief.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t("apply.rec.draftBrief")}
            </Button>
            <span className="text-xs text-muted-foreground">{t("apply.rec.briefCost")}</span>
          </div>
          {brief.isError && (
            <p className="text-xs text-destructive">
              {errorStatus(brief.error) === 402 ? t("apply.coach.noCredits") : t("apply.rec.briefFailed")}
            </p>
          )}
        </div>
      </details>

      {rec.brief_md && (
        <div className="space-y-2 rounded-md border p-3">
          <Markdown>{rec.brief_md}</Markdown>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void navigator.clipboard.writeText(rec.brief_md ?? "").then(() => setCopied(true));
            }}
          >
            <Copy className="h-3.5 w-3.5" />
            {copied ? t("apply.rec.copied") : t("apply.rec.copy")}
          </Button>
        </div>
      )}
    </Card>
  );
}
