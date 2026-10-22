"use client";

import { useState } from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Loader2, Quote } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { researchApi, researchKeys, type CitationResult, type CitationStatus } from "@/lib/research-api";
import {
  ErrorText,
  ExternalSource,
  QuotaLine,
  ResearchConsentCard,
  ResearchHeader,
  SourceNotes,
  formatDate,
} from "./ResearchShared";

const STATUS_STYLE: Record<CitationStatus, string> = {
  verified: "border-green-600/40 bg-green-50 text-green-800 dark:bg-green-950 dark:text-green-300",
  metadata_mismatch: "border-amber-500/40 bg-amber-50 text-amber-800 dark:bg-amber-950 dark:text-amber-300",
  not_found: "border-red-500/40 bg-red-50 text-red-800 dark:bg-red-950 dark:text-red-300",
  retracted: "border-red-700/50 bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200",
  preprint_only: "border-sky-500/40 bg-sky-50 text-sky-800 dark:bg-sky-950 dark:text-sky-300",
  unresolved: "border-muted-foreground/30 bg-muted text-muted-foreground",
};
const ORDER: CitationStatus[] = ["retracted", "not_found", "metadata_mismatch", "preprint_only", "verified", "unresolved"];

export function CitationChecker() {
  const { locale, t } = useI18n();
  const queryClient = useQueryClient();
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const runId = params.get("check");
  const [text, setText] = useState("");

  const saved = useQuery({
    queryKey: researchKeys.citation(runId ?? ""),
    queryFn: () => researchApi.citationRun(runId ?? ""),
    enabled: !!runId,
    retry: false,
  });
  const run = useMutation({
    mutationFn: () => researchApi.checkCitations(text),
    onSuccess: (data) => {
      queryClient.setQueryData(researchKeys.citation(data.id), data);
      router.replace(`${pathname}?check=${data.id}`);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: researchKeys.quota }),
  });
  const data = run.data ?? saved.data;

  return (
    <div className="mx-auto w-full max-w-6xl px-6 py-8 lg:px-10">
      <ResearchHeader title={t("research.citations.title")} subtitle={t("research.citations.subtitle")} />
      <ResearchConsentCard />
      <Card className="mb-6 space-y-3 p-4">
        <Textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          rows={10}
          maxLength={30000}
          placeholder={t("research.citations.placeholder")}
          className="font-mono text-xs"
        />
        <div className="flex flex-wrap items-center gap-3">
          <Button onClick={() => run.mutate()} disabled={run.isPending || text.trim().length < 10}>
            {run.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <Quote className="h-4 w-4" />}
            {run.isPending ? t("research.citations.running") : t("research.citations.run")}
          </Button>
          <QuotaLine feature="citation_check" />
        </div>
        <p className="text-xs text-muted-foreground">{t("research.citations.hint")}</p>
        <p className="text-xs text-muted-foreground">{t("research.citations.aiHint")}</p>
        {run.isError && <ErrorText error={run.error} />}
        {saved.isError && <ErrorText error={saved.error} />}
      </Card>

      {data && (
        <div className="space-y-4">
          <div className="flex flex-wrap items-center gap-2">
            <p className="text-sm font-semibold">{t("research.citations.summary", { total: data.summary.total })}</p>
            {ORDER.filter((s) => data.summary.counts[s]).map((s) => (
              <Badge key={s} variant="outline" className={STATUS_STYLE[s]}>
                {t(`research.cstatus.${s}`)}: {data.summary.counts[s]}
              </Badge>
            ))}
            {data.expires_at && (
              <span className="text-xs text-muted-foreground">
                {t("research.citations.expires", { date: formatDate(data.expires_at, locale) })}
              </span>
            )}
          </div>
          {data.summary.llm_structured > 0 && (
            <p className="text-xs text-muted-foreground">
              {t("research.citations.llmStructured", { n: data.summary.llm_structured })}
            </p>
          )}
          <SourceNotes notes={data.summary.notes} />
          <div className="overflow-x-auto rounded-lg border">
            <table className="w-full text-left text-xs">
              <thead className="bg-muted/50">
                <tr>
                  <th className="w-8 px-3 py-2">#</th>
                  <th className="px-3 py-2">{t("research.citations.ref")}</th>
                  <th className="w-36 px-3 py-2">{t("research.citations.status")}</th>
                  <th className="px-3 py-2">{t("research.citations.details")}</th>
                </tr>
              </thead>
              <tbody>
                {data.results.map((r) => (
                  <ResultRow key={r.index} result={r} />
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function ResultRow({ result: r }: { result: CitationResult }) {
  const { t } = useI18n();
  const show = (value: string | number | null) => (value === null || value === "" ? t("research.citations.missing") : String(value));
  return (
    <tr className="border-t align-top">
      <td className="px-3 py-2 tabular-nums text-muted-foreground">{r.index}</td>
      <td className="max-w-md px-3 py-2">{r.raw}</td>
      <td className="px-3 py-2">
        <Badge variant="outline" className={cn("whitespace-nowrap", STATUS_STYLE[r.status])}>
          {t(`research.cstatus.${r.status}`)}
        </Badge>
        <p className="mt-1 text-[11px] text-muted-foreground">
          {r.reason ? t(`research.reason.${r.reason}`) : t(`research.cstatusHint.${r.status}`)}
        </p>
      </td>
      <td className="space-y-1.5 px-3 py-2">
        {r.mismatches.map((m) => (
          <p key={m.field} className="text-amber-800 dark:text-amber-300">
            {t("research.citations.wrong", {
              field: t(`research.field.${m.field}`),
              given: show(m.given),
              correct: show(m.correct),
            })}
          </p>
        ))}
        {r.notes.map((n) => (
          <p key={n} className="text-muted-foreground">{t(`research.cnote.${n}`)}</p>
        ))}
        {r.retraction && (
          <p>
            <ExternalSource href={r.retraction.url}>{t("research.citations.retraction")}</ExternalSource>
          </p>
        )}
        {r.match && (
          <p className="text-muted-foreground">
            {t("research.citations.matched")}:{" "}
            <ExternalSource href={r.match.url}>{r.match.title}</ExternalSource>
            {" · "}
            <ExternalSource href={r.match.source_url}>{t(`research.source.${r.match.source}`)}</ExternalSource>
          </p>
        )}
        {r.published_version && (
          <p className="text-muted-foreground">
            {t("research.citations.published")}:{" "}
            <ExternalSource href={r.published_version.url}>{r.published_version.title}</ExternalSource>
          </p>
        )}
        {r.apa && <CopyBlock label={t("research.citations.apa")} text={r.apa} />}
        {r.bibtex && <CopyBlock label={t("research.citations.bibtex")} text={r.bibtex} mono />}
      </td>
    </tr>
  );
}

function CopyBlock({ label, text, mono }: { label: string; text: string; mono?: boolean }) {
  const { t } = useI18n();
  const [copied, setCopied] = useState(false);
  return (
    <details className="rounded-md border p-2">
      <summary className="cursor-pointer font-medium">{label}</summary>
      <pre className={cn("mt-1 whitespace-pre-wrap break-words", mono ? "font-mono" : "font-sans")}>{text}</pre>
      <Button
        size="sm"
        variant="ghost"
        className="mt-1"
        onClick={async () => {
          await navigator.clipboard.writeText(text);
          setCopied(true);
        }}
      >
        {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
        {copied ? t("research.citations.copied") : t("research.citations.copy")}
      </Button>
    </details>
  );
}
