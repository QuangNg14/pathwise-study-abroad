"use client";

import { useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { WAITLIST_PILLARS, journeyApi, type WaitlistPillar, type WaitlistRole } from "@/lib/journey-api";
import { useI18n } from "@/lib/i18n";

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

export function WaitlistForm({ initialPillar = "master" }: { initialPillar?: WaitlistPillar }) {
  const { t, locale } = useI18n();
  const [pillar, setPillar] = useState<WaitlistPillar>(initialPillar);
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<WaitlistRole>("student");
  const [adult, setAdult] = useState(false);
  const [website, setWebsite] = useState("");
  const [error, setError] = useState<string | null>(null);

  const join = useMutation({
    mutationFn: () =>
      journeyApi.joinWaitlist({
        email: email.trim(),
        pillar,
        role,
        is_adult_confirmed: adult,
        locale,
        source: "study-abroad-landing",
        website: website || undefined,
      }),
    onError: (err) => {
      const status = (err as { response?: { status?: number } })?.response?.status;
      setError(t(status === 429 ? "journey.wl.rateLimited" : "journey.wl.error"));
    },
  });

  if (join.isSuccess) {
    return (
      <p role="status" className="flex items-start gap-2 rounded-xl border border-emerald-500/40 bg-emerald-500/5 p-4 text-sm">
        <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-emerald-600" aria-hidden="true" />
        {t("journey.wl.done", { pillar: t(`journey.pillar.${pillar}.title`) })}
      </p>
    );
  }

  return (
    <form
      className="space-y-4"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        setError(null);
        if (!EMAIL_RE.test(email.trim())) {
          setError(t("journey.wl.invalidEmail"));
          return;
        }
        if (!adult) {
          setError(t("journey.wl.adultRequired"));
          return;
        }
        join.mutate();
      }}
    >
      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">{t("journey.wl.pillar")}</legend>
        <div className="flex flex-wrap gap-2">
          {WAITLIST_PILLARS.map((p) => (
            <label
              key={p}
              className="flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1.5 text-sm has-[:checked]:border-primary has-[:checked]:bg-primary/10"
            >
              <input
                type="radio"
                name="waitlist-pillar"
                value={p}
                checked={pillar === p}
                onChange={() => setPillar(p)}
                className="h-3.5 w-3.5 accent-primary"
              />
              {t(`journey.pillar.${p}.title`)}
            </label>
          ))}
        </div>
      </fieldset>

      <fieldset className="space-y-2">
        <legend className="text-sm font-semibold">{t("journey.wl.role")}</legend>
        {(["student", "parent"] as WaitlistRole[]).map((r) => (
          <label key={r} className="flex items-center gap-2 text-sm">
            <input
              type="radio"
              name="waitlist-role"
              value={r}
              checked={role === r}
              onChange={() => setRole(r)}
              className="h-4 w-4 accent-primary"
            />
            {t(`journey.wl.role.${r}`)}
          </label>
        ))}
        <p className="text-xs text-muted-foreground">{t("journey.wl.parentNote")}</p>
      </fieldset>

      <div className="space-y-1.5">
        <label htmlFor="waitlist-email" className="text-sm font-semibold">
          {t("journey.wl.email")}
        </label>
        <Input
          id="waitlist-email"
          type="email"
          autoComplete="email"
          maxLength={320}
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
        />
      </div>

      <div aria-hidden="true" className="absolute -left-[9999px] h-px w-px overflow-hidden">
        <label htmlFor="waitlist-website">{t("journey.wl.honeypot")}</label>
        <input
          id="waitlist-website"
          name="website"
          tabIndex={-1}
          autoComplete="off"
          value={website}
          onChange={(e) => setWebsite(e.target.value)}
        />
      </div>

      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          className="mt-0.5 h-4 w-4 accent-primary"
          checked={adult}
          onChange={(e) => setAdult(e.target.checked)}
          required
        />
        <span>{t("journey.wl.adult")}</span>
      </label>

      {error && (
        <p role="alert" className="text-sm text-destructive">
          {error}
        </p>
      )}
      <Button type="submit" disabled={join.isPending} className="w-full sm:w-auto">
        {join.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : t("journey.wl.submit")}
      </Button>
    </form>
  );
}
