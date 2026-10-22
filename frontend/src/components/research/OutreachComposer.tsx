"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, CircleCheck, CircleX, Copy, Loader2, Mail, Plus, Send, TriangleAlert, X } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import {
  mailtoLink,
  researchApi,
  researchKeys,
  type CitedWork,
  type OutreachChecks,
  type OutreachDraft,
  type OutreachInput,
  type WatchItem,
} from "@/lib/research-api";
import { ErrorText, QuotaLine, SourceNotes, formatDate } from "./ResearchShared";

const MAX_WORKS = 5;

function lastName(name: string): string {
  const parts = name.trim().split(/\s+/);
  return parts[parts.length - 1] ?? name;
}

function wordCount(text: string): number {
  return (text.match(/[\p{L}\p{N}]+(?:['’-][\p{L}\p{N}]+)*/gu) ?? []).length;
}

export function OutreachComposer({
  item,
  drafts,
  onClose,
}: {
  item: WatchItem;
  drafts: OutreachDraft[];
  onClose: () => void;
}) {
  const { t } = useI18n();
  const first = drafts.find((d) => !d.is_follow_up);
  const followUp = drafts.find((d) => d.is_follow_up);
  const [mode, setMode] = useState<"first" | "follow_up">(followUp ? "follow_up" : "first");
  const draft = mode === "first" ? first : followUp;
  const title =
    mode === "first"
      ? t("research.composer.title", { name: item.display_name })
      : t("research.composer.followUpTitle", { name: item.display_name });

  return (
    <Card className="mb-6 space-y-4 border-primary/40 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <h2 className="text-lg font-semibold">{title}</h2>
          {draft && <Badge variant={draft.state === "ready" ? "default" : "outline"}>{t(`research.state.${draft.state}`)}</Badge>}
        </div>
        <div className="flex gap-2">
          {(first?.state === "marked_sent" || followUp) && (
            <div className="flex rounded-md border text-xs">
              {(["first", "follow_up"] as const).map((m) => (
                <button
                  key={m}
                  type="button"
                  onClick={() => setMode(m)}
                  className={mode === m ? "bg-primary px-2 py-1 text-primary-foreground" : "px-2 py-1"}
                >
                  {m === "first" ? t("research.composer.firstEmail") : t("research.composer.followUp")}
                </button>
              ))}
            </div>
          )}
          <Button size="sm" variant="ghost" onClick={onClose} aria-label={t("research.composer.close")}>
            <X className="h-4 w-4" />
          </Button>
        </div>
      </div>
      <p className="text-xs text-muted-foreground">{t("research.composer.language")}</p>
      <DraftEditor key={`${mode}-${draft?.id ?? "new"}`} item={item} draft={draft} followUp={mode === "follow_up"} />
      {mode === "first" && first?.state === "marked_sent" && !followUp && (
        <div className="rounded-md border border-dashed p-3 text-xs">
          <p className="mb-2 text-muted-foreground">{t("research.composer.followUpHint")}</p>
          <Button size="sm" variant="outline" onClick={() => setMode("follow_up")}>
            {t("research.composer.followUp")}
          </Button>
        </div>
      )}
    </Card>
  );
}

function DraftEditor({ item, draft, followUp }: { item: WatchItem; draft?: OutreachDraft; followUp: boolean }) {
  const { locale, t } = useI18n();
  const queryClient = useQueryClient();
  const [subject, setSubject] = useState(draft?.subject ?? "");
  const [personal, setPersonal] = useState(draft?.personal_paragraph ?? "");
  const [body, setBody] = useState(draft?.body ?? "");
  const [works, setWorks] = useState<CitedWork[]>(draft?.cited_works ?? []);
  const [picking, setPicking] = useState(false);
  const [copied, setCopied] = useState(false);
  const sent = draft?.state === "marked_sent";

  const values: OutreachInput = {
    subject,
    body,
    personal_paragraph: followUp ? "" : personal,
    cited_works: followUp ? [] : works.filter((w) => w.title.trim().length >= 3),
  };
  const dirty =
    !draft ||
    draft.subject !== values.subject ||
    draft.body !== values.body ||
    draft.personal_paragraph !== values.personal_paragraph ||
    JSON.stringify(draft.cited_works) !== JSON.stringify(values.cited_works);

  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: researchKeys.outreach });
    queryClient.invalidateQueries({ queryKey: researchKeys.watchlist });
    queryClient.invalidateQueries({ queryKey: researchKeys.quota });
  };
  const persist = async (): Promise<OutreachDraft> => {
    if (!draft) return researchApi.createDraft({ ...values, watchlist_id: item.id, is_follow_up: followUp });
    if (dirty) return researchApi.updateDraft(draft.id, values);
    return draft;
  };
  const save = useMutation({ mutationFn: persist, onSuccess: refresh });
  const check = useMutation({
    mutationFn: async () => researchApi.checkDraft((await persist()).id),
    onSettled: refresh,
  });
  const markSent = useMutation({
    mutationFn: (id: string) => researchApi.markSent(id),
    onSuccess: refresh,
  });
  const card = useQuery({
    queryKey: researchKeys.lab(item.openalex_author_id),
    queryFn: () => researchApi.labCard(item.openalex_author_id),
    enabled: picking,
  });

  const insertTemplate = () => {
    const key = followUp ? "research.composer.followUpTemplate" : "research.composer.template";
    setBody(t(key, { last: lastName(item.display_name), personal: personal.trim() || "[your paragraph]" }));
    if (!subject) setSubject(t("research.composer.subjectTemplate"));
  };
  const copy = async () => {
    await navigator.clipboard.writeText(`${subject}\n\n${body}`);
    setCopied(true);
  };
  const checks: OutreachChecks = check.data?.checks ?? draft?.checks ?? {};
  const busy = save.isPending || check.isPending || markSent.isPending;

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-[1fr_340px]">
      <div className="space-y-3">
        <label className="block space-y-1 text-xs">
          <span className="font-medium">{t("research.composer.subject")}</span>
          <Input value={subject} onChange={(e) => setSubject(e.target.value)} maxLength={300} disabled={sent} />
        </label>
        {!followUp && (
          <label className="block space-y-1 text-xs">
            <span className="font-medium">{t("research.composer.personal")}</span>
            <Textarea value={personal} onChange={(e) => setPersonal(e.target.value)} rows={5} maxLength={3000} disabled={sent} />
            <span className="flex justify-between text-muted-foreground">
              <span>{t("research.composer.personalHint")}</span>
              <span className="shrink-0 tabular-nums">{t("research.composer.wordCount", { n: wordCount(personal) })}</span>
            </span>
          </label>
        )}
        {!followUp && (
          <div className="space-y-2 text-xs">
            <p className="font-medium">{t("research.composer.cited")}</p>
            <p className="text-muted-foreground">{t("research.composer.citedHint")}</p>
            {works.map((w, i) => (
              <div key={i} className="grid grid-cols-1 gap-1.5 rounded-md border p-2 sm:grid-cols-[2fr_1fr_auto]">
                <Input
                  value={w.title}
                  placeholder={t("research.composer.workTitle")}
                  onChange={(e) => setWorks(works.map((x, j) => (j === i ? { ...x, title: e.target.value } : x)))}
                  maxLength={500}
                  disabled={sent}
                />
                <Input
                  value={w.doi ?? ""}
                  placeholder={t("research.composer.workDoi")}
                  onChange={(e) => setWorks(works.map((x, j) => (j === i ? { ...x, doi: e.target.value } : x)))}
                  maxLength={200}
                  disabled={sent}
                />
                <Button size="sm" variant="ghost" onClick={() => setWorks(works.filter((_, j) => j !== i))} disabled={sent}>
                  {t("research.composer.removeWork")}
                </Button>
              </div>
            ))}
            {!sent && works.length < MAX_WORKS && (
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => setWorks([...works, { title: "", doi: "" }])}>
                  <Plus className="h-3.5 w-3.5" /> {t("research.composer.addWork")}
                </Button>
                <Button size="sm" variant="outline" onClick={() => setPicking(!picking)}>
                  {t("research.composer.pickWork")}
                </Button>
              </div>
            )}
            {picking && card.isLoading && <Loader2 className="h-4 w-4 animate-spin" />}
            {picking && card.isError && <ErrorText error={card.error} />}
            {picking && card.data && (
              <ul className="max-h-48 space-y-1 overflow-y-auto rounded-md border p-2">
                {card.data.works.map((w) => (
                  <li key={w.openalex_id}>
                    <button
                      type="button"
                      className="w-full text-left hover:text-primary disabled:opacity-50"
                      disabled={works.length >= MAX_WORKS || works.some((x) => x.title === w.title)}
                      onClick={() => setWorks([...works, { title: w.title, doi: w.doi ?? "", url: w.url }])}
                    >
                      {w.title} {w.year ? `(${w.year})` : ""}
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        <label className="block space-y-1 text-xs">
          <span className="flex items-center justify-between font-medium">
            {t("research.composer.body")}
            {!sent && (
              <button type="button" className="font-normal text-primary underline" onClick={insertTemplate}>
                {t("research.composer.insertTemplate")}
              </button>
            )}
          </span>
          <Textarea value={body} onChange={(e) => setBody(e.target.value)} rows={14} maxLength={6000} disabled={sent} className="font-mono text-xs" />
          <span className="text-muted-foreground">{t("research.composer.wordCount", { n: wordCount(body) })}</span>
        </label>

        {!sent && (
          <div className="flex flex-wrap items-center gap-2">
            <Button size="sm" variant="outline" onClick={() => save.mutate()} disabled={busy || !dirty}>
              {save.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {save.isPending ? t("research.composer.saving") : dirty ? t("research.composer.saveDraft") : t("research.composer.saved")}
            </Button>
            <Button size="sm" onClick={() => check.mutate()} disabled={busy || !body.trim()}>
              {check.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {check.isPending ? t("research.composer.checking") : t("research.composer.runChecks")}
            </Button>
            <QuotaLine feature="outreach_check" />
          </div>
        )}
        {save.isError && <ErrorText error={save.error} />}
        {check.isError && <ErrorText error={check.error} />}

        <div className="space-y-2 rounded-md bg-muted/40 p-3 text-xs">
          <p className="text-muted-foreground">{t("research.composer.sendNote")}</p>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={copy} disabled={!body.trim()}>
              {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
              {copied ? t("research.composer.copied") : t("research.composer.copy")}
            </Button>
            <a
              href={mailtoLink(subject, body)}
              className="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 font-medium hover:bg-accent"
            >
              <Mail className="h-3.5 w-3.5" /> {t("research.composer.openMail")}
            </a>
            {draft && !sent && (
              <Button
                size="sm"
                onClick={() => markSent.mutate(draft.id)}
                disabled={busy || dirty || draft.state !== "ready"}
                title={t("research.composer.markSentHint")}
              >
                {markSent.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
                {t("research.composer.markSent")}
              </Button>
            )}
          </div>
          {!sent && <p className="text-muted-foreground">{t("research.composer.markSentHint")}</p>}
          {sent && draft?.marked_sent_at && (
            <p className="font-medium">{t("research.composer.sentOn", { date: formatDate(draft.marked_sent_at, locale) })}</p>
          )}
          {markSent.isError && <ErrorText error={markSent.error} />}
        </div>
      </div>

      <ChecksPanel checks={checks} stale={dirty && !!checks.items} />
    </div>
  );
}

function ChecksPanel({ checks, stale }: { checks: OutreachChecks; stale: boolean }) {
  const { t } = useI18n();
  if (!checks.items) {
    return (
      <div className="rounded-md border border-dashed p-3 text-xs text-muted-foreground">
        <p className="mb-1 font-semibold text-foreground">{t("research.check.title")}</p>
        {t("research.check.failed")}
      </div>
    );
  }
  return (
    <div className="space-y-2 rounded-md border p-3 text-xs">
      <p className="font-semibold">{t("research.check.title")}</p>
      <p className={checks.passed && !stale ? "text-green-700 dark:text-green-400" : "text-muted-foreground"}>
        {checks.passed && !stale ? t("research.check.passed") : t("research.check.failed")}
      </p>
      <ul className="space-y-1.5">
        {checks.items.map((item) => {
          const params = Object.fromEntries(
            Object.entries(item.params).map(([k, v]) => [k, Array.isArray(v) ? v.join(", ") : String(v ?? "")]),
          );
          const found = Array.isArray(item.params.found) ? (item.params.found as string[]) : [];
          return (
            <li key={item.key} className="flex items-start gap-1.5">
              {item.passed ? (
                <CircleCheck className="mt-0.5 h-3.5 w-3.5 shrink-0 text-green-600" />
              ) : (
                <CircleX className="mt-0.5 h-3.5 w-3.5 shrink-0 text-destructive" />
              )}
              <span>
                {t(`research.check.${item.key}`, params)}
                {!item.passed && found.length > 0 && (
                  <span className="block text-muted-foreground">{t("research.check.found", { items: found.join(", ") })}</span>
                )}
              </span>
            </li>
          );
        })}
      </ul>
      {checks.cited_works?.map((c) => (
        <p key={c.title} className="text-muted-foreground">
          {c.title}: {t(`research.cstatus.${c.status}`)}
          {c.match && c.match.title !== c.title ? ` (${c.match.title})` : ""}
        </p>
      ))}
      {checks.warnings?.map((w) => (
        <p key={w.key} className="flex items-start gap-1.5 text-amber-700 dark:text-amber-400">
          <TriangleAlert className="mt-0.5 h-3.5 w-3.5 shrink-0" />
          {t(`research.check.warn.${w.key}`, {
            openalex: Array.isArray(w.params.openalex) ? (w.params.openalex as string[]).join(", ") : "",
          })}
        </p>
      ))}
      <SourceNotes notes={checks.notes} />
    </div>
  );
}
