"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Inbox, Loader2 } from "lucide-react";
import { adminApi, type AdminFeedback, type FeedbackStatus } from "@/lib/api";
import { AdminGate } from "@/components/admin/AdminGate";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { translateEnum } from "@/lib/i18n-dict";
import { cn } from "@/lib/utils";

const STATUSES: { value: FeedbackStatus; label: string }[] = [
  { value: "new", label: "New" },
  { value: "read", label: "Read" },
  { value: "resolved", label: "Resolved" },
];

const STATUS_STYLES: Record<FeedbackStatus, string> = {
  new: "border-amber-500/20 bg-amber-500/10 text-amber-600",
  read: "border-sky-500/20 bg-sky-500/10 text-sky-600",
  resolved: "border-emerald-500/20 bg-emerald-500/10 text-emerald-600",
};

export function AdminFeedbackInbox() {
  return (
    <AdminGate section="feedback" deniedMessage="The feedback inbox is open to content moderators and administrators.">
      <FeedbackList />
    </AdminGate>
  );
}

function FeedbackList() {
  const qc = useQueryClient();
  const [status, setStatus] = useState<FeedbackStatus>("new");
  const list = useQuery({ queryKey: ["admin-feedback", status], queryFn: () => adminApi.listFeedback(status) });
  const update = useMutation({
    mutationFn: ({ id, next }: { id: string; next: FeedbackStatus }) => adminApi.setFeedbackStatus(id, next),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin-feedback"] }),
  });

  return (
    <>
      <div className="mb-6">
        <div className="mb-1 flex items-center gap-2">
          <Inbox className="h-5 w-5 text-primary" />
          <h1 className="text-2xl font-bold tracking-tight">Feedback</h1>
        </div>
        <p className="max-w-2xl text-sm text-muted-foreground">
          Messages sent from the in-app feedback form. Mark them read while triaging and resolved once handled.
        </p>
      </div>

      <div className="mb-4 flex gap-2" role="tablist" aria-label="Feedback status">
        {STATUSES.map((s) => (
          <button
            key={s.value}
            role="tab"
            aria-selected={status === s.value}
            onClick={() => setStatus(s.value)}
            className={cn(
              "rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors",
              status === s.value ? STATUS_STYLES[s.value] : "text-muted-foreground hover:bg-muted"
            )}
          >
            {s.label} ({list.data?.counts[s.value] ?? 0})
          </button>
        ))}
      </div>

      {list.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin" /> Loading feedback...
        </div>
      ) : (list.data?.items.length ?? 0) === 0 ? (
        <Card className="p-10 text-center text-sm text-muted-foreground">Nothing here.</Card>
      ) : (
        <div className="space-y-2">
          {list.data!.items.map((f) => (
            <FeedbackRow
              key={f.id}
              item={f}
              busy={update.isPending && update.variables?.id === f.id}
              onStatus={(next) => update.mutate({ id: f.id, next })}
            />
          ))}
        </div>
      )}
      {update.isError && (
        <p role="alert" className="mt-2 text-sm text-rose-600">
          Could not update the status.
        </p>
      )}
    </>
  );
}

function FeedbackRow({
  item,
  busy,
  onStatus,
}: {
  item: AdminFeedback;
  busy: boolean;
  onStatus: (next: FeedbackStatus) => void;
}) {
  const { locale } = useI18n();
  return (
    <Card className="flex flex-col gap-3 p-4 sm:flex-row sm:items-start">
      <div className="min-w-0 flex-1 space-y-1">
        <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          <span className="rounded-full border px-2 py-0.5 font-semibold">
            {translateEnum(locale, "admin.feedback.category", item.category)}
          </span>
          {item.email && <span>{item.email}</span>}
          {item.created_at && <span>{new Date(item.created_at).toLocaleString()}</span>}
          {item.locale && <span>{item.locale}</span>}
        </div>
        <p className="whitespace-pre-wrap break-words text-sm">{item.message}</p>
        {item.page_url && <p className="truncate text-xs text-muted-foreground">{item.page_url}</p>}
      </div>
      <div className="flex shrink-0 gap-2">
        {STATUSES.filter((s) => s.value !== item.status).map((s) => (
          <Button key={s.value} size="sm" variant="outline" disabled={busy} onClick={() => onStatus(s.value)}>
            Mark {s.label.toLowerCase()}
          </Button>
        ))}
      </div>
    </Card>
  );
}
