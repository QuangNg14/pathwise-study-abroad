"use client";

import Link from "next/link";
import { useDeferredValue, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, FileText, Plus, Trash2, UserCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import {
  DOCUMENT_KINDS,
  SHORTLIST_STATUSES,
  TIERS,
  applyApi,
  applyKeys,
  errorDetail,
  type DocumentKind,
  type ShortlistItem,
  type ShortlistKind,
  type ShortlistStatus,
  type Tier,
} from "@/lib/apply-api";
import { ApplyHeader, QueryState, SELECT_CLASS, daysUntil, formatDate } from "./ApplyShared";

export function ApplyBoard() {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const shortlist = useQuery({ queryKey: applyKeys.shortlist, queryFn: applyApi.shortlist });
  const refresh = () => queryClient.invalidateQueries({ queryKey: applyKeys.shortlist });

  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; status?: ShortlistStatus; tier?: Tier | null }) =>
      applyApi.updateShortlist(id, body),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: applyApi.removeShortlist, onSuccess: refresh });

  const columns = useMemo(() => {
    const items = shortlist.data ?? [];
    return SHORTLIST_STATUSES.map((status) => ({
      status,
      items: items.filter((i) => i.status === status),
    })).filter((c, index) => index < 4 || c.items.length > 0);
  }, [shortlist.data]);

  return (
    <div className="flex h-full flex-col overflow-hidden">
      <ApplyHeader title={t("apply.title")} subtitle={t("apply.board.subtitle")} />
      <div className="flex-1 space-y-8 overflow-y-auto px-6 py-6">
        <AddToShortlist onAdded={refresh} />
        <QueryState isLoading={shortlist.isLoading} error={shortlist.error} />
        {shortlist.data && (
          <section aria-label={t("apply.board.kanban")}>
            {shortlist.data.length === 0 ? (
              <p className="text-sm text-muted-foreground">{t("apply.board.empty")}</p>
            ) : (
              <div className="flex gap-3 overflow-x-auto pb-2">
                {columns.map((column) => (
                  <div key={column.status} className="w-64 shrink-0 rounded-lg bg-muted/40 p-2">
                    <h2 className="mb-2 flex items-center justify-between px-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                      {t(`apply.status.${column.status}`)}
                      <span>{column.items.length}</span>
                    </h2>
                    <div className="space-y-2">
                      {column.items.map((item) => (
                        <ShortlistCard
                          key={item.id}
                          item={item}
                          onStatus={(status) => update.mutate({ id: item.id, status })}
                          onTier={(tier) => update.mutate({ id: item.id, tier })}
                          onRemove={() => remove.mutate(item.id)}
                        />
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
        <DocumentsSection programs={(shortlist.data ?? []).filter((i) => i.kind === "program")} />
      </div>
    </div>
  );
}

function ShortlistCard({
  item,
  onStatus,
  onTier,
  onRemove,
}: {
  item: ShortlistItem;
  onStatus: (s: ShortlistStatus) => void;
  onTier: (t: Tier | null) => void;
  onRemove: () => void;
}) {
  const { t, locale } = useI18n();
  const days = item.next_deadline ? daysUntil(item.next_deadline) : null;
  return (
    <Card className="space-y-2 p-3 text-sm">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-medium leading-tight">{item.name || t("apply.board.unknownItem")}</p>
          {item.institution_name && <p className="text-xs text-muted-foreground">{item.institution_name}</p>}
        </div>
        <button
          type="button"
          onClick={onRemove}
          className="text-muted-foreground hover:text-destructive"
          aria-label={t("apply.board.remove")}
        >
          <Trash2 className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="flex flex-wrap gap-1">
        <Badge variant="outline">{t(`apply.kind.${item.kind}`)}</Badge>
        {item.level && <Badge variant="secondary">{t(`apply.level.${item.level}`)}</Badge>}
      </div>
      {item.next_deadline && (
        <p className={cn("flex items-center gap-1 text-xs", days !== null && days <= 14 && "text-amber-600")}>
          <CalendarClock className="h-3.5 w-3.5" />
          {t("apply.board.deadline", {
            date: formatDate(item.next_deadline, locale),
            days: days ?? 0,
          })}
          {item.deadline_name ? ` (${item.deadline_name})` : ""}
        </p>
      )}
      {item.missing.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {item.missing.map((m) => (
            <span key={m} className="rounded bg-rose-500/10 px-1.5 py-0.5 text-[11px] text-rose-700">
              {t(`apply.board.missing.${m}`)}
            </span>
          ))}
        </div>
      )}
      {item.kind === "program" && (
        <p className="flex gap-3 text-[11px] text-muted-foreground">
          <span className="flex items-center gap-1">
            <FileText className="h-3 w-3" />
            {t("apply.board.docCount", { n: item.documents })}
          </span>
          <span className="flex items-center gap-1">
            <UserCheck className="h-3 w-3" />
            {t("apply.board.recCount", { n: item.recommenders })}
          </span>
        </p>
      )}
      <div className="flex gap-1">
        <select
          aria-label={t("apply.board.statusLabel")}
          value={item.status}
          onChange={(e) => onStatus(e.target.value as ShortlistStatus)}
          className={cn(SELECT_CLASS, "h-7 flex-1 text-xs")}
        >
          {SHORTLIST_STATUSES.map((s) => (
            <option key={s} value={s}>
              {t(`apply.status.${s}`)}
            </option>
          ))}
        </select>
        <select
          aria-label={t("apply.board.tierLabel")}
          value={item.tier ?? ""}
          onChange={(e) => onTier((e.target.value || null) as Tier | null)}
          className={cn(SELECT_CLASS, "h-7 w-24 text-xs")}
        >
          <option value="">{t("apply.tier.none")}</option>
          {TIERS.map((tier) => (
            <option key={tier} value={tier}>
              {t(`apply.tier.${tier}`)}
            </option>
          ))}
        </select>
      </div>
    </Card>
  );
}

function AddToShortlist({ onAdded }: { onAdded: () => void }) {
  const { t } = useI18n();
  const [kind, setKind] = useState<ShortlistKind>("program");
  const [query, setQuery] = useState("");
  const [tier, setTier] = useState<Tier | "">("");
  const deferred = useDeferredValue(query.trim());
  const results = useQuery({
    queryKey: applyKeys.search(kind, deferred),
    queryFn: () => applyApi.searchCatalog(kind, deferred),
    enabled: deferred.length >= 2,
  });
  const add = useMutation({
    mutationFn: (refId: string) => applyApi.addShortlist({ kind, ref_id: refId, tier: tier || null }),
    onSuccess: () => {
      setQuery("");
      onAdded();
    },
  });
  const detail = add.error ? errorDetail(add.error) : undefined;

  return (
    <section className="rounded-lg border p-4" aria-label={t("apply.board.addTitle")}>
      <h2 className="mb-3 text-sm font-semibold">{t("apply.board.addTitle")}</h2>
      <div className="flex flex-wrap gap-2">
        <select
          aria-label={t("apply.board.kindLabel")}
          value={kind}
          onChange={(e) => setKind(e.target.value as ShortlistKind)}
          className={SELECT_CLASS}
        >
          {(["program", "institution", "scholarship"] as const).map((k) => (
            <option key={k} value={k}>
              {t(`apply.kind.${k}`)}
            </option>
          ))}
        </select>
        <Input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder={t("apply.board.searchPlaceholder")}
          aria-label={t("apply.board.searchPlaceholder")}
          className="h-9 w-72"
          maxLength={100}
        />
        <select
          aria-label={t("apply.board.tierLabel")}
          value={tier}
          onChange={(e) => setTier(e.target.value as Tier | "")}
          className={SELECT_CLASS}
        >
          <option value="">{t("apply.tier.none")}</option>
          {TIERS.map((x) => (
            <option key={x} value={x}>
              {t(`apply.tier.${x}`)}
            </option>
          ))}
        </select>
      </div>
      {deferred.length >= 2 && results.data && (
        <ul className="mt-3 divide-y rounded-md border">
          {results.data.length === 0 && (
            <li className="px-3 py-2 text-xs text-muted-foreground">{t("apply.board.noResults")}</li>
          )}
          {results.data.map((hit) => (
            <li key={hit.id} className="flex items-center justify-between gap-2 px-3 py-2 text-sm">
              <span>
                {hit.name}
                {hit.institution_name && <span className="text-muted-foreground">, {hit.institution_name}</span>}
              </span>
              <Button size="sm" variant="outline" onClick={() => add.mutate(hit.id)} disabled={add.isPending}>
                <Plus className="h-3.5 w-3.5" />
                {t("apply.board.add")}
              </Button>
            </li>
          ))}
        </ul>
      )}
      {detail === "already_shortlisted" && (
        <p className="mt-2 text-xs text-amber-700">{t("apply.board.duplicate")}</p>
      )}
    </section>
  );
}

function DocumentsSection({ programs }: { programs: ShortlistItem[] }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const docs = useQuery({ queryKey: applyKeys.documents, queryFn: applyApi.documents });
  const [kind, setKind] = useState<DocumentKind>("sop");
  const [title, setTitle] = useState("");
  const [programId, setProgramId] = useState("");
  const [wordLimit, setWordLimit] = useState("");
  const [prompt, setPrompt] = useState("");
  const create = useMutation({
    mutationFn: () =>
      applyApi.createDocument({
        kind,
        title: title.trim(),
        program_id: programId || null,
        word_limit: wordLimit ? Number(wordLimit) : null,
        prompt_text: prompt.trim() || null,
      }),
    onSuccess: () => {
      setTitle("");
      setPrompt("");
      setWordLimit("");
      queryClient.invalidateQueries({ queryKey: applyKeys.documents });
      queryClient.invalidateQueries({ queryKey: applyKeys.shortlist });
    },
  });

  return (
    <section aria-label={t("apply.docs.title")} className="space-y-3">
      <h2 className="text-sm font-semibold">{t("apply.docs.title")}</h2>
      <p className="text-xs text-muted-foreground">{t("apply.docs.integrity")}</p>
      <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {(docs.data ?? []).map((d) => (
          <Link key={d.id} href={`/apply/documents/${d.id}`}>
            <Card className="h-full p-3 text-sm transition-colors hover:bg-muted/50">
              <p className="font-medium">{d.title || t(`apply.docKind.${d.kind}`)}</p>
              <p className="text-xs text-muted-foreground">
                {t(`apply.docKind.${d.kind}`)}
                {d.program_name ? `, ${d.program_name}` : ""}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {d.word_count === null
                  ? t("apply.docs.noVersion")
                  : d.word_limit
                    ? t("apply.docs.wordsOfLimit", { n: d.word_count, limit: d.word_limit })
                    : t("apply.docs.words", { n: d.word_count })}
              </p>
            </Card>
          </Link>
        ))}
      </div>
      <form
        className="grid gap-2 rounded-lg border p-4 sm:grid-cols-2"
        onSubmit={(e) => {
          e.preventDefault();
          create.mutate();
        }}
      >
        <h3 className="text-sm font-medium sm:col-span-2">{t("apply.docs.new")}</h3>
        <select
          aria-label={t("apply.docs.kindLabel")}
          value={kind}
          onChange={(e) => setKind(e.target.value as DocumentKind)}
          className={SELECT_CLASS}
        >
          {DOCUMENT_KINDS.map((k) => (
            <option key={k} value={k}>
              {t(`apply.docKind.${k}`)}
            </option>
          ))}
        </select>
        <Input
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          placeholder={t("apply.docs.titlePlaceholder")}
          aria-label={t("apply.docs.titlePlaceholder")}
          maxLength={200}
        />
        <select
          aria-label={t("apply.docs.programLabel")}
          value={programId}
          onChange={(e) => setProgramId(e.target.value)}
          className={SELECT_CLASS}
        >
          <option value="">{t("apply.docs.noProgram")}</option>
          {programs.map((p) => (
            <option key={p.ref_id} value={p.ref_id}>
              {p.name}
              {p.institution_name ? `, ${p.institution_name}` : ""}
            </option>
          ))}
        </select>
        <Input
          type="number"
          min={1}
          max={10000}
          value={wordLimit}
          onChange={(e) => setWordLimit(e.target.value)}
          placeholder={t("apply.docs.wordLimit")}
          aria-label={t("apply.docs.wordLimit")}
        />
        <Textarea
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder={t("apply.docs.promptPlaceholder")}
          aria-label={t("apply.docs.promptPlaceholder")}
          maxLength={4000}
          className="sm:col-span-2"
        />
        <div className="sm:col-span-2">
          <Button type="submit" size="sm" disabled={create.isPending}>
            <Plus className="h-3.5 w-3.5" />
            {t("apply.docs.create")}
          </Button>
        </div>
      </form>
    </section>
  );
}
