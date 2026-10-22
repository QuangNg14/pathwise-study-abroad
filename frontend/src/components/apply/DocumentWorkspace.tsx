"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, History, Info, Loader2, Save, Trash2 } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { useI18n } from "@/lib/i18n";
import { cn } from "@/lib/utils";
import { UNDERGRAD_KINDS, applyApi, applyKeys, type DocumentDetail } from "@/lib/apply-api";
import { QueryState, countWords, formatDate } from "./ApplyShared";
import { CoachPanel } from "./CoachPanel";
import { MentorReviewPanel } from "./MentorReviewPanel";

const BODY_MAX_CHARS = 20000;

export function DocumentWorkspace({ id }: { id: string }) {
  const { t, locale } = useI18n();
  const router = useRouter();
  const queryClient = useQueryClient();
  const doc = useQuery({ queryKey: applyKeys.document(id), queryFn: () => applyApi.document(id) });
  const versions = useQuery({ queryKey: applyKeys.versions(id), queryFn: () => applyApi.versions(id) });
  const [selected, setSelected] = useState<string | null>(null);

  const currentId = doc.data?.current_version_id ?? null;
  const viewingId = selected ?? currentId;
  const older = useQuery({
    queryKey: applyKeys.version(id, viewingId ?? ""),
    queryFn: () => applyApi.version(id, viewingId as string),
    enabled: Boolean(viewingId) && viewingId !== currentId,
  });
  const viewing = viewingId === currentId ? doc.data?.current_version ?? null : older.data ?? null;

  const remove = useMutation({
    mutationFn: () => applyApi.deleteDocument(id),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: applyKeys.documents });
      router.push("/apply");
    },
  });

  if (!doc.data) {
    return <QueryState isLoading={doc.isLoading} error={doc.error} />;
  }
  const d = doc.data;

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-6 py-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <Link href="/apply" className="mb-2 inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground">
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("apply.docs.back")}
          </Link>
          <h1 className="text-xl font-bold tracking-tight">{d.title || t(`apply.docKind.${d.kind}`)}</h1>
          <p className="text-xs text-muted-foreground">
            {t(`apply.docKind.${d.kind}`)}
            {d.program_name ? `, ${d.program_name}` : ""}
          </p>
        </div>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            if (window.confirm(t("apply.docs.confirmDelete"))) remove.mutate();
          }}
        >
          <Trash2 className="h-3.5 w-3.5" />
          {t("apply.docs.delete")}
        </Button>
      </div>

      {d.prompt_text && (
        <div className="rounded-md bg-muted/50 p-3 text-sm">
          <p className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
            {t("apply.docs.prompt")}
          </p>
          <p className="whitespace-pre-wrap">{d.prompt_text}</p>
        </div>
      )}
      <PolicyPanel doc={d} />

      <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div className="space-y-4">
          {d.kind === "cv_ref" ? (
            <p className="rounded-md border p-4 text-sm text-muted-foreground">
              {t("apply.docs.cvNote")}{" "}
              <Link href="/editor" className="text-primary underline">
                {t("apply.docs.openEditor")}
              </Link>
            </p>
          ) : (
            <Editor
              key={currentId ?? "new"}
              documentId={id}
              initial={d.current_version?.body ?? ""}
              wordLimit={d.word_limit}
              onSaved={() => setSelected(null)}
            />
          )}
          <section aria-label={t("apply.versions.title")} className="rounded-lg border p-4">
            <h2 className="mb-2 flex items-center gap-2 text-sm font-semibold">
              <History className="h-4 w-4" />
              {t("apply.versions.title")}
            </h2>
            <ul className="space-y-1 text-xs">
              {(versions.data ?? []).map((v, index) => (
                <li key={v.id}>
                  <button
                    type="button"
                    onClick={() => setSelected(v.id)}
                    className={cn(
                      "flex w-full items-center justify-between rounded px-2 py-1 text-left hover:bg-muted",
                      v.id === viewingId && "bg-muted font-medium"
                    )}
                  >
                    <span>
                      {t("apply.versions.label", { n: (versions.data?.length ?? 0) - index })}
                      {v.id === currentId ? ` (${t("apply.versions.current")})` : ""}
                      {v.has_coach_feedback ? `, ${t("apply.versions.coached")}` : ""}
                    </span>
                    <span className="text-muted-foreground">
                      {t("apply.docs.words", { n: v.word_count })}, {formatDate(v.created_at, locale)}
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {viewing && viewing.id !== currentId && (
              <div className="mt-3 rounded-md bg-muted/40 p-3">
                <p className="mb-1 text-xs font-medium">{t("apply.versions.readOnly")}</p>
                <p className="whitespace-pre-wrap text-sm">{viewing.body}</p>
              </div>
            )}
          </section>
        </div>

        <div className="space-y-4">
          <CoachPanel documentId={id} versionId={viewing?.id ?? null} feedback={viewing?.coach_feedback ?? null} />
          <MentorReviewPanel documentId={id} hasVersion={Boolean(currentId)} />
          <AuthorshipPanel documentId={id} />
        </div>
      </div>
    </div>
  );
}

function Editor({
  documentId,
  initial,
  wordLimit,
  onSaved,
}: {
  documentId: string;
  initial: string;
  wordLimit: number | null;
  onSaved: () => void;
}) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [body, setBody] = useState(initial);
  const typed = useRef(0);
  const pasted = useRef(0);
  const pendingPaste = useRef(0);

  const save = useMutation({
    mutationFn: () =>
      applyApi.saveVersion(documentId, { body, typed_chars: typed.current, paste_chars: pasted.current }),
    onSuccess: () => {
      typed.current = 0;
      pasted.current = 0;
      onSaved();
      for (const key of [
        applyKeys.document(documentId),
        applyKeys.versions(documentId),
        applyKeys.authorship(documentId),
        applyKeys.documents,
      ]) {
        queryClient.invalidateQueries({ queryKey: key });
      }
    },
  });

  const words = countWords(body);
  const over = wordLimit !== null && words > wordLimit;
  const dirty = body !== initial;

  return (
    <section aria-label={t("apply.editor.title")} className="space-y-2">
      <Textarea
        value={body}
        maxLength={BODY_MAX_CHARS}
        onPaste={(e) => {
          pendingPaste.current += e.clipboardData.getData("text").length;
        }}
        onChange={(e) => {
          const next = e.target.value;
          const added = Math.max(0, next.length - body.length);
          const fromPaste = Math.min(added, pendingPaste.current);
          pasted.current += fromPaste;
          typed.current += added - fromPaste;
          pendingPaste.current = 0;
          setBody(next);
        }}
        placeholder={t("apply.editor.placeholder")}
        aria-label={t("apply.editor.title")}
        className="min-h-[420px] font-serif text-[15px] leading-7"
      />
      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
        <span className={cn("text-muted-foreground", over && "font-medium text-destructive")}>
          {wordLimit
            ? t("apply.docs.wordsOfLimit", { n: words, limit: wordLimit })
            : t("apply.docs.words", { n: words })}
          {dirty ? `, ${t("apply.editor.unsaved")}` : ""}
        </span>
        <Button size="sm" onClick={() => save.mutate()} disabled={!dirty || save.isPending}>
          {save.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Save className="h-3.5 w-3.5" />}
          {t("apply.editor.save")}
        </Button>
      </div>
      {save.isError && <p className="text-xs text-destructive">{t("apply.error.generic")}</p>}
    </section>
  );
}

