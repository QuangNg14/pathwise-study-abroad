"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Lightbulb, Send, Loader2 } from "lucide-react";
import Link from "next/link";
import { useState, useRef } from "react";
import { practiceApi, streamAI } from "@/lib/api";
import { tryParseJson } from "@/lib/ai-json";
import {
  aiWorkApi,
  errorCode,
  type CourseProblemDetail,
  type RubricGradeResult,
} from "@/lib/ai-work-api";
import { queryKeys } from "@/lib/query-keys";
import { Card } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { CourseLocked } from "@/components/learn/CourseLocked";
import { LessonMarkdown } from "@/components/learn/LessonMarkdown";
import { RubricResult, RubricSummary } from "@/components/practice/RubricResult";
import { SolutionPanel, SolutionStatusBadge } from "@/components/solutions/SolutionPanel";
import { SolutionReveal } from "@/components/solutions/SolutionReveal";
import { difficultyLabel } from "@/components/questions/QuestionTypeBadge";
import { useI18n } from "@/lib/i18n";

const difficultyColor: Record<string, string> = {
  easy: "bg-green-100 text-green-700 dark:bg-green-900/30 dark:text-green-400",
  medium:
    "bg-yellow-100 text-yellow-700 dark:bg-yellow-900/30 dark:text-yellow-400",
  hard: "bg-red-100 text-red-700 dark:bg-red-900/30 dark:text-red-400",
};

interface PracticeFeedback {
  score?: number;
  strengths?: string[];
  improvements?: string[];
  model_answer?: string;
}

