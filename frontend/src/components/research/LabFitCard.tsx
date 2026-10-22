"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Bookmark, BookmarkCheck, Loader2, Mail, Sparkles } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { researchApi, researchKeys } from "@/lib/research-api";
import { EvidenceChecklist } from "./AdvisorFinder";
import {
  ErrorText,
  ExternalSource,
  ResearchConsentCard,
  ResearchHeader,
  SourceNotes,
  formatDate,
  useResearchQuota,
} from "./ResearchShared";

export function LabFitCard({ id }: { id: string }) {
  const { locale, t } = useI18n();
  const queryClient = useQueryClient();
  const [language, setLanguage] = useState<"vi" | "en">(locale === "vi" ? "vi" : "en");
  const card = useQuery({ queryKey: researchKeys.lab(id), queryFn: () => researchApi.labCard(id), retry: false });
  const quota = useResearchQuota();
  const watchlist = useQuery({ queryKey: researchKeys.watchlist, queryFn: researchApi.watchlist });
  const saved = watchlist.data?.find((w) => w.openalex_author_id === id);
  const save = useMutation({
    mutationFn: () => researchApi.addToWatchlist(id),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: researchKeys.watchlist }),
  });
  const summary = useMutation({
    mutationFn: () => researchApi.labSummary(id, language),
    onSettled: () => queryClient.invalidateQueries({ queryKey: researchKeys.quota }),
  });
  const credits = quota.data?.lab_summary_credits ?? 2;

  return (
    <div className="mx-auto w-full max-w-5xl px-6 py-8 lg:px-10">
      <Link href="/research/advisors" className="mb-4 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3.5 w-3.5" /> {t("research.lab.back")}
      </Link>
      <ResearchHeader title={card.data?.display_name ?? t("research.lab.metaTitle")} subtitle={t("research.evidence.note")} />
      <ResearchConsentCard />
      {card.isLoading && <Skeleton className="h-64 w-full" />}
      {card.isError && <ErrorText error={card.error} />}
      {card.data && (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-[1fr_320px]">
          <div className="space-y-4">
            <Card className="space-y-3 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="text-sm">
                  <p className="text-xs text-muted-foreground">{t("research.lab.institutions")}</p>
                  {card.data.institutions.map((i) => (
                    <p key={i.source_url + i.name}>
                      <ExternalSource href={i.source_url}>{i.name}</ExternalSource>
                      {i.country_code ? ` (${i.country_code})` : ""}
                    </p>
                  ))}
                </div>
                <div className="flex gap-2">
                  <Button size="sm" variant={saved ? "secondary" : "outline"} disabled={!!saved || save.isPending} onClick={() => save.mutate()}>
                    {saved ? <BookmarkCheck className="h-3.5 w-3.5" /> : <Bookmark className="h-3.5 w-3.5" />}
                    {saved ? t("research.advisors.saved") : t("research.advisors.save")}
                  </Button>
                  {saved && (
                    <Link href={`/research/outreach?watch=${saved.id}`} className="inline-flex h-8 items-center gap-1.5 rounded-md bg-primary px-3 text-xs font-medium text-primary-foreground">
                      <Mail className="h-3.5 w-3.5" /> {t("research.lab.compose")}
                    </Link>
                  )}
                </div>
              </div>
              {save.isError && <ErrorText error={save.error} />}
              {card.data.topics.length > 0 && (
                <div>
                  <p className="mb-1 text-xs text-muted-foreground">{t("research.lab.topics")}</p>
                  <div className="flex flex-wrap gap-1.5">
                    {card.data.topics.map((topic) => (
                      <Badge key={topic} variant="secondary">{topic}</Badge>
                    ))}
                  </div>
                </div>
              )}
              <div>
                <p className="mb-1 text-xs text-muted-foreground">{t("research.lab.metrics")}</p>
                <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
                  {card.data.metrics.map((m) => (
                    <li key={m.label}>
                      <span className="text-muted-foreground">{t(`research.fact.${m.label}`)}: </span>
                      <ExternalSource href={m.source_url}>{m.value}</ExternalSource>
                    </li>
                  ))}
                  <li className="text-muted-foreground">{t(`research.stage.${card.data.career_stage}`)}</li>
                </ul>
                <p className="mt-1 text-[11px] text-muted-foreground">{t("research.hIndexCaveat")}</p>
              </div>
              <SourceNotes notes={card.data.notes} />
            </Card>

            <Card className="p-4">
              <p className="mb-2 text-sm font-semibold">{t("research.lab.works")}</p>
              {card.data.works.length === 0 && <p className="text-xs text-muted-foreground">{t("research.lab.worksNone")}</p>}
              <ol className="space-y-2 text-sm">
                {card.data.works.map((w) => (
                  <li key={w.openalex_id}>
                    <ExternalSource href={w.url}>{w.title}</ExternalSource>
                    <span className="block text-xs text-muted-foreground">
                      {[w.year, w.venue].filter(Boolean).join(" · ")}
                      {w.arxiv_url && (
                        <>
                          {" · "}
                          <ExternalSource href={w.arxiv_url}>arXiv</ExternalSource>
                        </>
                      )}
                      {" · "}
                      <ExternalSource href={w.source_url}>OpenAlex</ExternalSource>
                    </span>
                  </li>
                ))}
              </ol>
            </Card>

            <Card className="space-y-3 p-4">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-primary" />
                <p className="text-sm font-semibold">{t("research.lab.summaryTitle")}</p>
              </div>
              <p className="text-xs text-muted-foreground">{t("research.lab.summaryBody", { credits })}</p>
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span>{t("research.lab.summaryLang")}:</span>
                {(["vi", "en"] as const).map((lang) => (
                  <button
                    key={lang}
                    type="button"
                    onClick={() => setLanguage(lang)}
                    className={cn(
                      "rounded-md border px-2 py-1",
                      language === lang ? "border-primary bg-primary text-primary-foreground" : "hover:bg-muted/40",
                    )}
                  >
                    {t(lang === "vi" ? "research.lab.summaryVi" : "research.lab.summaryEn")}
                  </button>
                ))}
                <Button size="sm" onClick={() => summary.mutate()} disabled={summary.isPending || !card.data.works.length}>
                  {summary.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
                  {summary.isPending ? t("research.lab.summarizing") : t("research.lab.summaryButton", { credits })}
                </Button>
              </div>
              {summary.isError && <ErrorText error={summary.error} />}
              {summary.data && (
                <div className="space-y-3 rounded-md bg-muted/40 p-3 text-sm">
                  <p className="leading-relaxed">{summary.data.summary}</p>
                  <div>
                    <p className="mb-1 text-xs font-semibold">{t("research.lab.summaryQuestions")}</p>
                    <ol className="list-decimal space-y-1 pl-5">
                      {summary.data.questions.map((q) => (
                        <li key={q}>{q}</li>
                      ))}
                    </ol>
                  </div>
                  <div>
                    <p className="mb-1 text-xs font-semibold">{t("research.lab.summaryCites")}</p>
                    <ul className="space-y-0.5 text-xs">
                      {summary.data.cited_works.map((w) => (
                        <li key={w.url}>
                          <ExternalSource href={w.url}>{w.title}</ExternalSource> {w.year ? `(${w.year})` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                  <p className="text-[11px] text-muted-foreground">{t("research.lab.summaryDisclaimer")}</p>
                </div>
              )}
            </Card>
          </div>

          <div className="space-y-4">
            <EvidenceChecklist items={card.data.evidence_checklist} />

            <Card className="space-y-2 p-4 text-xs">
              <p className="text-sm font-semibold">{t("research.lab.students")}</p>
              <p className="text-muted-foreground">{t("research.lab.studentsHint")}</p>
              {card.data.likely_students.length === 0 ? (
                <p className="text-muted-foreground">{t("research.lab.studentsNone")}</p>
              ) : (
                <ul className="space-y-1">
                  {card.data.likely_students.map((s) => (
                    <li key={s.openalex_id}>
                      <ExternalSource href={s.source_url}>{s.display_name}</ExternalSource>{" "}
                      <span className="text-muted-foreground">{t("research.lab.sharedWorks", { n: s.shared_works })}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card className="space-y-2 p-4 text-xs">
              <p className="text-sm font-semibold">{t("research.lab.grants")}</p>
              {!card.data.grants_checked && <p className="text-muted-foreground">{t("research.lab.grantsUnchecked")}</p>}
              {card.data.grants_checked && card.data.grants.length === 0 && (
                <p className="text-muted-foreground">{t("research.lab.grantsNone")}</p>
              )}
              <ul className="space-y-1.5">
                {card.data.grants.map((g) => (
                  <li key={g.source_url}>
                    <ExternalSource href={g.source_url}>{g.title || `${g.agency} ${g.award_id}`}</ExternalSource>
                    <span className="block text-muted-foreground">
                      {g.agency} {g.award_id} · {t("research.lab.endsOn", { date: formatDate(g.end_date, locale) })}
                    </span>
                  </li>
                ))}
              </ul>
            </Card>

            {card.data.orcid_employments.length > 0 && (
              <Card className="space-y-1.5 p-4 text-xs">
                <p className="text-sm font-semibold">{t("research.lab.orcid")}</p>
                {card.data.orcid_employments.map((e) => (
                  <p key={`${e.organization}-${e.start_year}`}>
                    <ExternalSource href={e.source_url}>{e.organization}</ExternalSource>
                    <span className="text-muted-foreground">
                      {e.role_title ? `, ${e.role_title}` : ""} ({e.start_year ?? "?"} - {e.current ? t("research.lab.current") : e.end_year})
                    </span>
                  </p>
                ))}
              </Card>
            )}

            <Card className="space-y-1.5 p-4 text-xs">
              <p className="text-sm font-semibold">{t("research.lab.links")}</p>
              <p><ExternalSource href={card.data.links.openalex}>{t("research.lab.openalex")}</ExternalSource></p>
              {card.data.links.orcid && <p><ExternalSource href={card.data.links.orcid}>{t("research.lab.orcidLink")}</ExternalSource></p>}
              {card.data.links.semantic_scholar && (
                <p><ExternalSource href={card.data.links.semantic_scholar}>{t("research.lab.semanticScholar")}</ExternalSource></p>
              )}
              {card.data.links.dblp.map((href) => (
                <p key={href}><ExternalSource href={href}>{t("research.lab.dblp")}</ExternalSource></p>
              ))}
              {card.data.links.arxiv.length > 0 && (
                <p>
                  {t("research.lab.arxiv")}:{" "}
                  {card.data.links.arxiv.map((href, i) => (
                    <span key={href}>
                      {i > 0 && ", "}
                      <ExternalSource href={href}>{href.split("/abs/")[1] ?? href}</ExternalSource>
                    </span>
                  ))}
                </p>
              )}
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}
