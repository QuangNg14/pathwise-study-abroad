"use client";

import { useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Loader2, Mail, Trash2 } from "lucide-react";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import {
  WATCH_STATUSES,
  researchApi,
  researchKeys,
  type OutreachDraft,
  type WatchItem,
  type WatchStatus,
} from "@/lib/research-api";
import { OutreachComposer } from "./OutreachComposer";
import { ErrorText, ResearchConsentCard, ResearchHeader, formatDate } from "./ResearchShared";

export function OutreachBoard() {
  const { t } = useI18n();
  const params = useSearchParams();
  const [selected, setSelected] = useState<string | null>(() => params.get("watch"));
  const watchlist = useQuery({ queryKey: researchKeys.watchlist, queryFn: researchApi.watchlist });
  const drafts = useQuery({ queryKey: researchKeys.outreach, queryFn: researchApi.drafts });
  const items = watchlist.data ?? [];
  const current = items.find((w) => w.id === selected) ?? null;
  const draftsFor = (id: string): OutreachDraft[] => (drafts.data ?? []).filter((d) => d.watchlist_id === id);

  return (
    <div className="mx-auto w-full max-w-7xl px-6 py-8 lg:px-10">
      <ResearchHeader title={t("research.outreach.title")} subtitle={t("research.outreach.subtitle")} />
      <ResearchConsentCard />
      <p className="mb-4 text-xs text-muted-foreground">{t("research.outreach.limits")}</p>
      {watchlist.isLoading && <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />}
      {watchlist.isError && <ErrorText error={watchlist.error} />}
      {watchlist.data && items.length === 0 && (
        <Card className="p-8 text-center text-sm">
          <p className="mb-3 text-muted-foreground">{t("research.outreach.empty")}</p>
          <Link href="/research/advisors" className="font-medium text-primary underline">
            {t("research.outreach.findAdvisors")}
          </Link>
        </Card>
      )}

      {current && (
        <OutreachComposer
          key={current.id}
          item={current}
          drafts={draftsFor(current.id)}
          onClose={() => setSelected(null)}
        />
      )}

      {items.length > 0 && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {WATCH_STATUSES.map((status) => {
            const column = items.filter((w) => w.status === status);
            return (
              <section key={status} className="rounded-lg border bg-muted/20 p-3">
                <h2 className="mb-2 flex items-center justify-between text-sm font-semibold">
                  {t(`research.status.${status}`)}
                  <Badge variant="outline">{column.length}</Badge>
                </h2>
                <div className="space-y-2">
                  {column.map((item) => (
                    <WatchCard
                      key={item.id}
                      item={item}
                      hasDraft={draftsFor(item.id).length > 0}
                      active={item.id === selected}
                      onCompose={() => setSelected(item.id)}
                    />
                  ))}
                </div>
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

function WatchCard({
  item,
  hasDraft,
  active,
  onCompose,
}: {
  item: WatchItem;
  hasDraft: boolean;
  active: boolean;
  onCompose: () => void;
}) {
  const { locale, t } = useI18n();
  const queryClient = useQueryClient();
  const [note, setNote] = useState(item.fit_note ?? "");
  const refresh = () => queryClient.invalidateQueries({ queryKey: researchKeys.watchlist });
  const update = useMutation({
    mutationFn: (body: Partial<{ status: WatchStatus; fit_note: string | null; follow_up_due: string | null }>) =>
      researchApi.updateWatch(item.id, body),
    onSuccess: refresh,
  });
  const remove = useMutation({
    mutationFn: () => researchApi.removeWatch(item.id),
    onSuccess: () => {
      refresh();
      queryClient.invalidateQueries({ queryKey: researchKeys.outreach });
    },
  });

  return (
    <Card className={cn("space-y-2 p-3 text-xs", active && "border-primary")}>
      <div className="flex items-start justify-between gap-2">
        <div>
          <Link href={`/research/advisors/${item.openalex_author_id}`} className="text-sm font-semibold hover:text-primary">
            {item.display_name}
          </Link>
          {item.institution_name && <p className="text-muted-foreground">{item.institution_name}</p>}
        </div>
        <a href={item.source_url} target="_blank" rel="noopener noreferrer" aria-label="OpenAlex" className="text-muted-foreground hover:text-foreground">
          <ExternalLink className="h-3.5 w-3.5" />
        </a>
      </div>
      <label className="flex items-center gap-2">
        <span className="text-muted-foreground">{t("research.outreach.status")}</span>
        <select
          value={item.status}
          onChange={(e) => update.mutate({ status: e.target.value as WatchStatus })}
          className="flex-1 rounded-md border bg-background px-2 py-1"
          disabled={update.isPending}
        >
          {WATCH_STATUSES.map((s) => (
            <option key={s} value={s}>
              {t(`research.status.${s}`)}
            </option>
          ))}
        </select>
      </label>
      {item.last_contacted_on && (
        <p className="text-muted-foreground">
          {t("research.outreach.lastContacted", { date: formatDate(item.last_contacted_on, locale) })}
        </p>
      )}
      <label className="flex items-center gap-2">
        <span className="text-muted-foreground">{t("research.outreach.followUpDue")}</span>
        <Input
          type="date"
          className="h-7 flex-1 text-xs"
          value={item.follow_up_due ?? ""}
          onChange={(e) => update.mutate({ follow_up_due: e.target.value || null })}
        />
      </label>
      <Textarea
        value={note}
        onChange={(e) => setNote(e.target.value)}
        placeholder={t("research.outreach.fitNote")}
        rows={2}
        maxLength={2000}
        className="text-xs"
      />
      {update.isError && <ErrorText error={update.error} />}
      {remove.isError && <ErrorText error={remove.error} />}
      <div className="flex flex-wrap gap-1.5">
        {note !== (item.fit_note ?? "") && (
          <Button size="sm" variant="outline" onClick={() => update.mutate({ fit_note: note || null })}>
            {t("research.outreach.saveNote")}
          </Button>
        )}
        <Button size="sm" onClick={onCompose}>
          <Mail className="h-3.5 w-3.5" />
          {hasDraft ? t("research.outreach.openDraft") : t("research.outreach.compose")}
        </Button>
        <Button size="sm" variant="ghost" onClick={() => remove.mutate()} disabled={remove.isPending} aria-label={t("research.outreach.remove")}>
          <Trash2 className="h-3.5 w-3.5" />
        </Button>
      </div>
    </Card>
  );
}
