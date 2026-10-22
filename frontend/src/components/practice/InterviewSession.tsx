"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Circle,
  Clock,
  Loader2,
  Send,
  Wand,
  XCircle,
} from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";

import { apiErrorMessage, mockInterviewApi } from "@/lib/api";
import { clearDrafts, loadDrafts, saveDrafts } from "@/lib/interview-drafts";
import { useAiConsentPrompt } from "@/components/consent/AiConsent";
import { queryKeys } from "@/lib/query-keys";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { useI18n } from "@/lib/i18n";
import { translateEnum } from "@/lib/i18n-dict";
import dynamic from "next/dynamic";
const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });
import type {
  MockInterviewPhase,
  MockInterviewPhaseAnswer,
  MockInterviewSession,
} from "@/types/mock-interview";

type ChatMessage = { role: "user" | "interviewer"; content: string };

export function InterviewSession({
  sessionId,
  trackSlug,
}: {
  sessionId: string;
  trackSlug: string;
}) {
  useAiConsentPrompt();
  const queryClient = useQueryClient();
  const { locale, t } = useI18n();

  const {
    data: session,
    isLoading,
    error: loadError,
    refetch,
  } = useQuery({
    queryKey: queryKeys.mockInterview.session(sessionId),
    queryFn: () => mockInterviewApi.getSession(sessionId),
    refetchOnWindowFocus: false,
  });

  const [activePhaseIdx, setActivePhaseIdx] = useState(0);
  const [draftAnswers, setDraftAnswers] = useState<Record<string, string>>({});
  const [helperTab, setHelperTab] = useState<"how" | "ask">("how");
  const [chat, setChat] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const chatScrollRef = useRef<HTMLDivElement>(null);
  const hydratedSessionIdRef = useRef<string | null>(null);

  // When the session loads, jump to the current phase and hydrate draft answers from persisted ones.
  // Runs once per session id so refetches don't reset the user's active phase.
  useEffect(() => {
    if (!session || hydratedSessionIdRef.current === session.id) return;
    hydratedSessionIdRef.current = session.id;
    if (session.current_phase_key) {
      const idx = session.phases.findIndex((p) => p.key === session.current_phase_key);
      if (idx >= 0) setActivePhaseIdx(idx); // eslint-disable-line react-hooks/set-state-in-effect
    }
    const drafts: Record<string, string> = {};
    for (const a of session.answers) {
      drafts[a.phase_key] = a.user_answer;
    }
    setDraftAnswers((prev) => ({ ...drafts, ...loadDrafts(session.id), ...prev }));
  }, [session]);

  const updateDraft = (key: string, value: string) =>
    setDraftAnswers((prev) => {
      const next = { ...prev, [key]: value };
      saveDrafts(sessionId, next);
      return next;
    });

  useEffect(() => {
    chatScrollRef.current?.scrollTo({
      top: chatScrollRef.current.scrollHeight,
      behavior: "smooth",
    });
  }, [chat.length]);

  const activePhase: MockInterviewPhase | null =
    session?.phases?.[activePhaseIdx] ?? null;
  const activeAnswer: MockInterviewPhaseAnswer | undefined = session?.answers.find(
    (a) => a.phase_key === activePhase?.key
  );

  const submitPhase = useMutation({
    mutationFn: ({ key, answer }: { key: string; answer: string }) =>
      mockInterviewApi.submitPhase(sessionId, key, answer),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: queryKeys.mockInterview.session(sessionId) });
    },
  });

  const askInterviewer = useMutation({
    mutationFn: (message: string) =>
      mockInterviewApi.ask(sessionId, message, activePhase?.key ?? null),
    onSuccess: (data) => {
      setChat((prev) => [...prev, { role: "interviewer", content: data.reply }]);
    },
    onError: (err) => {
      setChat((prev) => [
        ...prev,
        { role: "interviewer", content: apiErrorMessage(err, t("practice.session.actionFailed")) },
      ]);
    },
  });

  const complete = useMutation({
    mutationFn: () => mockInterviewApi.complete(sessionId),
    onSuccess: () => {
      clearDrafts(sessionId);
      queryClient.invalidateQueries({ queryKey: queryKeys.mockInterview.session(sessionId) });
    },
  });

  if (!session && loadError) {
    return (
      <div className="h-full grid place-items-center p-6">
        <div role="alert" className="max-w-sm text-center space-y-3">
          <p className="text-sm font-medium">{t("practice.session.loadFailed")}</p>
          <p className="text-xs text-muted-foreground">
            {apiErrorMessage(loadError, t("practice.session.actionFailed"))}
          </p>
          <div className="flex items-center justify-center gap-3">
            <Button size="sm" onClick={() => refetch()}>
              {t("practice.session.retry")}
            </Button>
            <Link
              href={`/practice/track/${trackSlug}`}
              className="text-xs text-muted-foreground hover:text-foreground"
            >
              {t("practice.session.backToProblems")}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  if (isLoading || !session || !activePhase) {
    return <SessionSkeleton />;
  }

  if (session.status === "completed" && session.final_report) {
    return <FinalReportView session={session} trackSlug={trackSlug} />;
  }

  const draft = draftAnswers[activePhase.key] ?? activeAnswer?.user_answer ?? "";
  const total = session.phases.length;
  const isLastPhase = activePhaseIdx === total - 1;
  // The backend builds a partial report, so one graded phase is enough to finish.
  const anyPhaseGraded = session.answers.some((a) => a.ai_feedback);

  return (
    <div className="flex h-full overflow-hidden">
      {/* ── Left panel: phases, question, get-feedback ────────────────────── */}
      <aside className="w-[420px] shrink-0 border-r bg-muted/20 flex flex-col overflow-hidden">
        <header className="px-5 py-4 border-b bg-card flex items-center justify-between">
          <div className="flex items-center gap-4">
            <BackToDashboard className="text-xs" />
            <Link
              href={`/practice/track/${trackSlug}`}
              className="inline-flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              {t("practice.session.exit")}
            </Link>
          </div>
          <span className="text-[10.5px] font-semibold uppercase tracking-wider text-primary">
            {t("practice.session.mock")}
          </span>
        </header>

        <div className="px-5 py-4 border-b bg-card">
          <PhaseStepper
            phases={session.phases}
            answers={session.answers}
            activeIdx={activePhaseIdx}
            onSelect={setActivePhaseIdx}
          />
        </div>

        <div className="flex-1 overflow-y-auto px-5 py-5">
          <span className="inline-flex items-center px-2.5 py-1 rounded-full bg-primary/15 text-primary text-[10.5px] font-semibold tracking-wider">
            {activePhase.label}
          </span>
          <h1 className="mt-3 text-2xl font-bold tracking-tight leading-[1.2]">
            {translateEnum(locale, "practice.phase", activePhase.key, activePhase.label)}
          </h1>
          <p className="mt-2 text-sm text-muted-foreground leading-relaxed">
            {t("practice.session.writeHint")}
          </p>

          <Button
            className="mt-5 w-full gap-1.5"
            disabled={submitPhase.isPending || draft.trim().length < 5}
            onClick={() => submitPhase.mutate({ key: activePhase.key, answer: draft })}
          >
            {submitPhase.isPending ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" /> {t("practice.session.grading")}
              </>
            ) : activeAnswer ? (
              <>
                <Wand className="h-4 w-4" /> {t("practice.session.regrade")}
              </>
            ) : (
              <>
                <Wand className="h-4 w-4" /> {t("practice.session.getFeedback")}
              </>
            )}
          </Button>

          {submitPhase.isError && submitPhase.variables?.key === activePhase.key && (
            <p role="alert" className="mt-2 text-xs text-rose-600">
              {apiErrorMessage(submitPhase.error, t("practice.session.actionFailed"))}
            </p>
          )}

          {activeAnswer?.ai_feedback && (
            <FeedbackPanel feedback={activeAnswer.ai_feedback} trackSlug={trackSlug} />
          )}

          <div className="mt-6 inline-flex items-center gap-1 text-[11px] text-muted-foreground">
            <Clock className="h-3 w-3" />
            {t("practice.session.spend", { n: activePhase.minutes })}
          </div>

          {/* Helper tabs */}
          <div className="mt-6 rounded-xl border bg-card overflow-hidden">
            <div className="flex border-b">
              {[
                { key: "how" as const, label: t("practice.session.howTo") },
                { key: "ask" as const, label: t("practice.session.askClarifying") },
              ].map((tab) => (
                <button
                  key={tab.key}
                  onClick={() => setHelperTab(tab.key)}
                  className={cn(
                    "flex-1 px-4 py-3 text-[13px] font-medium transition-colors",
                    helperTab === tab.key
                      ? "text-primary border-b-2 border-primary -mb-px bg-primary/5"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            {helperTab === "how" ? (
              <div className="p-4 text-[13px] leading-6 text-foreground">
                <p className="mb-3">{activePhase.instructions}</p>
                <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mt-4 mb-2">
                  {t("practice.session.rubric")}
                </p>
                <ul className="space-y-1.5">
                  {activePhase.rubric.map((r, i) => (
                    <li key={i} className="flex items-start gap-2">
                      <span className="mt-1 h-1.5 w-1.5 rounded-full bg-primary shrink-0" />
                      <span>{r}</span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : (
              <ChatTab
                chat={chat}
                pending={askInterviewer.isPending}
                input={chatInput}
                setInput={setChatInput}
                onSend={(msg) => {
                  setChat((prev) => [...prev, { role: "user", content: msg }]);
                  askInterviewer.mutate(msg);
                  setChatInput("");
                }}
                scrollRef={chatScrollRef}
              />
            )}
          </div>

          {/* Phase navigation */}
          <div className="mt-6 flex items-center justify-between">
            <Button
              variant="outline"
              size="sm"
              disabled={activePhaseIdx === 0}
              onClick={() => setActivePhaseIdx((i) => Math.max(0, i - 1))}
              className="gap-1.5"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              {t("practice.session.previous")}
            </Button>
            {isLastPhase ? (
              <Button
                size="sm"
                onClick={() => complete.mutate()}
                disabled={complete.isPending || !anyPhaseGraded}
                className="gap-1.5"
              >
                {complete.isPending ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" /> {t("practice.session.finalizing")}
                  </>
                ) : (
                  <>
                    {t("practice.session.finish")}
                    <ArrowRight className="h-3.5 w-3.5" />
                  </>
                )}
              </Button>
            ) : (
              <div className="flex items-center gap-2">
                {anyPhaseGraded && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => complete.mutate()}
                    disabled={complete.isPending}
                  >
                    {complete.isPending ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : t("practice.session.finish")}
                  </Button>
                )}
                <Button
                  size="sm"
                  onClick={() => setActivePhaseIdx((i) => Math.min(total - 1, i + 1))}
                  className="gap-1.5"
                >
                  {t("practice.session.nextPhase")}
                  <ChevronRight className="h-3.5 w-3.5" />
                </Button>
              </div>
            )}
          </div>
          {complete.isError && (
            <p role="alert" className="mt-2 text-xs text-rose-600 text-right">
              {apiErrorMessage(complete.error, t("practice.session.actionFailed"))}
            </p>
          )}
        </div>
      </aside>

      {/* ── Right panel: editor + problem statement ──────────────────────── */}
      <main className="flex-1 flex flex-col bg-background overflow-hidden">
        <header className="h-12 border-b bg-card flex items-center justify-between px-5">
          <h2 className="text-sm font-semibold truncate">
            {session.problem.title}
          </h2>
          <span className="text-[11px] text-muted-foreground">
            {t("practice.session.phaseOf", { n: activePhaseIdx + 1, total })}
          </span>
        </header>

        <div className="flex-1 grid grid-cols-1 lg:grid-cols-[1fr_1.2fr] overflow-hidden">
          {/* Problem description (left of the editor) */}
          <aside className="border-r overflow-y-auto px-6 py-5 bg-muted/10">
            <p className="text-[10.5px] font-semibold uppercase tracking-wider text-muted-foreground mb-2">
              {t("practice.session.problem")}
            </p>
            <h3 className="text-base font-bold mb-3 leading-snug">
              {session.problem.title}
            </h3>
            <div className="prose prose-sm prose-slate max-w-none prose-p:leading-7 prose-p:text-foreground prose-strong:text-foreground">
              <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {session.problem.description}
              </ReactMarkdown>
            </div>
            <p className="mt-6 text-[10.5px] font-semibold uppercase tracking-wider text-muted-foreground mb-2">
              {t("practice.session.allPhases")}
            </p>
            <ol className="space-y-2">
              {session.phases.map((p, i) => {
                const answered = !!session.answers.find((a) => a.phase_key === p.key);
                const active = i === activePhaseIdx;
                return (
                  <li
                    key={p.key}
                    className={cn(
                      "flex items-start gap-2 text-[13px] cursor-pointer rounded-md px-2 py-1.5 transition-colors",
                      active ? "bg-primary/10 text-primary" : "hover:bg-muted/40"
                    )}
                    onClick={() => setActivePhaseIdx(i)}
                  >
                    {answered ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 mt-0.5 shrink-0" />
                    ) : (
                      <Circle className="h-3.5 w-3.5 text-muted-foreground/60 mt-0.5 shrink-0" />
                    )}
                    <span className="font-medium">{p.label}</span>
                    <span className="ml-auto text-[10.5px] text-muted-foreground">
                      {p.minutes}m
                    </span>
                  </li>
                );
              })}
            </ol>
          </aside>

          {/* Answer editor */}
          <div className="flex flex-col overflow-hidden">
            <div className="border-b px-5 py-2.5 bg-muted/10 flex items-center justify-between">
              <span className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {t("practice.session.yourAnswer", { phase: activePhase.label })}
              </span>
              <span className="text-[11px] text-muted-foreground">
                {t("practice.session.chars", { n: draft.length })}
              </span>
            </div>
            {isCodingPhase(activePhase.key) ? (
              <div className="flex-1 overflow-hidden">
                <MonacoEditor
                  height="100%"
                  defaultLanguage="python"
                  language="python"
                  value={draft || codingTemplate(session.problem.title)}
                  onChange={(value) => updateDraft(activePhase.key, value ?? "")}
                  theme="vs-light"
                  options={{
                    minimap: { enabled: false },
                    fontSize: 13,
                    lineNumbers: "on",
                    scrollBeyondLastLine: false,
                    automaticLayout: true,
                    tabSize: 4,
                    wordWrap: "on",
                    padding: { top: 16, bottom: 16 },
                    renderLineHighlight: "line",
                  }}
                />
              </div>
            ) : (
              <Textarea
                value={draft}
                onChange={(e) => updateDraft(activePhase.key, e.target.value)}
                placeholder={translateEnum(locale, "practice.placeholder", activePhase.key, t("practice.session.typeAnswer")).replace(
                  "{title}",
                  session.problem.title
                )}
                className="flex-1 w-full font-mono text-sm leading-6 px-6 py-5 border-0 rounded-none bg-background focus-visible:ring-0 focus-visible:outline-none resize-none"
                spellCheck={false}
              />
            )}
          </div>
        </div>
      </main>
    </div>
  );
}

// ── Phase stepper ──────────────────────────────────────────────────────────

function PhaseStepper({
  phases,
  answers,
  activeIdx,
  onSelect,
}: {
  phases: MockInterviewPhase[];
  answers: MockInterviewPhaseAnswer[];
  activeIdx: number;
  onSelect: (i: number) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="flex items-center gap-1.5">
      <button
        aria-label={t("practice.session.prevPhaseAria")}
        onClick={() => onSelect(Math.max(0, activeIdx - 1))}
        className="h-7 w-7 rounded-full grid place-items-center text-muted-foreground hover:bg-muted transition-colors"
        disabled={activeIdx === 0}
      >
        <ChevronLeft className="h-4 w-4" />
      </button>
      {phases.map((p, i) => {
        const answered = !!answers.find((a) => a.phase_key === p.key);
        const active = i === activeIdx;
        return (
          <button
            key={p.key}
            onClick={() => onSelect(i)}
            title={p.label}
            aria-label={`${t("practice.session.phaseAria", { n: i + 1, label: p.label })}${answered ? t("practice.session.answeredSuffix") : ""}`}
            aria-current={active ? "step" : undefined}
            className={cn(
              "h-2.5 w-2.5 rounded-full transition-all",
              active && "h-3 w-3 bg-primary ring-2 ring-primary/30",
              !active && answered && "bg-emerald-500",
              !active && !answered && "bg-muted-foreground/30 hover:bg-muted-foreground/60"
            )}
          />
        );
      })}
      <button
        aria-label={t("practice.session.nextPhaseAria")}
        onClick={() => onSelect(Math.min(phases.length - 1, activeIdx + 1))}
        className="h-7 w-7 rounded-full grid place-items-center text-muted-foreground hover:bg-muted transition-colors"
        disabled={activeIdx === phases.length - 1}
      >
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}

// ── Feedback panel ─────────────────────────────────────────────────────────

function FeedbackPanel({
  feedback,
  trackSlug,
}: {
  feedback: NonNullable<MockInterviewPhaseAnswer["ai_feedback"]>;
  trackSlug: string;
}) {
  const { t } = useI18n();
  const tone =
    feedback.score >= 8
      ? "border-emerald-200 bg-emerald-50"
      : feedback.score >= 6
        ? "border-amber-200 bg-amber-50"
        : "border-rose-200 bg-rose-50";

  return (
    <div className={cn("mt-5 rounded-xl border p-4", tone)}>
      <div className="flex items-center justify-between mb-3">
        <span className="text-[10.5px] font-semibold uppercase tracking-wider text-foreground/70">
          {t("practice.session.feedback")}
        </span>
        <span className="text-2xl font-bold tabular-nums">
          {feedback.score}
          <span className="text-sm font-normal text-muted-foreground">/10</span>
        </span>
      </div>
      {feedback.strengths.length > 0 && (
        <div className="mb-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700 mb-1">
            {t("practice.session.strengths")}
          </p>
          <ul className="space-y-1">
            {feedback.strengths.map((s, i) => (
              <li key={i} className="text-[13px] text-foreground flex items-start gap-2">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 mt-0.5 shrink-0" />
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {feedback.gaps.length > 0 && (
        <div className="mb-3">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-rose-700 mb-1">
            {t("practice.session.gaps")}
          </p>
          <ul className="space-y-1">
            {feedback.gaps.map((g, i) => (
              <li key={i} className="text-[13px] text-foreground flex items-start gap-2">
                <XCircle className="h-3.5 w-3.5 text-rose-500 mt-0.5 shrink-0" />
                <span>{g}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {feedback.suggestion && (
        <div className="mb-1 pt-3 border-t border-foreground/10">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-foreground/70 mb-1">
            {t("practice.session.suggestion")}
          </p>
          <p className="text-[13px] text-foreground leading-6">{feedback.suggestion}</p>
        </div>
      )}
      {feedback.referenced_lesson_slugs.length > 0 && (
        <div className="mt-3 pt-3 border-t border-foreground/10">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-foreground/70 mb-2">
            {t("practice.session.brushUp")}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {feedback.referenced_lesson_slugs.map((slug) => (
              <Link
                key={slug}
                href={`/learn/${trackSlug}`}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-background border text-[11px] text-foreground hover:text-primary hover:border-primary/40 transition-colors"
              >
                {slug.replaceAll("-", " ")}
                <ArrowRight className="h-2.5 w-2.5" />
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

// ── Chat tab ───────────────────────────────────────────────────────────────

function ChatTab({
  chat,
  pending,
  input,
  setInput,
  onSend,
  scrollRef,
}: {
  chat: ChatMessage[];
  pending: boolean;
  input: string;
  setInput: (v: string) => void;
  onSend: (msg: string) => void;
  scrollRef: React.RefObject<HTMLDivElement | null>;
}) {
  const { t } = useI18n();
  return (
    <div className="flex flex-col h-[320px]">
      <div ref={scrollRef} className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
        {chat.length === 0 && (
          <div className="text-center text-[12px] text-muted-foreground pt-6">
            <p className="font-medium mb-1">{t("practice.session.askAnything")}</p>
            <p className="leading-5">
              {t("practice.session.askHint")}
            </p>
          </div>
        )}
        {chat.map((m, i) => (
          <div
            key={i}
            className={cn(
              "max-w-[85%] rounded-xl px-3 py-2 text-[13px] leading-5",
              m.role === "user"
                ? "ml-auto bg-primary text-primary-foreground"
                : "mr-auto bg-muted text-foreground"
            )}
          >
            {m.content}
          </div>
        ))}
        {pending && (
          <div className="mr-auto bg-muted text-foreground rounded-xl px-3 py-2 text-[13px] inline-flex items-center gap-2">
            <Loader2 className="h-3 w-3 animate-spin" />
            {t("practice.session.typing")}
          </div>
        )}
      </div>
      <div className="border-t p-2 bg-card">
        <div className="flex items-center gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && input.trim()) {
                e.preventDefault();
                onSend(input.trim());
              }
            }}
            placeholder={t("practice.session.askPlaceholder")}
            className="flex-1 px-3 py-2 rounded-lg bg-background border text-sm focus:outline-none focus:ring-2 focus:ring-primary/30"
            disabled={pending}
          />
          <button
            onClick={() => input.trim() && onSend(input.trim())}
            disabled={!input.trim() || pending}
            aria-label={t("practice.session.sendAria")}
            className="h-9 w-9 rounded-lg bg-primary text-primary-foreground grid place-items-center disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

// ── Final report view (shown when session.status === completed) ────────────

function FinalReportView({
  session,
  trackSlug,
}: {
  session: MockInterviewSession;
  trackSlug: string;
}) {
  const report = session.final_report!;
  const { t } = useI18n();
  return (
    <div className="mx-auto w-full max-w-3xl px-6 py-12 lg:py-16 overflow-y-auto">
      <div className="mb-4 flex flex-wrap items-center gap-x-5 gap-y-2">
        <BackToDashboard className="text-xs" />
        <Link
          href={`/practice/track/${trackSlug}`}
          className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground transition-colors"
        >
          {t("practice.session.backTo", { track: trackSlug })}
        </Link>
      </div>
      <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-primary mb-2">
        {t("practice.session.finalReport")}
      </p>
      <h1 className="text-4xl font-bold tracking-tight mb-3">{session.problem.title}</h1>
      <p className="text-base text-muted-foreground mb-8">{report.summary}</p>

      <Card className="p-6 border bg-card mb-6">
        <div className="flex items-end gap-6 mb-5">
          <div>
            <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-1">
              {t("practice.session.overall")}
            </p>
            <p className="text-5xl font-bold tabular-nums">
              {report.overall_score}
              <span className="text-2xl text-muted-foreground">/10</span>
            </p>
          </div>
          <div className="flex-1 pb-3">
            <div className="text-xs text-muted-foreground mb-1">
              {t("practice.session.phasesCompleted", { n: report.completed_phases, total: report.total_phases })}
            </div>
            <div className="h-2 bg-muted rounded-full overflow-hidden">
              <div
                className="h-full bg-primary"
                style={{
                  width: `${Math.round((report.completed_phases / report.total_phases) * 100)}%`,
                }}
              />
            </div>
          </div>
        </div>

        <div className="space-y-2">
          {session.phases.map((p) => {
            const score = report.per_phase_scores[p.key];
            return (
              <div key={p.key} className="flex items-center gap-3">
                <span className="text-xs font-medium text-foreground w-40 truncate">
                  {p.label}
                </span>
                <div className="flex-1 h-1.5 bg-muted rounded-full overflow-hidden">
                  <div
                    className={cn(
                      "h-full",
                      (score ?? 0) >= 8
                        ? "bg-emerald-500"
                        : (score ?? 0) >= 6
                          ? "bg-amber-500"
                          : "bg-rose-400"
                    )}
                    style={{ width: `${((score ?? 0) / 10) * 100}%` }}
                  />
                </div>
                <span className="text-xs tabular-nums w-10 text-right text-muted-foreground">
                  {score != null ? `${score}/10` : "-"}
                </span>
              </div>
            );
          })}
        </div>
      </Card>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-5 mb-6">
        <Card className="p-5 border bg-emerald-50 border-emerald-200">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-emerald-700 mb-2">
            {t("practice.session.didWell")}
          </p>
          <ul className="space-y-1.5">
            {report.strengths.map((s, i) => (
              <li key={i} className="text-[13px] text-foreground flex items-start gap-2">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500 mt-0.5 shrink-0" />
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </Card>
        <Card className="p-5 border bg-rose-50 border-rose-200">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-rose-700 mb-2">
            {t("practice.session.nextSteps")}
          </p>
          <ul className="space-y-1.5">
            {report.next_steps.map((s, i) => (
              <li key={i} className="text-[13px] text-foreground flex items-start gap-2">
                <ArrowRight className="h-3.5 w-3.5 text-rose-500 mt-0.5 shrink-0" />
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </Card>
      </div>

      {report.recommended_lessons.length > 0 && (
        <Card className="p-5 border bg-card mb-6">
          <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground mb-2">
            {t("practice.session.recommended")}
          </p>
          <div className="flex flex-wrap gap-2">
            {report.recommended_lessons.map((slug) => (
              <Link
                key={slug}
                href={`/learn/${trackSlug}`}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full border bg-muted/30 text-xs text-foreground hover:text-primary hover:border-primary/40 transition-colors"
              >
                {slug.replaceAll("-", " ")}
                <ArrowRight className="h-3 w-3" />
              </Link>
            ))}
          </div>
        </Card>
      )}

      <div className="flex items-center gap-3">
        <Link href={`/practice/track/${trackSlug}`}>
          <Button variant="outline" size="default" className="gap-1.5">
            <ArrowLeft className="h-3.5 w-3.5" />
            {t("practice.session.tryAnother")}
          </Button>
        </Link>
      </div>
    </div>
  );
}

// ── Helpers ────────────────────────────────────────────────────────────────

function isCodingPhase(key: string): boolean {
  return key === "code";
}

function codingTemplate(problemTitle: string): string {
  return `# ${problemTitle}\n\ndef solve(*args):\n    """\n    Your solution here.\n    Walk through your approach in comments.\n    """\n    pass\n\n\nif __name__ == "__main__":\n    # Quick local test\n    pass\n`;
}

function SessionSkeleton() {
  return (
    <div className="flex h-full">
      <aside className="w-[420px] border-r bg-muted/20 p-5 space-y-4">
        <Skeleton className="h-4 w-20" />
        <Skeleton className="h-8 w-4/5" />
        <Skeleton className="h-3 w-3/5" />
        <Skeleton className="h-10 w-full" />
        <Skeleton className="h-40 w-full" />
      </aside>
      <main className="flex-1 p-6">
        <Skeleton className="h-6 w-1/2 mb-4" />
        <Skeleton className="h-full w-full" />
      </main>
    </div>
  );
}
