"use client";

import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ShieldAlert } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { admissionsApi, admissionsKeys, type AdmissionsStatus } from "@/lib/admissions-api";
import { useI18n } from "@/lib/i18n";

export function useAdmissionsStatus() {
  return useQuery({ queryKey: admissionsKeys.status, queryFn: admissionsApi.status });
}

const COPY = {
  birth_year_required: {
    title: "admissions.gate.birthYearTitle",
    body: "admissions.gate.birthYearBody",
    cta: { href: "/journey", key: "admissions.gate.birthYearCta" },
  },
  minor_blocked: {
    title: "admissions.gate.minorTitle",
    body: "admissions.gate.minorBody",
    cta: { href: "/parent", key: "admissions.gate.minorCta" },
  },
  adults_only: {
    title: "admissions.gate.adultsOnlyTitle",
    body: "admissions.gate.adultsOnlyBody",
    cta: null,
  },
} as const;

/** Explains why studio writes are blocked (age first, guardian link, adults-only, consent). */
export function GateBanner({ status }: { status: AdmissionsStatus | undefined }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [consentError, setConsentError] = useState(false);
  const consent = useMutation({
    mutationFn: admissionsApi.grantJourneyConsent,
    onSuccess: () => {
      setConsentError(false);
      queryClient.invalidateQueries({ queryKey: admissionsKeys.status });
    },
    onError: () => setConsentError(true),
  });

  const reason = status?.blocked_reason;
  if (!reason) return null;

  if (reason === "journey_consent_required") {
    return (
      <section
        aria-labelledby="studio-consent-title"
        className="mb-6 rounded-lg border border-sky-500/30 bg-sky-500/5 p-4"
      >
        <h2 id="studio-consent-title" className="text-sm font-semibold">
          {t("admissions.gate.consentTitle")}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">{t("admissions.gate.consentBody")}</p>
        <Button
          className="mt-3"
          size="sm"
          onClick={() => consent.mutate()}
          disabled={consent.isPending}
        >
          {t("admissions.gate.consentCta")}
        </Button>
        {consentError && (
          <p role="alert" className="mt-2 text-sm text-destructive">
            {t("admissions.gate.consentError")}
          </p>
        )}
      </section>
    );
  }

  const copy = COPY[reason];
  return (
    <section
      role="status"
      aria-labelledby="studio-gate-title"
      className="mb-6 flex gap-3 rounded-lg border border-amber-500/40 bg-amber-500/10 p-4"
    >
      <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-600" aria-hidden />
      <div>
        <h2 id="studio-gate-title" className="text-sm font-semibold">
          {t(copy.title)}
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">{t(copy.body)}</p>
        {copy.cta && (
          <Link href={copy.cta.href} className="mt-2 inline-block text-sm font-medium underline">
            {t(copy.cta.key)}
          </Link>
        )}
      </div>
    </section>
  );
}