function PolicyPanel({ doc }: { doc: DocumentDetail }) {
  const { t } = useI18n();
  return (
    <div className="flex gap-2 rounded-md border border-sky-500/30 bg-sky-500/5 px-3 py-2 text-xs">
      <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-sky-700" />
      <div className="space-y-1">
        <p>{t("apply.policy.school")}</p>
        {UNDERGRAD_KINDS.includes(doc.kind) && <p>{t("apply.policy.commonApp")}</p>}
      </div>
    </div>
  );
}

function AuthorshipPanel({ documentId }: { documentId: string }) {
  const { t } = useI18n();
  const summary = useQuery({
    queryKey: applyKeys.authorship(documentId),
    queryFn: () => applyApi.authorship(documentId),
  });
  const totals = summary.data?.totals ?? {};
  const rows = [
    ["apply.authorship.typed", totals.user_typed?.chars ?? 0],
    ["apply.authorship.pasted", totals.user_pasted?.chars ?? 0],
    ["apply.authorship.aiViews", totals.ai_feedback_viewed?.events ?? 0],
    ["apply.authorship.mentorComments", totals.mentor_comment?.events ?? 0],
  ] as const;
  return (
    <section aria-label={t("apply.authorship.title")} className="space-y-2 rounded-lg border p-4">
      <h2 className="text-sm font-semibold">{t("apply.authorship.title")}</h2>
      <p className="text-xs text-muted-foreground">{t("apply.authorship.intro")}</p>
      <dl className="grid grid-cols-2 gap-2 text-xs">
        {rows.map(([key, value]) => (
          <div key={key} className="rounded bg-muted/50 p-2">
            <dt className="text-muted-foreground">{t(key)}</dt>
            <dd className="text-base font-semibold">{value}</dd>
          </div>
        ))}
      </dl>
      {summary.data?.pasted_share != null && (
        <p className="text-xs text-muted-foreground">
          {t("apply.authorship.pastedShare", { pct: Math.round(summary.data.pasted_share * 100) })}
        </p>
      )}
    </section>
  );
}
