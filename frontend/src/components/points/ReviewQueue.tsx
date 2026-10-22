"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Loader2, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { apiErrorMessage, reviewApi } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { translateEnum } from "@/lib/i18n-dict";
import { memberName } from "@/components/discussions/member-name";
import type { ReviewDecision, ReviewItem } from "@/types/points";

const QUEUE_KEY = ["review", "queue"] as const;

type Translate = ReturnType<typeof useI18n>["t"];

// Contribution titles are composed in English by the API.
function itemTitle(item: ReviewItem, t: Translate): string {
  const company = /^Interview questions: (.+)$/.exec(item.title)?.[1];
  if (item.item_type !== "contribution" || company === undefined) return item.title;
  return t("community.review.contributionTitle", {
    company: company === "Unknown company" ? t("community.review.unknownCompany") : company,
  });
}

function ReviewCard({ item }: { item: ReviewItem }) {
  const { t, locale } = useI18n();
  const queryClient = useQueryClient();
  const vote = useMutation({
    mutationFn: (decision: ReviewDecision) => reviewApi.vote(item.item_type, item.item_id, decision),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: QUEUE_KEY }),
  });
  return (
    <Card className="p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span className="rounded bg-muted px-1.5 py-0.5 font-medium">
          {item.item_type === "discussion_post"
            ? t("community.review.discussionAnswer")
            : t("community.review.interviewReport")}
        </span>
        {item.target_id && <span>{item.target_id}</span>}
        {item.role && <span>{item.role}</span>}
        {item.interview_date && <span>{t("community.review.interviewed", { date: item.interview_date })}</span>}
        <span>{new Date(item.created_at).toLocaleDateString(locale === "vi" ? "vi-VN" : "en-US")}</span>
      </div>
      <p className="mt-2 text-sm font-medium">{itemTitle(item, t)}</p>
      {item.pending_reason && (
        <p className="mt-1 text-xs text-amber-600">
          {translateEnum(locale, "community.review.pendingReason", item.pending_reason)}
        </p>
      )}
      <p className="mt-2 whitespace-pre-wrap text-sm text-muted-foreground">{item.body}</p>
      <div className="mt-3 flex items-center gap-2">
        {(["approve", "reject"] as const).map((decision) => (
          <Button
            key={decision}
            size="sm"
            variant={item.my_decision === decision ? "default" : "outline"}
            disabled={vote.isPending}
            onClick={() => vote.mutate(decision)}
          >
            {decision === "approve" ? <Check className="mr-1 h-3.5 w-3.5" /> : <X className="mr-1 h-3.5 w-3.5" />}
            {decision === "approve" ? t("community.review.approve") : t("community.review.reject")}
          </Button>
        ))}
        {vote.isError && (
          <span role="alert" className="text-xs text-destructive">
            {apiErrorMessage(vote.error, t("community.review.voteFailed"))}
          </span>
        )}
      </div>
    </Card>
  );
}

function ReviewerAccuracyTable() {
  const { t } = useI18n();
  const accuracy = useQuery({ queryKey: ["review", "accuracy"], queryFn: reviewApi.accuracy, retry: false });
  if (!accuracy.data || accuracy.data.items.length === 0) return null;
  return (
    <Card className="p-4">
      <h2 className="text-sm font-semibold">{t("community.review.accuracyTitle")}</h2>
      <table className="mt-2 w-full text-xs">
        <thead className="text-left text-muted-foreground">
          <tr>
            <th className="py-1">{t("community.review.col.reviewer")}</th>
            <th>{t("community.review.col.votes")}</th>
            <th>{t("community.review.col.resolved")}</th>
            <th>{t("community.review.col.matched")}</th>
            <th>{t("community.review.col.accuracy")}</th>
          </tr>
        </thead>
        <tbody>
          {accuracy.data.items.map((r) => (
            <tr key={r.reviewer_id} className="border-t">
              <td className="py-1">{r.email ?? memberName(r.reviewer, t)}</td>
              <td>{r.votes}</td>
              <td>{r.resolved}</td>
              <td>{r.matched}</td>
              <td>{r.accuracy == null ? "-" : `${Math.round(r.accuracy * 100)}%`}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Card>
  );
}

export function ReviewQueue() {
  const { t } = useI18n();
  const queue = useQuery({ queryKey: QUEUE_KEY, queryFn: reviewApi.queue, retry: false });
  return (
    <div className="mx-auto max-w-3xl space-y-4 p-6">
      <p className="text-sm text-muted-foreground">{t("community.review.intro")}</p>
      {queue.isLoading ? (
        <Loader2 className="h-4 w-4 animate-spin" />
      ) : queue.isError ? (
        <p role="alert" className="text-sm text-destructive">
          {apiErrorMessage(queue.error, t("community.review.locked"))}
        </p>
      ) : queue.data && queue.data.items.length > 0 ? (
        queue.data.items.map((item) => <ReviewCard key={`${item.item_type}:${item.item_id}`} item={item} />)
      ) : (
        <p className="text-sm text-muted-foreground">{t("community.review.empty")}</p>
      )}
      <ReviewerAccuracyTable />
    </div>
  );
}
