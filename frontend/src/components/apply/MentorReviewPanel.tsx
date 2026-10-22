"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { useI18n } from "@/lib/i18n";
import { applyApi, applyKeys, errorDetail, errorStatus } from "@/lib/apply-api";
import { formatDate } from "./ApplyShared";

/** Student side of the private mentor review: request, revoke, read comments. */
export function MentorReviewPanel({ documentId, hasVersion }: { documentId: string; hasVersion: boolean }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const reviews = useQuery({ queryKey: applyKeys.reviews(documentId), queryFn: () => applyApi.reviews(documentId) });
  const [email, setEmail] = useState("");
  const [due, setDue] = useState("");
  const refresh = () => queryClient.invalidateQueries({ queryKey: applyKeys.reviews(documentId) });

  const request = useMutation({
    mutationFn: () =>
      applyApi.requestReview(documentId, {
        mentor_email: email.trim(),
        due_at: due ? new Date(`${due}T23:59:00`).toISOString() : null,
      }),
    onSuccess: () => {
      setEmail("");
      setDue("");
      refresh();
    },
  });
  const revoke = useMutation({
    mutationFn: (assignmentId: string) => applyApi.revokeReview(documentId, assignmentId),
    onSuccess: refresh,
  });

  const requestError = request.error
    ? errorDetail(request.error) === "mentor_not_found"
      ? t("apply.review.notMentor")
      : errorStatus(request.error) === 409
        ? t("apply.review.conflict")
        : t("apply.error.generic")
    : null;

  return (
    <section className="space-y-3 rounded-lg border p-4" aria-label={t("apply.review.title")}>
      <h2 className="flex items-center gap-2 text-sm font-semibold">
        <MessageSquare className="h-4 w-4" />
        {t("apply.review.title")}
      </h2>
      <p className="text-xs text-muted-foreground">{t("apply.review.intro")}</p>
      <form
        className="flex flex-wrap gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          request.mutate();
        }}
      >
        <Input
          type="email"
          required
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          placeholder={t("apply.review.emailPlaceholder")}
          aria-label={t("apply.review.emailPlaceholder")}
          className="h-8 w-64"
          maxLength={320}
        />
        <Input
          type="date"
          value={due}
          onChange={(e) => setDue(e.target.value)}
          aria-label={t("apply.review.due")}
          className="h-8 w-40"
        />
        <Button size="sm" type="submit" disabled={!hasVersion || request.isPending}>
          {t("apply.review.request")}
        </Button>
      </form>
      {!hasVersion && <p className="text-xs text-muted-foreground">{t("apply.coach.saveFirst")}</p>}
      {requestError && <p className="text-xs text-destructive">{requestError}</p>}

      <ul className="space-y-3">
        {(reviews.data ?? []).map((r) => (
          <li key={r.id} className="rounded-md border p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span>
                <span className="font-medium">{r.mentor_email}</span>
                <span className="ml-2 text-muted-foreground">
                  {t("apply.review.round", { n: r.round })}, {t(`apply.review.status.${r.status}`)}
                  {r.due_at ? `, ${t("apply.review.dueOn", { date: formatDate(r.due_at, locale) })}` : ""}
                </span>
              </span>
              {r.status !== "revoked" && (
                <Button size="sm" variant="ghost" onClick={() => revoke.mutate(r.id)} disabled={revoke.isPending}>
                  {t("apply.review.revoke")}
                </Button>
              )}
            </div>
            {r.comments.length > 0 && (
              <ul className="mt-2 space-y-2">
                {r.comments.map((c) => (
                  <li key={c.id} className="grid gap-2 md:grid-cols-2">
                    <blockquote className="border-l-2 pl-2 italic text-muted-foreground">{c.anchor.quote}</blockquote>
                    <p>{c.body}</p>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
