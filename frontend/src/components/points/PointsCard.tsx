"use client";

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Award, Loader2 } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiErrorMessage, notifyCreditsChanged, pointsApi } from "@/lib/api";
import { useI18n } from "@/lib/i18n";
import { translateEnum } from "@/lib/i18n-dict";
import { COMMUNITY_EN } from "@/lib/i18n-dicts/community";

const POINTS_KEY = ["points", "me"] as const;
const QUICK_CREDITS = [1, 5];

// The API serves the quiz in English; texts that match the dictionary follow the active locale.
const QUIZ_KEY_BY_TEXT = new Map<string, string>(
  Object.entries(COMMUNITY_EN)
    .filter(([key]) => key.startsWith("community.quiz."))
    .map(([key, text]) => [text, key])
);

function RulesQuizForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const quizText = (text: string) => {
    const key = QUIZ_KEY_BY_TEXT.get(text);
    return key ? t(key) : text;
  };
  const quiz = useQuery({ queryKey: ["points", "quiz"], queryFn: pointsApi.quiz });
  const [answers, setAnswers] = useState<Record<number, number>>({});
  const submit = useMutation({
    mutationFn: () => pointsApi.submitQuiz((quiz.data?.questions ?? []).map((_, i) => answers[i] ?? -1)),
    onSuccess: (res) => {
      if (res.passed) onDone();
    },
  });
  if (quiz.isLoading) return <Loader2 className="mt-3 h-4 w-4 animate-spin" />;
  if (!quiz.data) return null;
  const wrong = new Set(submit.data?.wrong ?? []);
  return (
    <div className="mt-3 space-y-3 rounded-lg border p-4">
      {quiz.data.questions.map((q, i) => (
        <fieldset key={i} className="space-y-1">
          <legend className={`text-sm font-medium ${wrong.has(i) ? "text-destructive" : ""}`}>{quizText(q.question)}</legend>
          {q.options.map((opt, j) => (
            <label key={j} className="flex items-center gap-2 text-xs">
              <input
                type="radio"
                name={`quiz-${i}`}
                checked={answers[i] === j}
                onChange={() => setAnswers((a) => ({ ...a, [i]: j }))}
              />
              {quizText(opt)}
            </label>
          ))}
        </fieldset>
      ))}
      <Button
        size="sm"
        disabled={submit.isPending || Object.keys(answers).length < quiz.data.questions.length}
        onClick={() => submit.mutate()}
      >
        {t("community.points.quizSubmit")}
      </Button>
      {submit.data && !submit.data.passed && (
        <p className="text-xs text-destructive">{t("community.points.quizWrong")}</p>
      )}
    </div>
  );
}

function convertErrorKey(err: unknown) {
  const status = (err as { response?: { status?: number } })?.response?.status;
  return status === 402 ? "points.convert.insufficient" : "points.convert.failed";
}

