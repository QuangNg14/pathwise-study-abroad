"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Loader2, ShieldCheck, Sparkles } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import {
  AI_DOCUMENT_FEEDBACK_CONSENT_REQUIRED,
  applyApi,
  applyKeys,
  errorDetail,
  errorStatus,
  type CoachComment,
  type CoachFeedback,
} from "@/lib/apply-api";

const LEVEL_STYLE = {
  strong: "bg-emerald-500/10 text-emerald-700",
  developing: "bg-amber-500/10 text-amber-700",
  missing: "bg-rose-500/10 text-rose-700",
} as const;

export function CoachPanel({
  documentId,
  versionId,
  feedback,
}: {
  documentId: string;
  versionId: string | null;
  feedback: CoachFeedback | null;
}) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: applyKeys.coachStatus, queryFn: applyApi.coachStatus });
  const [names, setNames] = useState("");
  const [language, setLanguage] = useState<"en" | "vi">(locale === "vi" ? "vi" : "en");

  const run = useMutation({
    mutationFn: () =>
      applyApi.coach(documentId, {
        version_id: versionId ?? undefined,
        professor_names: names
          .split(",")
          .map((n) => n.trim())
          .filter(Boolean)
          .slice(0, 10),
        language,
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: applyKeys.coachStatus });
      queryClient.invalidateQueries({ queryKey: applyKeys.document(documentId) });
      queryClient.invalidateQueries({ queryKey: applyKeys.versions(documentId) });
      queryClient.invalidateQueries({ queryKey: applyKeys.authorship(documentId) });
      if (versionId) queryClient.invalidateQueries({ queryKey: applyKeys.version(documentId, versionId) });
    },
  });

  const grant = useMutation({
    mutationFn: applyApi.grantDocumentConsent,
    onSuccess: () => {
      run.reset();
      queryClient.invalidateQueries({ queryKey: applyKeys.coachStatus });
    },
  });

  const shown = run.data && run.data.version_id === versionId ? run.data : feedback;
  const needsConsent =
    status.data?.consented === false || errorDetail(run.error) === AI_DOCUMENT_FEEDBACK_CONSENT_REQUIRED;
  const runError = run.error && errorDetail(run.error) !== AI_DOCUMENT_FEEDBACK_CONSENT_REQUIRED;

  return (
    <section className="space-y-4 rounded-lg border p-4" aria-label={t("apply.coach.title")}>
      <div>
        <h2 className="flex items-center gap-2 text-sm font-semibold">
          <Sparkles className="h-4 w-4" />
          {t("apply.coach.title")}
        </h2>
        <p className="mt-1 text-xs text-muted-foreground">{t("apply.coach.intro")}</p>
      </div>

      {needsConsent ? (
        <div className="space-y-3 rounded-md bg-muted/50 p-3 text-xs">
          <p className="flex items-center gap-2 font-medium">
            <ShieldCheck className="h-4 w-4" />
            {t("apply.consent.title")}
          </p>
          <ul className="list-disc space-y-1 pl-5 text-muted-foreground">
            <li>{t("apply.consent.what")}</li>
            <li>{t("apply.consent.who")}</li>
            <li>{t("apply.consent.openalex")}</li>
            <li>{t("apply.consent.noWriting")}</li>
            <li>{t("apply.consent.withdraw")}</li>
          </ul>
          <Button size="sm" onClick={() => grant.mutate()} disabled={grant.isPending}>
            {t("apply.consent.agree")}
          </Button>
        </div>
      ) : (
        <div className="space-y-2">
          <Input
            value={names}
            onChange={(e) => setNames(e.target.value)}
            placeholder={t("apply.coach.namesPlaceholder")}
            aria-label={t("apply.coach.namesPlaceholder")}
            maxLength={600}
          />
          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label={t("apply.coach.language")}
              value={language}
              onChange={(e) => setLanguage(e.target.value as "en" | "vi")}
              className="h-8 rounded-md border border-input bg-background px-2 text-xs"
            >
              <option value="en">{t("apply.coach.langEn")}</option>
              <option value="vi">{t("apply.coach.langVi")}</option>
            </select>
            <Button size="sm" onClick={() => run.mutate()} disabled={!versionId || run.isPending}>
              {run.isPending && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
              {t("apply.coach.run")}
            </Button>
            {status.data && (
              <span className="text-xs text-muted-foreground">
                {status.data.free_trial_available
                  ? t("apply.coach.freeTrial")
                  : t("apply.coach.cost", { n: status.data.cost })}
              </span>
            )}
          </div>
          {!versionId && <p className="text-xs text-muted-foreground">{t("apply.coach.saveFirst")}</p>}
          {runError && (
            <p className="text-xs text-destructive">
              {errorStatus(run.error) === 402 ? t("apply.coach.noCredits") : t("apply.coach.failed")}
            </p>
          )}
        </div>
      )}

      {shown && <CoachFeedbackView feedback={shown} />}
    </section>
  );
}

