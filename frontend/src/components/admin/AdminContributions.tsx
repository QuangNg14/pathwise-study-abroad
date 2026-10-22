"use client";

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  ShieldCheck,
  FileText,
  MessageSquareText,
  CheckCircle2,
  XCircle,
  Wand,
  Loader2,
  Mail,
  Building2,
  CalendarClock,
} from "lucide-react";
import { adminApi, type AdminContribution } from "@/lib/api";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { AdminDenied } from "@/components/admin/AdminGate";
import { AdminNav } from "@/components/admin/AdminNav";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

const KIND_FILTERS = [
  { value: "", label: "All types" },
  { value: "resume", label: "Resumes" },
  { value: "questions", label: "Questions" },
];

const STATUS_FILTERS = [
  { value: "", label: "All" },
  { value: "verified", label: "AI verified" },
  { value: "approved", label: "Approved" },
  { value: "rejected", label: "Rejected" },
  { value: "pending", label: "Pending" },
];

const STATUS_STYLES: Record<string, string> = {
  approved: "border-emerald-500/20 bg-emerald-500/10 text-emerald-600",
  verified: "border-sky-500/20 bg-sky-500/10 text-sky-600",
  rejected: "border-rose-500/20 bg-rose-500/10 text-rose-600",
  pending: "border-amber-500/20 bg-amber-500/10 text-amber-600",
};