function ConvertPointsForm({
  balance,
  rate,
  maxCredits,
  onDone,
}: {
  balance: number;
  rate: number;
  maxCredits: number;
  onDone: () => void;
}) {
  const { t } = useI18n();
  const [amount, setAmount] = useState("1");
  const limit = Math.min(Math.floor(balance / rate), maxCredits);
  const credits = Number(amount);
  const valid = Number.isInteger(credits) && credits >= 1 && credits <= limit;
  const convert = useMutation({
    mutationFn: pointsApi.convert,
    onSuccess: () => {
      setAmount("1");
      onDone();
      notifyCreditsChanged();
    },
  });

  return (
    <div className="mt-4 rounded-lg border p-4">
      <p className="text-xs font-medium">{t("points.convert.title")}</p>
      <p className="mt-1 text-xs text-muted-foreground">
        {t("points.convert.rate", { points: rate })} {t("points.convert.body")}
      </p>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <Input
          type="number"
          inputMode="numeric"
          min={1}
          max={Math.max(limit, 1)}
          step={1}
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          aria-label={t("points.convert.amount")}
          disabled={limit < 1}
          className="h-8 w-24"
        />
        {QUICK_CREDITS.map((n) => (
          <Button key={n} size="sm" variant="outline" disabled={n > limit} onClick={() => setAmount(String(n))}>
            {n}
          </Button>
        ))}
        <Button size="sm" variant="outline" disabled={limit < 1} onClick={() => setAmount(String(limit))}>
          {t("points.convert.max", { n: limit })}
        </Button>
        <Button size="sm" disabled={!valid || convert.isPending} onClick={() => convert.mutate(credits)}>
          {convert.isPending
            ? t("points.convert.converting")
            : valid
              ? t("points.convert.submit", { points: credits * rate })
              : t("points.convert.submitPlain")}
        </Button>
      </div>
      {limit < 1 && (
        <p className="mt-2 text-xs text-muted-foreground">{t("points.convert.needMore", { points: rate })}</p>
      )}
      {convert.isSuccess && (
        <p role="status" className="mt-2 text-xs text-emerald-600">
          {t("points.convert.success", { points: convert.data.points_spent, balance: convert.data.credits_remaining })}
        </p>
      )}
      {convert.isError && (
        <p role="alert" className="mt-2 text-xs text-destructive">
          {t(convertErrorKey(convert.error))}
        </p>
      )}
    </div>
  );
}

