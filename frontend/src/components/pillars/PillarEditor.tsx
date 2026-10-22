"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, BadgeCheck, Eye, Loader2, Pencil, Plus, Send, Trash2, XCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Markdown } from "@/components/ui/markdown";
import { Textarea } from "@/components/ui/textarea";
import { adminApi, apiErrorMessage } from "@/lib/api";
import { pillarsApi } from "@/lib/pillars-api";
import { PILLAR_STAGES, canVerifyPillar, editablePillars, isPillarSlug } from "@/lib/pillars";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import type {
  EntryLevel,
  PillarEditorEntry,
  PillarEntryInput,
  PillarEntryStatus,
  PillarLink,
  PillarLinkKind,
} from "@/types/pillar";

const LEVELS: EntryLevel[] = ["free", "contributor", "insider", "expert", "legend", "pro", "max"];
const LINK_KINDS: PillarLinkKind[] = ["resource", "track", "company"];
const STATUS_FILTERS: (PillarEntryStatus | "")[] = ["", "in_review", "draft", "verified", "rejected"];
const STATUS_STYLES: Record<PillarEntryStatus, string> = {
  draft: "border-slate-500/20 bg-slate-500/10 text-slate-600",
  in_review: "border-amber-500/20 bg-amber-500/10 text-amber-600",
  verified: "border-emerald-500/20 bg-emerald-500/10 text-emerald-600",
  rejected: "border-rose-500/20 bg-rose-500/10 text-rose-600",
};

const SELECT =
  "h-9 rounded-md border border-input bg-transparent px-2 text-sm shadow-sm focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring";

const EMPTY: PillarEntryInput = {
  stage: "break_in",
  title: "",
  summary: "",
  body_md: "",
  min_level: "free",
  links: [],
};

function toInput(entry: PillarEditorEntry): PillarEntryInput {
  const { stage, title, summary, body_md, min_level, sort_order, links } = entry;
  return { stage, title, summary, body_md, min_level, sort_order, links };
}