function FeedbackList({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null;
  return (
    <div>
      <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</h4>
      <ul className="list-disc space-y-1 pl-5">
        {items.map((item, i) => (
          <li key={i}>{item}</li>
        ))}
      </ul>
    </div>
  );
}

export function PracticeProblemView({ problemId }: { problemId: string }) {
  const [answer, setAnswer] = useState("");
  const [feedback, setFeedback] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const feedbackRef = useRef<HTMLDivElement>(null);
  const { locale, t } = useI18n();
  const queryClient = useQueryClient();
  const [justRevealed, setJustRevealed] = useState(false);
  const [labResult, setLabResult] = useState<RubricGradeResult | null>(null);

  const { data: problem, isLoading, isError } = useQuery({
    queryKey: queryKeys.practice.problem(problemId),
    queryFn: () => practiceApi.getProblem(problemId),
    enabled: !!problemId,
  });
  // Rubric-graded labs (AI@Work) are graded as JSON against a versioned rubric.
  const lab = (problem as CourseProblemDetail | undefined)?.rubric
    ? (problem as CourseProblemDetail)
    : null;

  function labError(err: unknown): string {
    const { status, code } = errorCode(err);
    if (status === 402 && code === "course_access_required") return t("practice.lab.lockedBody");
    if (status === 402 && code === "daily_limit") return t("practice.lab.errorDaily");
    if (status === 402) return t("practice.lab.errorCredits");
    if (status === 422) return t("practice.lab.errorLength");
    if (status === 503) return t("practice.lab.errorUnavailable");
    return t("practice.problem.evaluateFailed");
  }

  async function handleLabSubmit() {
    setIsSubmitting(true);
    setSubmitError(null);
    setLabResult(null);
    try {
      setLabResult(await aiWorkApi.submitLab(problemId, answer.trim()));
      requestAnimationFrame(() => feedbackRef.current?.scrollIntoView({ behavior: "smooth" }));
    } catch (err) {
      setSubmitError(labError(err));
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleSubmit() {
    if (!answer.trim() || isSubmitting) return;
    if (lab) {
      await handleLabSubmit();
      return;
    }
    const token = await (window as Window & typeof globalThis & { Clerk?: { session?: { getToken(): Promise<string> } } }).Clerk?.session?.getToken();

    setIsSubmitting(true);
    setSubmitError(null);
    setFeedback("");

    try {
      for await (const chunk of streamAI(
        `/practice/problems/${problemId}/submit`,
        { answer: answer.trim() },
        token
      )) {
        try {
          const parsed = JSON.parse(chunk);
          if (parsed.error) {
            setSubmitError(parsed.error);
            break;
          }
          if (parsed.text) {
            setFeedback((prev) => prev + parsed.text);
            feedbackRef.current?.scrollIntoView({ behavior: "smooth" });
          }
        } catch {
          // raw chunk
          setFeedback((prev) => prev + chunk);
        }
      }
    } catch {
      setSubmitError(t("practice.problem.evaluateFailed"));
    } finally {
      setIsSubmitting(false);
    }
  }

  // The model streams a JSON object; render it once complete, raw text only as a fallback.
  const candidate = isSubmitting ? null : tryParseJson<PracticeFeedback>(feedback);
  const parsedFeedback =
    candidate &&
    !Array.isArray(candidate) &&
    (typeof candidate.score === "number" ||
      candidate.strengths ||
      candidate.improvements ||
      candidate.model_answer)
      ? candidate
      : null;

  if (isLoading) {
    return (
      <div className="max-w-2xl mx-auto p-6 space-y-4">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="h-8 w-64" />
        <Skeleton className="h-3 w-full" />
        <Skeleton className="h-32 w-full" />
      </div>
    );
  }

  if (isError || !problem) {
    return (
      <div className="max-w-2xl mx-auto p-6">
        <Card className="flex flex-col items-center justify-center py-20 border-dashed">
          <p className="text-sm font-medium text-destructive">{t("practice.problem.notFound")}</p>
          <Link href="/practice" className="mt-3">
            <Button variant="outline" size="sm">
              <ArrowLeft className="h-3.5 w-3.5 mr-1.5" />
              {t("practice.problem.back")}
            </Button>
          </Link>
        </Card>
      </div>
    );
  }

  return (
    <div className="max-w-2xl mx-auto p-6">
      <Link
        href={lab?.track_slug ? `/learn/${lab.track_slug}` : "/practice"}
        className="inline-flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground mb-6 transition-colors"
      >
        <ArrowLeft className="h-3 w-3" />
        {lab?.track_slug ? t("practice.lab.backToCourse") : t("practice.problem.all")}
      </Link>

      <div className="mb-6">
        <div className="flex items-center gap-2 mb-2">
          <h1 className="text-xl font-bold">{problem.title}</h1>
          <Badge
            className={`text-[10px] px-1.5 py-0 ${difficultyColor[problem.difficulty] ?? ""}`}
            variant="outline"
          >
            {locale === "en" ? problem.difficulty : difficultyLabel(problem.difficulty, locale)}
          </Badge>
        </div>
        {problem.category && (
          <p className="text-xs text-muted-foreground">{problem.category}</p>
        )}
      </div>

      <Card className="p-5 mb-6">
        {lab ? (
          <LessonMarkdown content={problem.description} />
        ) : (
          <p className="text-sm leading-relaxed whitespace-pre-wrap">
            {problem.description}
          </p>
        )}
        {problem.hints && problem.hints.length > 0 && (
          <div className="mt-4 space-y-1">
            {problem.hints.map((hint, i) => (
              <div
                key={i}
                className="flex items-start gap-2 text-xs text-muted-foreground"
              >
                <Lightbulb className="h-3 w-3 mt-0.5 shrink-0" />
                {hint}
              </div>
            ))}
          </div>
        )}
      </Card>

      {lab?.rubric && <RubricSummary rubric={lab.rubric} />}

      {/* Answer form */}
      {lab?.course_locked ? (
        <CourseLocked
          className="mb-6"
          title={t("practice.lab.lockedTitle")}
          body={t("practice.lab.lockedBody")}
        />
      ) : (
        <div className="space-y-3 mb-6">
          <label className="text-sm font-medium">{t("practice.problem.yourAnswer")}</label>
          <textarea
            value={answer}
            onChange={(e) => setAnswer(e.target.value)}
            placeholder={lab ? t("practice.lab.placeholder") : t("practice.problem.placeholder")}
            rows={lab ? 12 : 8}
            maxLength={lab ? 12000 : undefined}
            className="w-full rounded-md border bg-background px-3 py-2 text-sm outline-none focus:border-primary resize-y"
            disabled={isSubmitting}
          />
          <Button
            onClick={handleSubmit}
            disabled={isSubmitting || !answer.trim()}
            size="sm"
            className="gap-1.5"
          >
            {isSubmitting ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Send className="h-3.5 w-3.5" />
            )}
            {lab
              ? isSubmitting
                ? t("practice.lab.grading")
                : t("practice.lab.submit")
              : isSubmitting
                ? t("practice.problem.evaluating")
                : t("practice.problem.submit")}
          </Button>
          {lab && <p className="text-xs text-muted-foreground">{t("practice.lab.creditNote")}</p>}
          {submitError && (
            <p className="text-sm text-destructive">{submitError}</p>
          )}
        </div>
      )}

      {labResult && (
        <div ref={feedbackRef}>
          <RubricResult result={labResult} />
        </div>
      )}

      {/* Feedback */}
      {feedback && (
        <Card className="p-5" ref={feedbackRef}>
          <h3 className="text-sm font-semibold mb-3">{t("practice.problem.aiFeedback")}</h3>
          {parsedFeedback ? (
            <div className="space-y-4 text-sm leading-relaxed">
              {typeof parsedFeedback.score === "number" && (
                <p className="font-semibold">{t("practice.problem.score", { n: parsedFeedback.score })}</p>
              )}
              <FeedbackList title={t("practice.problem.strengths")} items={parsedFeedback.strengths} />
              <FeedbackList title={t("practice.problem.improvements")} items={parsedFeedback.improvements} />
              {parsedFeedback.model_answer && (
                <div>
                  <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">
                    {t("practice.problem.modelAnswer")}
                  </h4>
                  <p className="whitespace-pre-wrap">{parsedFeedback.model_answer}</p>
                </div>
              )}
            </div>
          ) : isSubmitting ? (
            <p className="flex items-center gap-2 text-sm text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" /> {t("practice.problem.evaluatingAnswer")}
            </p>
          ) : (
            <div className="text-sm whitespace-pre-wrap leading-relaxed">{feedback}</div>
          )}
        </Card>
      )}

      {problem.solution && (
        <details open={justRevealed} className="group mt-6 rounded-lg border bg-card">
          <summary className="flex cursor-pointer select-none list-none items-center gap-2 px-4 py-3 text-sm font-medium hover:bg-muted/30">
            {t("practice.problem.showSolution")}
            <span className="ml-auto">
              <SolutionStatusBadge solution={problem.solution} />
            </span>
          </summary>
          <div className="px-4 pb-4">
            <SolutionPanel solution={problem.solution} compact />
          </div>
        </details>
      )}

      {problem.solution_reveal && !problem.solution_reveal.revealed && (
        <SolutionReveal
          className="mt-6"
          state={problem.solution_reveal}
          onReveal={() => practiceApi.revealSolution(problem.id)}
          onRevealed={(data) => {
            setJustRevealed(true);
            queryClient.setQueryData(queryKeys.practice.problem(problemId), data);
          }}
        />
      )}
    </div>
  );
}
