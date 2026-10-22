"use client";

import { useId, useState, type FormEvent } from "react";
import Link from "next/link";
import { CheckCircle2, Loader2, MessageSquareText } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { feedbackApi, type FeedbackCategory } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

const MIN_LENGTH = 10;
const MAX_LENGTH = 4000;
const CATEGORIES: FeedbackCategory[] = ["bug", "idea", "content", "other"];
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

type Status = "idle" | "sending" | "success";

export function FeedbackForm({ pagePath }: { pagePath?: string }) {
  const { t, locale } = useI18n();
  const ids = useId();
  const [category, setCategory] = useState<FeedbackCategory>("bug");
  const [message, setMessage] = useState("");
  const [email, setEmail] = useState("");
  const [website, setWebsite] = useState("");
  const [status, setStatus] = useState<Status>("idle");
  const [error, setError] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);

  const trimmed = message.trim();
  const tooShort = trimmed.length < MIN_LENGTH;
  const emailInvalid = email.trim() !== "" && !EMAIL_PATTERN.test(email.trim());

  async function handleSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    setTouched(true);
    if (tooShort || emailInvalid || status === "sending") return;
    setStatus("sending");
    setError(null);
    try {
      await feedbackApi.submit({
        message: trimmed,
        category,
        email: email.trim() || undefined,
        page_url: pagePath,
        locale,
        website,
      });
      setStatus("success");
    } catch (err) {
      const code = (err as { response?: { status?: number } })?.response?.status;
      setError(t(code === 429 ? "feedback.rateLimited" : code === 422 ? "feedback.invalid" : "feedback.error"));
      setStatus("idle");
    }
  }

  function reset() {
    setMessage("");
    setTouched(false);
    setError(null);
    setStatus("idle");
  }

  if (status === "success") {
    return (
      <div role="status" className="rounded-md border border-pathwise-teal/30 bg-card p-6">
        <CheckCircle2 className="mb-3 h-6 w-6 text-pathwise-teal" />
        <h2 className="mb-1 text-base font-bold">{t("feedback.successTitle")}</h2>
        <p className="mb-5 text-sm text-muted-foreground">{t("feedback.successBody")}</p>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" size="sm" onClick={reset}>
            {t("feedback.sendAnother")}
          </Button>
          <Link href="/">
            <Button type="button" variant="ghost" size="sm">
              {t("feedback.backHome")}
            </Button>
          </Link>
        </div>
      </div>
    );
  }

  const messageId = `${ids}-message`;
  const emailId = `${ids}-email`;
  const categoryId = `${ids}-category`;
  const showTooShort = touched && tooShort;
  const showEmailInvalid = touched && emailInvalid;

  return (
    <form onSubmit={handleSubmit} noValidate className="space-y-5 rounded-md border border-border bg-card p-5 sm:p-6">
      <div className="space-y-1.5">
        <label htmlFor={categoryId} className="text-sm font-medium">
          {t("feedback.category")}
        </label>
        <select
          id={categoryId}
          value={category}
          onChange={(e) => setCategory(e.target.value as FeedbackCategory)}
          className="h-9 w-full rounded-md border border-input bg-background px-3 text-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
        >
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>
              {t(`feedback.cat.${c}`)}
            </option>
          ))}
        </select>
      </div>

      <div className="space-y-1.5">
        <label htmlFor={messageId} className="text-sm font-medium">
          {t("feedback.message")}
        </label>
        <Textarea
          id={messageId}
          value={message}
          onChange={(e) => setMessage(e.target.value)}
          placeholder={t("feedback.messagePlaceholder")}
          maxLength={MAX_LENGTH}
          rows={6}
          required
          aria-invalid={showTooShort}
          aria-describedby={`${messageId}-hint`}
          className="rounded-md"
        />
        <div id={`${messageId}-hint`} className="flex items-center justify-between gap-3 text-xs">
          <span className={showTooShort ? "text-destructive" : "text-muted-foreground"}>
            {showTooShort ? t("feedback.tooShort", { min: MIN_LENGTH }) : ""}
          </span>
          <span className="tabular-nums text-muted-foreground" aria-live="polite">
            {message.length}/{MAX_LENGTH}
          </span>
        </div>
      </div>

      <div className="space-y-1.5">
        <label htmlFor={emailId} className="text-sm font-medium">
          {t("feedback.email")}
        </label>
        <Input
          id={emailId}
          type="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          aria-invalid={showEmailInvalid}
          aria-describedby={`${emailId}-hint`}
          className="rounded-md"
        />
        <p id={`${emailId}-hint`} className={`text-xs ${showEmailInvalid ? "text-destructive" : "text-muted-foreground"}`}>
          {showEmailInvalid ? t("feedback.emailInvalid") : t("feedback.emailHint")}
        </p>
      </div>

      {/* Honeypot: hidden from people and assistive tech; bots that fill it are rejected server-side. */}
      <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
        <label>
          {t("shell.honeypot")}
          <input type="text" name="website" tabIndex={-1} autoComplete="off" value={website} onChange={(e) => setWebsite(e.target.value)} />
        </label>
      </div>

      {pagePath && (
        <p className="text-xs text-muted-foreground">
          {t("feedback.pageLabel")}: <code className="rounded-sm bg-muted px-1 py-0.5">{pagePath}</code>
        </p>
      )}

      {error && (
        <p role="alert" className="rounded-sm border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm text-destructive">
          {error}
        </p>
      )}

      <Button type="submit" disabled={status === "sending"} className="gap-2">
        {status === "sending" ? <Loader2 className="h-4 w-4 animate-spin" /> : <MessageSquareText className="h-4 w-4" />}
        {status === "sending" ? t("feedback.sending") : t("feedback.submit")}
      </Button>
    </form>
  );
}
