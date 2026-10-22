"use client";

import { useState, type ReactNode } from "react";
import { useMutation } from "@tanstack/react-query";
import { ArrowLeft, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { GoalPicker, MinorNotice } from "@/components/journey/shared";
import {
  journeyApi,
  journeyErrorDetail,
  mayBeMinor,
  type JourneyGoal,
  type JourneyProfileState,
} from "@/lib/journey-api";
import { useI18n } from "@/lib/i18n";

type Step = "birth" | "details" | "minor";

/** Birth year first; a possible minor stops here and only the year is stored. */
export function JourneyProfileForm({
  initialBirthYear = null,
  initialGoal = null,
  goals,
  showGoalPicker = true,
  consentGranted = false,
  extra,
  extraReady = true,
  beforeSave,
  submitLabel,
  onSaved,
  onBack,
}: {
  initialBirthYear?: number | null;
  initialGoal?: JourneyGoal | null;
  goals?: JourneyGoal[];
  showGoalPicker?: boolean;
  consentGranted?: boolean;
  extra?: ReactNode;
  extraReady?: boolean;
  beforeSave?: () => Promise<boolean>;
  submitLabel?: string;
  onSaved: (state: JourneyProfileState) => void;
  onBack?: () => void;
}) {
  const { t } = useI18n();
  const adultYear = initialBirthYear !== null && !mayBeMinor(initialBirthYear);
  const [step, setStep] = useState<Step>(adultYear ? "details" : "birth");
  const [yearText, setYearText] = useState(initialBirthYear ? String(initialBirthYear) : "");
  const [goal, setGoal] = useState<JourneyGoal | null>(initialGoal);
  const [consent, setConsent] = useState(consentGranted);
  const [error, setError] = useState<string | null>(null);
  const birthYear = Number(yearText);
  const currentYear = new Date().getFullYear();
  const yearValid = /^\d{4}$/.test(yearText) && birthYear >= 1900 && birthYear <= currentYear;

  const recordMinor = useMutation({
    mutationFn: () => journeyApi.saveProfile({ birth_year: birthYear }),
    onSuccess: () => setStep("minor"),
    onError: (err) => {
      if (journeyErrorDetail(err) === "minor_blocked") setStep("minor");
      else setError(t("journey.saveError"));
    },
  });

  const save = useMutation({
    mutationFn: async () => {
      if (beforeSave && !(await beforeSave())) return null;
      return journeyApi.saveProfile({
        birth_year: birthYear,
        goal: goal ?? undefined,
        consent: consent && !consentGranted ? true : undefined,
      });
    },
    onSuccess: (state) => {
      if (state) onSaved(state);
    },
    onError: (err) => {
      const detail = journeyErrorDetail(err);
      if (detail === "minor_blocked") setStep("minor");
      else if (detail === "journey_profile_consent_required") setError(t("journey.consent.required"));
      else if (detail !== "consent_required") setError(t("journey.saveError"));
    },
  });

  function submitYear() {
    setError(null);
    if (!yearValid) {
      setError(t("journey.birthYear.invalid"));
      return;
    }
    if (mayBeMinor(birthYear)) recordMinor.mutate();
    else setStep("details");
  }

  if (step === "minor") {
    return (
      <div className="space-y-4">
        <MinorNotice />
        {onBack && (
          <Button variant="outline" onClick={onBack}>
            <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
            {t("journey.back")}
          </Button>
        )}
      </div>
    );
  }

  if (step === "birth") {
    return (
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          submitYear();
        }}
        noValidate
      >
        <div className="space-y-1.5">
          <label htmlFor="journey-birth-year" className="text-sm font-semibold">
            {t("journey.birthYear.label")}
          </label>
          <p id="journey-birth-year-hint" className="text-xs text-muted-foreground">
            {t("journey.birthYear.why")}
          </p>
          <Input
            id="journey-birth-year"
            inputMode="numeric"
            autoComplete="bday-year"
            maxLength={4}
            value={yearText}
            onChange={(e) => setYearText(e.target.value.replace(/\D/g, ""))}
            aria-describedby="journey-birth-year-hint"
            aria-invalid={error ? true : undefined}
            className="max-w-[10rem]"
          />
        </div>
        {error && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <div className="flex gap-3">
          {onBack && (
            <Button type="button" variant="outline" onClick={onBack}>
              <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
              {t("journey.back")}
            </Button>
          )}
          <Button type="submit" disabled={recordMinor.isPending}>
            {recordMinor.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : t("journey.continue")}
          </Button>
        </div>
      </form>
    );
  }

  const ready = goal !== null && (consent || consentGranted) && extraReady;
  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        save.mutate();
      }}
    >
      {showGoalPicker && (
        <div className="space-y-2">
          <h2 className="text-base font-semibold">{t("journey.goalQuestion")}</h2>
          <GoalPicker value={goal} onChange={setGoal} goals={goals} />
        </div>
      )}
      {extra}
      {!consentGranted && (
        <label className="flex items-start gap-3 rounded-xl border p-4 text-sm">
          <input
            type="checkbox"
            className="mt-0.5 h-4 w-4 accent-primary"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            required
          />
          <span>{t("journey.consent.label")}</span>
        </label>
      )}
      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <div className="flex gap-3">
        {(onBack || !adultYear) && (
          <Button
            type="button"
            variant="outline"
            onClick={() => (adultYear ? onBack?.() : setStep("birth"))}
          >
            <ArrowLeft className="mr-1 h-4 w-4" aria-hidden="true" />
            {t("journey.back")}
          </Button>
        )}
        <Button type="submit" className="flex-1" disabled={!ready || save.isPending}>
          {save.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : submitLabel ?? t("journey.save")}
        </Button>
      </div>
    </form>
  );
}
