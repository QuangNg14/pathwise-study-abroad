"use client";

import Link from "next/link";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { applyApi, applyKeys, type Anchor } from "@/lib/apply-api";
import { QueryState, formatDate } from "./ApplyShared";

export function MentorReviewList() {
  const { t, locale } = useI18n();
  const reviews = useQuery({ queryKey: applyKeys.mentorReviews, queryFn: applyApi.mentorReviews });
  return (
    <div className="mx-auto max-w-4xl space-y-4 px-6 py-6">
      <div>
        <h1 className="text-xl font-bold tracking-tight">{t("apply.mentor.title")}</h1>
        <p className="mt-1 text-xs text-muted-foreground">{t("apply.mentor.subtitle")}</p>
      </div>
      <QueryState isLoading={reviews.isLoading} error={reviews.error} />
      {reviews.data && reviews.data.length === 0 && (
        <p className="text-sm text-muted-foreground">{t("apply.mentor.empty")}</p>
      )}
      <ul className="space-y-2">
        {(reviews.data ?? []).map((r) => (
          <li key={r.id}>
            <Link href={`/mentor/reviews/${r.id}`}>
              <Card className="flex flex-wrap items-center justify-between gap-2 p-3 text-sm hover:bg-muted/50">
                <span>
                  <span className="font-medium">{r.document_title || t(`apply.docKind.${r.document_kind}`)}</span>
                  <span className="ml-2 text-xs text-muted-foreground">
                    {t(`apply.docKind.${r.document_kind}`)}, {r.student_email}
                  </span>
                </span>
                <span className="text-xs text-muted-foreground">
                  {t("apply.review.round", { n: r.round })}, {t(`apply.review.status.${r.status}`)}
                  {r.due_at ? `, ${t("apply.review.dueOn", { date: formatDate(r.due_at, locale) })}` : ""}
                </span>
              </Card>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function MentorReviewWorkspace({ id }: { id: string }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const review = useQuery({ queryKey: applyKeys.mentorReview(id), queryFn: () => applyApi.mentorReview(id) });
  const bodyRef = useRef<HTMLDivElement>(null);
  const [anchor, setAnchor] = useState<Anchor | null>(null);
  const [comment, setComment] = useState("");
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: applyKeys.mentorReview(id) });
    queryClient.invalidateQueries({ queryKey: applyKeys.mentorReviews });
  };

  const add = useMutation({
    mutationFn: () => {
      const version = review.data?.version;
      if (!version || !anchor) throw new Error("no selection");
      return applyApi.addMentorComment(id, { version_id: version.id, anchor, body: comment.trim() });
    },
    onSuccess: () => {
      setComment("");
      setAnchor(null);
      refresh();
    },
  });
  const finish = useMutation({ mutationFn: () => applyApi.returnReview(id), onSuccess: refresh });

  if (!review.data) return <QueryState isLoading={review.isLoading} error={review.error} />;
  const { assignment, version, comments } = review.data;
  const closed = assignment.status === "returned";

  // The body is the container's only text node, so selection offsets are offsets into it.
  const captureSelection = () => {
    const selection = window.getSelection();
    const node = bodyRef.current?.firstChild;
    if (!selection || !node || !version || selection.isCollapsed) return;
    if (selection.anchorNode !== node || selection.focusNode !== node) return;
    const start = Math.min(selection.anchorOffset, selection.focusOffset);
    const end = Math.max(selection.anchorOffset, selection.focusOffset);
    const quote = version.body.slice(start, end);
    if (quote.trim()) setAnchor({ start, end, quote: quote.slice(0, 1000) });
  };

  return (
    <div className="mx-auto max-w-6xl space-y-4 px-6 py-6">
      <Link href="/mentor/reviews" className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-3.5 w-3.5" />
        {t("apply.mentor.back")}
      </Link>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h1 className="text-xl font-bold tracking-tight">
            {assignment.document_title || t(`apply.docKind.${assignment.document_kind}`)}
          </h1>
          <p className="text-xs text-muted-foreground">
            {t(`apply.docKind.${assignment.document_kind}`)}, {assignment.student_email},{" "}
            {t("apply.review.round", { n: assignment.round })}, {t(`apply.review.status.${assignment.status}`)}
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={() => finish.mutate()} disabled={closed || finish.isPending}>
          <CheckCircle2 className="h-3.5 w-3.5" />
          {t("apply.mentor.return")}
        </Button>
      </div>
      <p className="rounded-md border border-amber-500/30 bg-amber-500/5 px-3 py-2 text-xs">{t("apply.mentor.rules")}</p>
      {review.data.prompt_text && (
        <div className="rounded-md bg-muted/50 p-3 text-sm">
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{t("apply.docs.prompt")}</p>
          <p className="whitespace-pre-wrap">{review.data.prompt_text}</p>
        </div>
      )}

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section aria-label={t("apply.mentor.document")}>
          {version ? (
            <>
              <p className="mb-2 text-xs text-muted-foreground">
                {review.data.word_limit
                  ? t("apply.docs.wordsOfLimit", { n: version.word_count, limit: review.data.word_limit })
                  : t("apply.docs.words", { n: version.word_count })}
                , {t("apply.mentor.selectHint")}
              </p>
              <div
                ref={bodyRef}
                onMouseUp={captureSelection}
                onKeyUp={captureSelection}
                className="whitespace-pre-wrap rounded-md border bg-card p-4 font-serif text-[15px] leading-7"
              >
                {version.body}
              </div>
            </>
          ) : (
            <p className="text-sm text-muted-foreground">{t("apply.mentor.noVersion")}</p>
          )}
        </section>

        <aside className="space-y-4">
          {!closed && version && (
            <form
              className="space-y-2 rounded-lg border p-4"
              onSubmit={(e) => {
                e.preventDefault();
                add.mutate();
              }}
            >
              <h2 className="text-sm font-semibold">{t("apply.mentor.addComment")}</h2>
              {anchor ? (
                <blockquote className="border-l-2 pl-2 text-xs italic text-muted-foreground">{anchor.quote}</blockquote>
              ) : (
                <p className="text-xs text-muted-foreground">{t("apply.mentor.selectHint")}</p>
              )}
              <Textarea
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder={t("apply.mentor.commentPlaceholder")}
                aria-label={t("apply.mentor.commentPlaceholder")}
                maxLength={2000}
              />
              <Button size="sm" type="submit" disabled={!anchor || !comment.trim() || add.isPending}>
                {t("apply.mentor.post")}
              </Button>
              {add.isError && <p className="text-xs text-destructive">{t("apply.error.generic")}</p>}
            </form>
          )}
          <section aria-label={t("apply.mentor.comments")} className="space-y-2">
            <h2 className="text-sm font-semibold">{t("apply.mentor.comments")}</h2>
            {comments.length === 0 && <p className="text-xs text-muted-foreground">{t("apply.mentor.noComments")}</p>}
            {comments.map((c) => (
              <div key={c.id} className="rounded-md border p-2 text-xs">
                <blockquote className="mb-1 border-l-2 pl-2 italic text-muted-foreground">{c.anchor.quote}</blockquote>
                <p>{c.body}</p>
                {version && c.version_id !== version.id && (
                  <p className="mt-1 text-[11px] text-muted-foreground">{t("apply.mentor.olderVersion")}</p>
                )}
              </div>
            ))}
          </section>
        </aside>
      </div>
    </div>
  );
}