export function AdminContributions() {
  const qc = useQueryClient();
  const [kind, setKind] = useState("");
  const [status, setStatus] = useState("");

  const me = useQuery({ queryKey: ["admin-me"], queryFn: adminApi.me });

  const list = useQuery({
    queryKey: ["admin-contributions", { kind, status }],
    queryFn: () => adminApi.listContributions({ kind: kind || undefined, status: status || undefined, limit: 100 }),
    enabled: me.data?.can_review_contributions === true,
  });

  const review = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "approve" | "reject" }) => adminApi.review(id, action),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-contributions"] }),
  });

  if (me.isLoading) {
    return (
      <div className="container mx-auto flex max-w-5xl items-center gap-2 px-6 py-16 text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" /> Checking access...
      </div>
    );
  }

  if (!me.data?.can_review_contributions) {
    return (
      <AdminDenied message="Contribution review is restricted. Ask an administrator to grant you the content moderator role." />
    );
  }

  const counts = list.data?.counts ?? {};

  return (
    <div className="container mx-auto max-w-5xl px-6 py-10">
      <BackToDashboard className="mb-4" />
      <AdminNav />

      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="mb-1 flex items-center gap-2">
            <ShieldCheck className="h-5 w-5 text-primary" />
            <h1 className="text-2xl font-bold tracking-tight">Contribution review</h1>
          </div>
          <p className="max-w-2xl text-sm text-muted-foreground">
            Review crowdsourced resume and interview-question submissions. Each shows the AI evaluation we
            ran at submission; approve to unlock the submitter, or reject.
          </p>
        </div>
        <div className="flex gap-2">
          {(["verified", "approved", "rejected"] as const).map((s) => (
            <div key={s} className={cn("rounded-lg border px-3 py-1.5 text-center", STATUS_STYLES[s])}>
              <p className="text-base font-bold leading-none">{counts[s] ?? 0}</p>
              <p className="mt-0.5 text-[10px] font-medium capitalize">{s}</p>
            </div>
          ))}
        </div>
      </div>

      {/* Filters */}
      <div className="mb-5 flex flex-wrap items-center gap-2">
        {KIND_FILTERS.map((f) => (
          <Button key={f.value} size="sm" variant={kind === f.value ? "default" : "outline"} onClick={() => setKind(f.value)}>
            {f.label}
          </Button>
        ))}
        <span className="mx-1 h-5 w-px bg-border" />
        {STATUS_FILTERS.map((f) => (
          <Button key={f.value} size="sm" variant={status === f.value ? "secondary" : "ghost"} onClick={() => setStatus(f.value)}>
            {f.label}
          </Button>
        ))}
      </div>

      {/* List */}
      {list.isLoading ? (
        <div className="flex items-center gap-2 py-12 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading submissions...
        </div>
      ) : (list.data?.items.length ?? 0) === 0 ? (
        <Card className="p-12 text-center">
          <FileText className="mx-auto mb-3 h-8 w-8 text-muted-foreground/40" />
          <p className="text-sm font-medium text-muted-foreground">No submissions match these filters</p>
        </Card>
      ) : (
        <div className="space-y-3">
          {list.data!.items.map((c) => (
            <ContributionRow
              key={c.id}
              c={c}
              onReview={(action) => review.mutate({ id: c.id, action })}
              reviewing={review.isPending && review.variables?.id === c.id}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function ContributionRow({
  c,
  onReview,
  reviewing,
}: {
  c: AdminContribution;
  onReview: (action: "approve" | "reject") => void;
  reviewing: boolean;
}) {
  const isQuestions = c.kind === "questions";
  const decided = c.status === "approved" || c.status === "rejected";

  return (
    <Card className="overflow-hidden p-0">
      <div className="flex flex-col gap-4 p-5 sm:flex-row sm:items-start">
        {/* Icon */}
        <div
          className={cn(
            "flex h-10 w-10 shrink-0 items-center justify-center rounded-xl",
            isQuestions ? "bg-teal-500/10 text-teal-600" : "bg-primary/10 text-primary"
          )}
        >
          {isQuestions ? <MessageSquareText className="h-5 w-5" /> : <FileText className="h-5 w-5" />}
        </div>

        {/* Body */}
        <div className="min-w-0 flex-1 space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-sm font-semibold">
              {isQuestions ? "Interview questions" : "Resume"}
              {c.claimed_company ? ` · ${c.claimed_company}` : ""}
            </span>
            <span className={cn("rounded-full border px-2 py-0.5 text-[10px] font-semibold capitalize", STATUS_STYLES[c.status] ?? "border-border bg-muted text-muted-foreground")}>
              {c.status}
            </span>
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium",
                c.ai_verified ? "bg-emerald-500/10 text-emerald-600" : "bg-rose-500/10 text-rose-600"
              )}
            >
              <Wand className="h-3 w-3" />
              AI {c.ai_verified ? "passed" : "flagged"}
            </span>
          </div>

          <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
            {c.submitter_email && (
              <span className="inline-flex items-center gap-1"><Mail className="h-3 w-3" />{c.submitter_email}</span>
            )}
            {c.role && <span className="inline-flex items-center gap-1"><Building2 className="h-3 w-3" />{c.role}</span>}
            {c.created_at && (
              <span className="inline-flex items-center gap-1">
                <CalendarClock className="h-3 w-3" />
                {new Date(c.created_at).toLocaleString()}
              </span>
            )}
            {c.has_screenshot && <span className="text-muted-foreground/70">screenshot attached</span>}
          </div>

          {/* AI reasons */}
          {c.ai_reasons.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-rose-600/90">
              {c.ai_reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          )}

          {/* Submitted questions preview */}
          {c.submitted_questions && (
            <details className="rounded-lg border bg-muted/30 p-3">
              <summary className="cursor-pointer text-xs font-medium text-muted-foreground">View submitted questions</summary>
              <pre className="mt-2 whitespace-pre-wrap break-words text-xs text-foreground/80">{c.submitted_questions}</pre>
            </details>
          )}

          {/* AI extracted (resume invite) */}
          {c.ai_extracted && Object.keys(c.ai_extracted).length > 0 && (
            <details className="rounded-lg border bg-muted/30 p-3">
              <summary className="cursor-pointer text-xs font-medium text-muted-foreground">View AI extraction</summary>
              <pre className="mt-2 overflow-x-auto text-[11px] text-foreground/80">{JSON.stringify(c.ai_extracted, null, 2)}</pre>
            </details>
          )}
        </div>

        {/* Actions */}
        <div className="flex shrink-0 flex-row gap-2 sm:flex-col">
          <Button size="sm" className="gap-1.5" disabled={reviewing || c.status === "approved"} onClick={() => onReview("approve")}>
            {reviewing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <CheckCircle2 className="h-3.5 w-3.5" />}
            Approve
          </Button>
          <Button size="sm" variant="outline" className="gap-1.5" disabled={reviewing || c.status === "rejected"} onClick={() => onReview("reject")}>
            <XCircle className="h-3.5 w-3.5" />
            Reject
          </Button>
        </div>
      </div>

      {decided && (
        <div className={cn("px-5 py-2 text-[11px] font-medium", c.status === "approved" ? "bg-emerald-500/5 text-emerald-600" : "bg-rose-500/5 text-rose-600")}>
          {c.status === "approved"
            ? `Approved · submitter ${c.submitter_unlocked ? "unlocked" : "pending unlock"}`
            : "Rejected"}
        </div>
      )}
    </Card>
  );
}