export function PointsCard() {
  const { t, locale } = useI18n();
  const levelName = (name: string) => translateEnum(locale, "pillar.level", name.toLowerCase(), name);
  const queryClient = useQueryClient();
  const [showQuiz, setShowQuiz] = useState(false);
  const [code, setCode] = useState("");
  const me = useQuery({ queryKey: POINTS_KEY, queryFn: pointsApi.me });
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: POINTS_KEY });
    queryClient.invalidateQueries({ queryKey: ["me", "entitlements"] });
  };
  const referral = useMutation({
    mutationFn: () => pointsApi.redeemReferral(code.trim()),
    onSuccess: () => {
      setCode("");
      refresh();
    },
  });
  const trial = useMutation({
    mutationFn: pointsApi.startProTrial,
    onSuccess: () => {
      refresh();
      notifyCreditsChanged();
    },
  });

  if (me.isLoading) {
    return (
      <Card className="p-6">
        <Loader2 className="h-4 w-4 animate-spin" />
      </Card>
    );
  }
  if (!me.data) {
    return (
      <Card className="p-6">
        <p role="alert" className="text-sm text-destructive">
          {apiErrorMessage(me.error, t("community.points.loadFailed"))}
        </p>
      </Card>
    );
  }

  const p = me.data;
  const floor = p.thresholds[p.lifetime_level] ?? 0;
  const next = p.thresholds[p.lifetime_level + 1];
  const pct = next ? Math.min(100, Math.round(((p.lifetime - floor) / (next - floor)) * 100)) : 100;

  return (
    <Card className="p-6">
      <div className="mb-1 flex items-center gap-2">
        <Award className="h-4 w-4 text-primary" />
        <h2 className="text-base font-semibold">{t("community.points.title")}</h2>
      </div>
      {!p.earns_points ? (
        <p className="text-xs text-muted-foreground">{t("community.points.teamNoPoints")}</p>
      ) : (
        <>
          <div className="mt-3 flex flex-wrap items-end gap-6">
            <div>
              <p className="text-xs text-muted-foreground">{t("community.points.level")}</p>
              <p className="text-lg font-semibold">
                {t("community.level", { level: p.level, name: levelName(p.level_name) })}
              </p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">{t("community.points.spendable")}</p>
              <p className="text-lg font-semibold">{p.balance}</p>
            </div>
            <div>
              <p className="text-xs text-muted-foreground">{t("community.points.lifetime")}</p>
              <p className="text-lg font-semibold">{p.lifetime}</p>
            </div>
            {p.streak_days > 0 && (
              <div>
                <p className="text-xs text-muted-foreground">{t("community.points.streak")}</p>
                <p className="text-lg font-semibold">{t("community.points.streakDays", { n: p.streak_days })}</p>
              </div>
            )}
          </div>
          <div className="mt-3 h-2 w-full overflow-hidden rounded-full bg-muted">
            <div className="h-full bg-primary" style={{ width: `${pct}%` }} />
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            {p.points_to_next != null && p.next_level_name
              ? t("community.points.toNext", { n: p.points_to_next, level: levelName(p.next_level_name) })
              : t("community.points.topLevel")}{" "}
            {t("community.points.unlockHint", { cost: p.unlock_cost, days: p.unlock_days })}
          </p>
          {p.decayed && (
            <p className="mt-1 text-xs text-amber-600">{t("community.points.decayed", { days: p.decay_days })}</p>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            {!p.quiz_done && (
              <Button size="sm" variant="outline" onClick={() => setShowQuiz((s) => !s)}>
                {t("community.points.takeQuiz")}
              </Button>
            )}
            {p.pro_trial.eligible && (
              <Button size="sm" disabled={trial.isPending} onClick={() => trial.mutate()}>
                {t("community.points.startTrial", { days: p.pro_trial.days, credits: p.pro_trial.credits })}
              </Button>
            )}
            {p.can_review && (
              <Link href="/review" className={buttonVariants({ size: "sm", variant: "outline" })}>
                {t("community.points.reviewQueue")}
              </Link>
            )}
          </div>
          {!p.pro_trial.used && !p.pro_trial.eligible && (
            <p className="mt-2 text-xs text-muted-foreground">
              {t("community.points.trialHint", { level: p.pro_trial.level_required, days: p.pro_trial.days })}
            </p>
          )}
          {trial.isError && (
            <p role="alert" className="mt-2 text-xs text-destructive">
              {apiErrorMessage(trial.error, t("community.points.trialFailed"))}
            </p>
          )}
          {showQuiz && !p.quiz_done && (
            <RulesQuizForm
              onDone={() => {
                setShowQuiz(false);
                refresh();
              }}
            />
          )}

          {p.points_per_credit > 0 && (
            <ConvertPointsForm
              balance={p.balance}
              rate={p.points_per_credit}
              maxCredits={p.convert_max_credits}
              onDone={refresh}
            />
          )}

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <div>
              <p className="text-xs font-medium">{t("community.points.referralCode")}</p>
              <p className="mt-1 font-mono text-sm">{p.referral_code ?? "..."}</p>
            </div>
            {!p.referred && (
              <div>
                <p className="text-xs font-medium">{t("community.points.referred")}</p>
                <div className="mt-1 flex gap-2">
                  <Input
                    value={code}
                    onChange={(e) => setCode(e.target.value)}
                    placeholder={t("community.points.referralPlaceholder")}
                    className="h-8"
                  />
                  <Button
                    size="sm"
                    variant="outline"
                    disabled={code.trim().length < 4 || referral.isPending}
                    onClick={() => referral.mutate()}
                  >
                    {t("community.points.referralApply")}
                  </Button>
                </div>
                {referral.isError && (
                  <p role="alert" className="mt-1 text-xs text-destructive">
                    {apiErrorMessage(referral.error, t("community.points.referralFailed"))}
                  </p>
                )}
              </div>
            )}
          </div>
        </>
      )}

      {p.history.length > 0 && (
        <ul className="mt-4 divide-y text-xs">
          {p.history.map((h, i) => (
            <li key={i} className="flex justify-between py-1.5">
              <span>
                {translateEnum(locale, "community.points.reason", h.reason)}
                <span className="ml-2 text-muted-foreground">
                  {new Date(h.created_at).toLocaleDateString(locale === "vi" ? "vi-VN" : "en-US")}
                </span>
              </span>
              <span className={h.delta >= 0 ? "text-emerald-600" : "text-destructive"}>
                {h.delta >= 0 ? `+${h.delta}` : h.delta}
              </span>
            </li>
          ))}
        </ul>
      )}
    </Card>
  );
}