function EntryForm({
  slug,
  entry,
  onDone,
}: {
  slug: string;
  entry: PillarEditorEntry | null;
  onDone: () => void;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [form, setForm] = useState<PillarEntryInput>(entry ? toInput(entry) : EMPTY);
  const [preview, setPreview] = useState(false);
  const set = <K extends keyof PillarEntryInput>(key: K, value: PillarEntryInput[K]) =>
    setForm((f) => ({ ...f, [key]: value }));
  const setLink = (i: number, patch: Partial<PillarLink>) =>
    set("links", form.links.map((l, j) => (j === i ? { ...l, ...patch } : l)));

  const save = useMutation({
    mutationFn: () => {
      const body = { ...form, links: form.links.filter((l) => l.ref.trim()) };
      if (!entry) return pillarsApi.create(slug, body);
      // Send only changed fields so a reorder does not reset a verification.
      const original = toInput(entry);
      const patch = Object.fromEntries(
        (Object.keys(body) as (keyof PillarEntryInput)[])
          .filter((k) => JSON.stringify(body[k]) !== JSON.stringify(original[k]))
          .map((k) => [k, body[k]])
      ) as Partial<PillarEntryInput>;
      if (Object.keys(patch).length === 0) return Promise.resolve(entry);
      return pillarsApi.update(slug, entry.id, { ...patch, expected_updated_at: entry.updated_at });
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["pillars"] });
      onDone();
    },
  });

  return (
    <Card className="space-y-4 p-5">
      <div className="flex items-center justify-between">
        <h2 className="text-sm font-semibold">
          {entry ? t("community.pillarEditor.editEntry") : t("community.pillarEditor.newEntry")}
        </h2>
        {entry?.status === "verified" && (
          <p className="text-xs text-amber-600">{t("community.pillarEditor.verifiedWarning")}</p>
        )}
      </div>
      <div className="grid gap-3 sm:grid-cols-3">
        <label className="space-y-1 text-xs font-medium">
          {t("community.pillarEditor.stage")}
          <select
            className={cn(SELECT, "w-full")}
            value={form.stage}
            onChange={(e) => set("stage", e.target.value as PillarEntryInput["stage"])}
          >
            {PILLAR_STAGES.map((s) => (
              <option key={s} value={s}>
                {t(`pillar.stage.${s}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-xs font-medium">
          {t("community.pillarEditor.minLevel")}
          <select
            className={cn(SELECT, "w-full")}
            value={form.min_level}
            onChange={(e) => set("min_level", e.target.value as EntryLevel)}
          >
            {LEVELS.map((l) => (
              <option key={l} value={l}>
                {t(`pillar.level.${l}`)}
              </option>
            ))}
          </select>
        </label>
        <label className="space-y-1 text-xs font-medium">
          {t("community.pillarEditor.order")}
          <Input
            type="number"
            min={0}
            max={1000}
            value={form.sort_order ?? 0}
            onChange={(e) => set("sort_order", Number(e.target.value) || 0)}
          />
        </label>
      </div>
      <label className="block space-y-1 text-xs font-medium">
        {t("community.pillarEditor.entryTitle")}
        <Input value={form.title} maxLength={200} onChange={(e) => set("title", e.target.value)} />
      </label>
      <label className="block space-y-1 text-xs font-medium">
        {t("community.pillarEditor.summary")}
        <Textarea
          value={form.summary}
          maxLength={400}
          rows={2}
          onChange={(e) => set("summary", e.target.value)}
        />
      </label>
      <div className="space-y-1">
        <div className="flex items-center justify-between text-xs font-medium">
          <span>{t("community.pillarEditor.body")}</span>
          <button
            type="button"
            className="inline-flex items-center gap-1 text-primary hover:underline"
            onClick={() => setPreview((v) => !v)}
          >
            {preview ? <Pencil className="h-3 w-3" /> : <Eye className="h-3 w-3" />}
            {preview ? t("community.pillarEditor.write") : t("community.pillarEditor.preview")}
          </button>
        </div>
        {preview ? (
          <div className="min-h-[240px] rounded-md border p-3">
            <Markdown>{form.body_md || t("community.pillarEditor.previewEmpty")}</Markdown>
          </div>
        ) : (
          <Textarea
            value={form.body_md}
            maxLength={20000}
            rows={14}
            className="font-mono text-xs"
            onChange={(e) => set("body_md", e.target.value)}
          />
        )}
      </div>
      <div className="space-y-2">
        <div className="flex items-center justify-between text-xs font-medium">
          <span>{t("community.pillarEditor.links")}</span>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={form.links.length >= 10}
            onClick={() => set("links", [...form.links, { kind: "resource", ref: "", label: "" }])}
          >
            <Plus className="mr-1 h-3 w-3" /> {t("community.pillarEditor.addLink")}
          </Button>
        </div>
        {form.links.map((link, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2">
            <select
              aria-label={t("community.pillarEditor.linkKind")}
              className={SELECT}
              value={link.kind}
              onChange={(e) => setLink(i, { kind: e.target.value as PillarLinkKind })}
            >
              {LINK_KINDS.map((k) => (
                <option key={k} value={k}>
                  {t(`community.pillarEditor.linkKind.${k}`)}
                </option>
              ))}
            </select>
            <Input
              aria-label={t("community.pillarEditor.linkTarget")}
              placeholder={t("community.pillarEditor.linkTargetPlaceholder")}
              className="min-w-[200px] flex-1"
              value={link.ref}
              maxLength={300}
              onChange={(e) => setLink(i, { ref: e.target.value })}
            />
            <Input
              aria-label={t("community.pillarEditor.linkLabel")}
              placeholder={t("community.pillarEditor.linkLabelPlaceholder")}
              className="w-40"
              value={link.label}
              maxLength={200}
              onChange={(e) => setLink(i, { label: e.target.value })}
            />
            <Button
              type="button"
              variant="ghost"
              size="sm"
              aria-label={t("community.pillarEditor.removeLink")}
              onClick={() => set("links", form.links.filter((_, j) => j !== i))}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          </div>
        ))}
      </div>
      {save.isError && (
        <p className="text-xs text-destructive">
          {apiErrorMessage(save.error, t("community.pillarEditor.saveFailed"))}
        </p>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={onDone}>
          {t("community.pillarEditor.cancel")}
        </Button>
        <Button onClick={() => save.mutate()} disabled={save.isPending || form.title.trim().length < 3}>
          {save.isPending && <Loader2 className="mr-1 h-3.5 w-3.5 animate-spin" />}
          {entry ? t("community.pillarEditor.saveChanges") : t("community.pillarEditor.saveDraft")}
        </Button>
      </div>
    </Card>
  );
}

function EntryRow({
  slug,
  entry,
  canVerify,
  onEdit,
}: {
  slug: string;
  entry: PillarEditorEntry;
  canVerify: boolean;
  onEdit: () => void;
}) {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [rejecting, setRejecting] = useState(false);
  const [note, setNote] = useState("");
  const act = useMutation({
    mutationFn: (action: "submit" | "verify" | "reject") =>
      action === "reject"
        ? pillarsApi.reject(slug, entry.id, note)
        : pillarsApi[action](slug, entry.id),
    onSuccess: () => {
      setRejecting(false);
      setNote("");
      qc.invalidateQueries({ queryKey: ["pillars"] });
    },
  });

  return (
    <Card className="space-y-2 p-4">
      <div className="flex flex-wrap items-center gap-2 text-xs">
        <span className={cn("rounded-md border px-2 py-0.5 font-medium", STATUS_STYLES[entry.status])}>
          {t(`community.pillarEditor.status.${entry.status}`)}
        </span>
        <span className="text-muted-foreground">{t(`pillar.stage.${entry.stage}`)}</span>
        <span className="text-muted-foreground">· {t(`pillar.level.${entry.min_level}`)}</span>
        {entry.seeded && <span className="text-muted-foreground">· {t("community.pillarEditor.seeded")}</span>}
      </div>
      <h3 className="text-sm font-semibold">{entry.title}</h3>
      {entry.summary && <p className="text-xs text-muted-foreground">{entry.summary}</p>}
      {entry.review_note && (
        <p className="rounded-md bg-rose-500/5 px-3 py-2 text-xs text-rose-700">
          {t("community.pillarEditor.reviewNote", { note: entry.review_note })}
        </p>
      )}
      <div className="flex flex-wrap gap-2 pt-1">
        <Button size="sm" variant="outline" onClick={onEdit}>
          <Pencil className="mr-1 h-3.5 w-3.5" /> {t("community.pillarEditor.edit")}
        </Button>
        {(entry.status === "draft" || entry.status === "rejected") && (
          <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => act.mutate("submit")}>
            <Send className="mr-1 h-3.5 w-3.5" /> {t("community.pillarEditor.submit")}
          </Button>
        )}
        {canVerify && entry.status === "in_review" && (
          <Button size="sm" disabled={act.isPending} onClick={() => act.mutate("verify")}>
            <BadgeCheck className="mr-1 h-3.5 w-3.5" /> {t("community.pillarEditor.verify")}
          </Button>
        )}
        {(entry.status === "in_review" || entry.status === "verified") && !rejecting && (
          <Button size="sm" variant="ghost" onClick={() => setRejecting(true)}>
            <XCircle className="mr-1 h-3.5 w-3.5" /> {t("community.pillarEditor.reject")}
          </Button>
        )}
      </div>
      {rejecting && (
        <div className="flex flex-wrap items-center gap-2">
          <Input
            aria-label={t("community.pillarEditor.rejectReason")}
            placeholder={t("community.pillarEditor.rejectPlaceholder")}
            className="min-w-[240px] flex-1"
            value={note}
            maxLength={2000}
            onChange={(e) => setNote(e.target.value)}
          />
          <Button
            size="sm"
            variant="destructive"
            disabled={note.trim().length < 3 || act.isPending}
            onClick={() => act.mutate("reject")}
          >
            {t("community.pillarEditor.reject")}
          </Button>
          <Button size="sm" variant="ghost" onClick={() => setRejecting(false)}>
            {t("community.pillarEditor.cancel")}
          </Button>
        </div>
      )}
      {act.isError && (
        <p className="text-xs text-destructive">
          {apiErrorMessage(act.error, t("community.pillarEditor.actionFailed"))}
        </p>
      )}
    </Card>
  );
}

export function PillarEditor({ slug }: { slug: string }) {
  const { t } = useI18n();
  const [status, setStatus] = useState<PillarEntryStatus | "">("in_review");
  const [editing, setEditing] = useState<PillarEditorEntry | "new" | null>(null);
  const me = useQuery({ queryKey: ["admin-me"], queryFn: adminApi.me, staleTime: 5 * 60_000 });
  const roles = me.data?.roles ?? [];
  const allowed = isPillarSlug(slug) && editablePillars(roles).includes(slug);
  const entries = useQuery({
    queryKey: ["pillars", slug, "editor", status],
    queryFn: () => pillarsApi.entries(slug, status || undefined),
    enabled: allowed,
  });

  return (
    <div className="container mx-auto max-w-4xl space-y-5 px-6 py-8">
      <Link
        href={`/pillars/${slug}`}
        className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground"
      >
        <ArrowLeft className="h-4 w-4" /> {t(`pillar.name.${slug}`)}
      </Link>
      <div>
        <h1 className="text-2xl font-bold tracking-tight">
          {t("community.pillarEditor.title", { pillar: t(`pillar.name.${slug}`) })}
        </h1>
        <p className="mt-1 text-sm text-muted-foreground">{t("community.pillarEditor.intro")}</p>
      </div>

      {me.isLoading && <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />}
      {me.data && !allowed && (
        <Card className="p-6 text-sm text-muted-foreground">{t("community.pillarEditor.noAccess")}</Card>
      )}

      {allowed && (
        <>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex flex-wrap gap-1">
              {STATUS_FILTERS.map((f) => (
                <Button
                  key={f}
                  size="sm"
                  variant={status === f ? "secondary" : "ghost"}
                  onClick={() => setStatus(f)}
                >
                  {t(`community.pillarEditor.filter.${f || "all"}`)}
                </Button>
              ))}
            </div>
            <Button size="sm" onClick={() => setEditing("new")}>
              <Plus className="mr-1 h-3.5 w-3.5" /> {t("community.pillarEditor.newEntry")}
            </Button>
          </div>

          {editing && (
            <EntryForm
              key={editing === "new" ? "new" : editing.id}
              slug={slug}
              entry={editing === "new" ? null : editing}
              onDone={() => setEditing(null)}
            />
          )}

          {entries.isLoading && <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />}
          {entries.isError && (
            <p className="text-sm text-destructive">
              {apiErrorMessage(entries.error, t("community.pillarEditor.loadFailed"))}
            </p>
          )}
          {entries.data?.items.length === 0 && (
            <p className="text-sm text-muted-foreground">{t("community.pillarEditor.empty")}</p>
          )}
          <div className="space-y-3">
            {entries.data?.items.map((entry) => (
              <EntryRow
                key={entry.id}
                slug={slug}
                entry={entry}
                canVerify={canVerifyPillar(roles, slug)}
                onEdit={() => setEditing(entry)}
              />
            ))}
          </div>
        </>
      )}
    </div>
  );
}
