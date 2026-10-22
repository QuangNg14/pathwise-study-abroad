"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bookmark, BookmarkCheck, ExternalLink, Loader2, Plus, Search, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import {
  researchApi,
  researchKeys,
  type Candidate,
  type CareerPref,
  type EvidenceItem,
  type Topic,
} from "@/lib/research-api";
import {
  ErrorText,
  ExternalSource,
  QuotaLine,
  ResearchConsentCard,
  ResearchHeader,
  SourceNotes,
} from "./ResearchShared";

const MAX_TOPICS = 3;

export function AdvisorFinder() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [draftQuery, setDraftQuery] = useState("");
  const [term, setTerm] = useState("");
  const [topics, setTopics] = useState<Topic[]>([]);
  const [countries, setCountries] = useState("");
  const [institutions, setInstitutions] = useState("");
  const [pref, setPref] = useState<CareerPref>("any");

  const suggestions = useQuery({
    queryKey: researchKeys.topics(term),
    queryFn: () => researchApi.suggestTopics(term),
    enabled: term.length >= 2,
    staleTime: 10 * 60_000,
  });
  const watchlist = useQuery({ queryKey: researchKeys.watchlist, queryFn: researchApi.watchlist });
  const savedIds = new Set((watchlist.data ?? []).map((w) => w.openalex_author_id));

  const search = useMutation({
    mutationFn: () =>
      researchApi.searchAdvisors({
        topic_ids: topics.map((tp) => tp.openalex_id),
        countries: countries
          .split(/[,\s]+/)
          .map((c) => c.trim().toUpperCase())
          .filter((c) => /^[A-Z]{2}$/.test(c)),
        institutions: institutions
          .split("\n")
          .map((s) => s.trim())
          .filter(Boolean),
        career_stage_pref: pref,
      }),
    onSettled: () => queryClient.invalidateQueries({ queryKey: researchKeys.quota }),
  });

  const save = useMutation({
    mutationFn: (id: string) => researchApi.addToWatchlist(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: researchKeys.watchlist }),
  });

  const addTopic = (topic: Topic) => {
    if (topics.length >= MAX_TOPICS || topics.some((tp) => tp.openalex_id === topic.openalex_id)) return;
    setTopics([...topics, topic]);
  };

  const result = search.data;

  return (
    <div className="mx-auto w-full max-w-6xl px-6 py-8 lg:px-10">
      <ResearchHeader title={t("research.advisors.title")} subtitle={t("research.advisors.subtitle")} />
      <ResearchConsentCard />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,380px)_1fr]">
        <div className="space-y-4">
          <Card className="space-y-3 p-4">
            <p className="text-sm font-semibold">{t("research.advisors.step1")}</p>
            <form
              className="flex gap-2"
              onSubmit={(e) => {
                e.preventDefault();
                setTerm(draftQuery.trim());
              }}
            >
              <Input
                value={draftQuery}
                onChange={(e) => setDraftQuery(e.target.value)}
                placeholder={t("research.advisors.topicPlaceholder")}
                maxLength={200}
              />
              <Button type="submit" variant="outline" disabled={draftQuery.trim().length < 2}>
                <Search className="h-4 w-4" />
                <span className="sr-only">{t("research.advisors.topicSearch")}</span>
              </Button>
            </form>
            <p className="text-xs text-muted-foreground">{t("research.advisors.topicHint")}</p>
            {suggestions.isFetching && <Loader2 className="h-4 w-4 animate-spin text-muted-foreground" />}
            {suggestions.isError && <ErrorText error={suggestions.error} />}
            {suggestions.data && suggestions.data.topics.length === 0 && (
              <p className="text-xs text-muted-foreground">{t("research.advisors.topicNone")}</p>
            )}
            <ul className="max-h-72 space-y-1.5 overflow-y-auto">
              {suggestions.data?.topics.map((topic) => {
                const chosen = topics.some((tp) => tp.openalex_id === topic.openalex_id);
                return (
                  <li key={topic.openalex_id}>
                    <button
                      type="button"
                      onClick={() => addTopic(topic)}
                      disabled={chosen || topics.length >= MAX_TOPICS}
                      className={cn(
                        "w-full rounded-md border p-2 text-left text-xs transition-colors",
                        chosen ? "border-primary bg-primary/5" : "hover:border-primary/40 disabled:opacity-50",
                      )}
                    >
                      <span className="flex items-center gap-1.5 font-medium">
                        <Plus className="h-3 w-3" />
                        {topic.display_name}
                      </span>
                      <span className="mt-0.5 block text-muted-foreground">
                        {[topic.field, topic.subfield].filter(Boolean).join(" / ")} ·{" "}
                        {t("research.advisors.topicWorks", { n: topic.works_count.toLocaleString() })}
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
            <SourceNotes notes={suggestions.data?.notes} />
            {topics.length > 0 && (
              <div className="space-y-1.5">
                <p className="text-xs font-medium">{t("research.advisors.topicSelected")}</p>
                <div className="flex flex-wrap gap-1.5">
                  {topics.map((topic) => (
                    <Badge key={topic.openalex_id} variant="secondary" className="gap-1">
                      {topic.display_name}
                      <button
                        type="button"
                        onClick={() => setTopics(topics.filter((tp) => tp.openalex_id !== topic.openalex_id))}
                        aria-label={t("research.outreach.remove")}
                      >
                        <X className="h-3 w-3" />
                      </button>
                    </Badge>
                  ))}
                </div>
                {topics.length >= MAX_TOPICS && (
                  <p className="text-xs text-muted-foreground">{t("research.advisors.topicMax")}</p>
                )}
              </div>
            )}
          </Card>

          <Card className="space-y-3 p-4">
            <p className="text-sm font-semibold">{t("research.advisors.step2")}</p>
            <label className="block space-y-1 text-xs">
              <span className="font-medium">{t("research.advisors.countries")}</span>
              <Input value={countries} onChange={(e) => setCountries(e.target.value)} placeholder="US, GB" maxLength={60} />
              <span className="text-muted-foreground">{t("research.advisors.countriesHint")}</span>
            </label>
            <label className="block space-y-1 text-xs">
              <span className="font-medium">{t("research.advisors.institutions")}</span>
              <Textarea value={institutions} onChange={(e) => setInstitutions(e.target.value)} rows={3} maxLength={2000} />
              <span className="text-muted-foreground">{t("research.advisors.institutionsHint")}</span>
            </label>
            <div className="space-y-1 text-xs">
              <span className="font-medium">{t("research.advisors.stage")}</span>
              <div className="flex gap-1.5">
                {(["any", "early", "established"] as const).map((option) => (
                  <button
                    key={option}
                    type="button"
                    onClick={() => setPref(option)}
                    className={cn(
                      "flex-1 rounded-md border px-2 py-1.5 font-medium transition-colors",
                      pref === option ? "border-primary bg-primary text-primary-foreground" : "bg-card hover:bg-muted/40",
                    )}
                  >
                    {t(`research.advisors.stage.${option}`)}
                  </button>
                ))}
              </div>
            </div>
            <Button className="w-full" disabled={!topics.length || search.isPending} onClick={() => search.mutate()}>
              {search.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
              {search.isPending ? t("research.advisors.searching") : t("research.advisors.search")}
            </Button>
            <QuotaLine feature="advisor_search" />
            {search.isError && <ErrorText error={search.error} />}
          </Card>
        </div>

        <div className="space-y-4">
          {result && (
            <>
              <Card className="space-y-2 p-4">
                <p className="text-sm font-semibold">{t("research.advisors.weightsTitle")}</p>
                <p className="text-xs text-muted-foreground">
                  {t("research.advisors.weightsBody", { year: result.since_year, n: result.deep_checked })}
                </p>
                <ul className="grid grid-cols-1 gap-x-6 gap-y-1 text-xs sm:grid-cols-2">
                  {Object.entries(result.weights).map(([key, weight]) => (
                    <li key={key} className="flex justify-between gap-2">
                      <span>{t(`research.weight.${key}`)}</span>
                      <span className="tabular-nums text-muted-foreground">{Math.round(weight * 100)}%</span>
                    </li>
                  ))}
                </ul>
                <p className="text-xs text-muted-foreground">{t("research.advisors.trainees")}</p>
                <SourceNotes notes={result.notes} />
              </Card>
              <p className="text-sm font-medium">{t("research.advisors.results", { n: result.candidates.length })}</p>
              {result.candidates.length === 0 && (
                <p className="text-sm text-muted-foreground">{t("research.advisors.empty")}</p>
              )}
              {result.candidates.map((c) => (
                <CandidateCard
                  key={c.openalex_id}
                  candidate={c}
                  weights={result.weights}
                  saved={savedIds.has(c.openalex_id)}
                  saving={save.isPending && save.variables === c.openalex_id}
                  onSave={() => save.mutate(c.openalex_id)}
                />
              ))}
              {save.isError && <ErrorText error={save.error} />}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

function CandidateCard({
  candidate: c,
  weights,
  saved,
  saving,
  onSave,
}: {
  candidate: Candidate;
  weights: Record<string, number>;
  saved: boolean;
  saving: boolean;
  onSave: () => void;
}) {
  const { t } = useI18n();
  return (
    <Card className="space-y-3 p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <Link href={`/research/advisors/${c.openalex_id}`} className="text-base font-semibold hover:text-primary">
            {c.display_name}
          </Link>
          <p className="text-xs text-muted-foreground">
            {c.institutions.map((i) => i.name).join("; ")} · {t(`research.stage.${c.career_stage}`)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge variant="outline">{t("research.advisors.score", { score: c.score.toFixed(2) })}</Badge>
          <Button size="sm" variant={saved ? "secondary" : "outline"} disabled={saved || saving} onClick={onSave}>
            {saving ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : saved ? (
              <BookmarkCheck className="h-3.5 w-3.5" />
            ) : (
              <Bookmark className="h-3.5 w-3.5" />
            )}
            {saved ? t("research.advisors.saved") : t("research.advisors.save")}
          </Button>
        </div>
      </div>

      <ul className="grid grid-cols-1 gap-1 sm:grid-cols-2">
        {Object.entries(c.components).map(([key, value]) => (
          <li key={key} className="text-[11px]">
            <div className="flex justify-between text-muted-foreground">
              <span>{t(`research.weight.${key}`)}</span>
              <span className="tabular-nums">
                {value.toFixed(2)} × {Math.round((weights[key] ?? 0) * 100)}%
              </span>
            </div>
            <div className="h-1 rounded bg-muted">
              <div className="h-1 rounded bg-primary" style={{ width: `${Math.round(value * 100)}%` }} />
            </div>
          </li>
        ))}
      </ul>

      <ul className="space-y-0.5 text-xs">
        {c.facts.map((f, i) => (
          <li key={`${f.label}-${i}`}>
            <span className="text-muted-foreground">{t(`research.fact.${f.label}`)}: </span>
            <ExternalSource href={f.source_url}>{f.value}</ExternalSource>
          </li>
        ))}
      </ul>
      {c.facts.some((f) => f.label === "h_index") && (
        <p className="text-[11px] text-muted-foreground">{t("research.hIndexCaveat")}</p>
      )}
      {!c.checks.grants && <p className="text-[11px] text-muted-foreground">{t("research.advisors.grantsUnchecked")}</p>}

      <EvidenceChecklist items={c.evidence_checklist} cardHref={`/research/advisors/${c.openalex_id}`} />

      <div className="flex justify-end">
        <Link href={`/research/advisors/${c.openalex_id}`} className="inline-flex items-center gap-1 text-xs font-medium text-primary">
          {t("research.advisors.openCard")} <ExternalLink className="h-3 w-3" />
        </Link>
      </div>
    </Card>
  );
}

export function EvidenceChecklist({ items, cardHref }: { items: EvidenceItem[]; cardHref?: string }) {
  const { t } = useI18n();
  return (
    <div className="rounded-md border border-dashed p-3 text-xs">
      <p className="mb-1.5 font-semibold">{t("research.evidence.title")}</p>
      <ul className="space-y-1">
        {items.map((item) => {
          const href = item.search_url ?? cardHref;
          return (
            <li key={item.key} className="flex items-center gap-2">
              <input type="checkbox" className="h-3.5 w-3.5" aria-label={t(`research.evidence.${item.key}`)} />
              {href ? (
                <a
                  href={href}
                  target={item.search_url ? "_blank" : undefined}
                  rel="noopener noreferrer"
                  className="underline decoration-dotted underline-offset-2"
                >
                  {t(`research.evidence.${item.key}`)}
                </a>
              ) : (
                <span>{t(`research.evidence.${item.key}`)}</span>
              )}
            </li>
          );
        })}
      </ul>
      <p className="mt-2 text-muted-foreground">{t("research.evidence.note")}</p>
    </div>
  );
}