function commentText(c: { code: string | null; text: string; vars?: CoachComment["vars"] }, t: ReturnType<typeof useI18n>["t"]) {
  return c.code ? t(`apply.coach.code.${c.code}`, c.vars ?? undefined) : c.text;
}

export function CoachFeedbackView({ feedback }: { feedback: CoachFeedback }) {
  const { t } = useI18n();
  const general = feedback.comments.filter((c) => c.sentence_index === null);
  const bySentence = new Map<number, CoachComment[]>();
  for (const c of feedback.comments) {
    if (c.sentence_index === null) continue;
    bySentence.set(c.sentence_index, [...(bySentence.get(c.sentence_index) ?? []), c]);
  }

  return (
    <div className="space-y-4 text-sm">
      <p className="text-xs text-muted-foreground">
        {feedback.free_trial
          ? t("apply.coach.usedTrial")
          : t("apply.coach.charged", { n: feedback.credits_charged })}
      </p>

      {feedback.rubric.length > 0 && (
        <div>
          <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("apply.coach.rubric")}
          </h3>
          <ul className="space-y-1">
            {feedback.rubric.map((r) => (
              <li key={r.criterion} className="flex items-start gap-2 text-xs">
                <span className={cn("shrink-0 rounded px-1.5 py-0.5 font-medium", LEVEL_STYLE[r.level])}>
                  {t(`apply.coach.level.${r.level}`)}
                </span>
                <span>
                  <span className="font-medium">{t(`apply.criterion.${r.criterion}`)}</span>
                  {r.note && <span className="text-muted-foreground">: {commentText({ code: r.code, text: r.note }, t)}</span>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {general.length > 0 && (
        <ul className="space-y-1">
          {general.map((c, i) => (
            <li key={i} className="rounded-md bg-muted/50 p-2 text-xs">
              <span className="font-medium">{t(`apply.criterion.${c.criterion}`)}: </span>
              {commentText(c, t)}
            </li>
          ))}
        </ul>
      )}

      <div className="space-y-2">
        {[...bySentence.entries()].map(([index, comments]) => (
          <div key={index} className="grid gap-2 rounded-md border p-2 md:grid-cols-2">
            <blockquote className="border-l-2 pl-2 text-xs italic text-muted-foreground">
              {comments[0].anchor?.quote}
            </blockquote>
            <ul className="space-y-1">
              {comments.map((c, i) => (
                <li key={i} className="text-xs">
                  <span className="mr-1 rounded bg-muted px-1 py-0.5 text-[10px] uppercase">
                    {c.kind === "question" ? t("apply.coach.question") : t(`apply.criterion.${c.criterion}`)}
                  </span>
                  {commentText(c, t)}
                </li>
              ))}
            </ul>
          </div>
        ))}
      </div>

      {feedback.questions.length > 0 && (
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("apply.coach.questions")}
          </h3>
          <ul className="list-disc space-y-1 pl-5 text-xs">
            {feedback.questions.map((q) => (
              <li key={q}>{q}</li>
            ))}
          </ul>
        </div>
      )}

      {feedback.faculty_fit.length > 0 && (
        <div>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("apply.fit.title")}
          </h3>
          <p className="mb-2 text-xs text-muted-foreground">{t("apply.fit.disclaimer")}</p>
          <ul className="space-y-2">
            {feedback.faculty_fit.map((f) => (
              <li key={f.name} className="rounded-md border p-2 text-xs">
                <p className="font-medium">{f.name}</p>
                <p className="text-muted-foreground">
                  {t(`apply.fit.${f.status}`, { institution: f.institution ?? "" })}
                </p>
                {f.candidates.length > 0 && (
                  <ul className="mt-1 space-y-0.5">
                    {f.candidates.map((c, i) => (
                      <li key={i}>
                        {c.display_name}
                        {c.institutions.length > 0 && `: ${c.institutions.join("; ")}`}
                        {c.source_url && (
                          <a
                            href={c.source_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="ml-1 inline-flex items-center gap-0.5 text-primary underline"
                          >
                            OpenAlex <ExternalLink className="h-3 w-3" />
                          </a>
                        )}
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
