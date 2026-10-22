"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { CalendarClock } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { AGE_GATE_EVENT, type AgeGateReason } from "@/lib/api";
import { useI18n } from "@/lib/i18n";

/** Explains a refused study-abroad write: birth year and profile consent first, adults only. */
export function AgeGateProvider({ children }: { children: ReactNode }) {
  const [reason, setReason] = useState<AgeGateReason | null>(null);
  const { t } = useI18n();

  useEffect(() => {
    const show = (event: Event) => setReason((event as CustomEvent<AgeGateReason>).detail);
    window.addEventListener(AGE_GATE_EVENT, show);
    return () => window.removeEventListener(AGE_GATE_EVENT, show);
  }, []);

  // Missing birth year or profile consent are both fixed on My journey; minors see the waitlist.
  const toJourney = reason === "birth_year_required" || reason === "journey_profile_consent_required";
  const copy =
    reason === "journey_profile_consent_required"
      ? "consent"
      : reason === "birth_year_required"
        ? "birthYear"
        : "adults";
  return (
    <>
      {children}
      <Dialog open={reason !== null} onOpenChange={(open) => !open && setReason(null)}>
        <DialogContent className="mx-auto max-w-md" role="dialog" aria-modal="true" aria-labelledby="age-gate-title">
          <DialogHeader>
            <div className="flex items-center gap-2">
              <CalendarClock className="h-4 w-4 text-primary" />
              <DialogTitle id="age-gate-title">{t(`journey.ageGate.${copy}Title`)}</DialogTitle>
            </div>
          </DialogHeader>
          <div className="space-y-4 px-6 py-5 text-sm">
            <DialogDescription className="text-sm leading-relaxed">
              {t(`journey.ageGate.${copy}Body`)}
            </DialogDescription>
            <div className="flex justify-end gap-2 pt-1">
              <Button variant="outline" onClick={() => setReason(null)}>
                {t("journey.ageGate.close")}
              </Button>
              <Link
                href={toJourney ? "/journey" : "/study-abroad"}
                className={buttonVariants()}
                onClick={() => setReason(null)}
              >
                {t(toJourney ? "journey.ageGate.openJourney" : "journey.ageGate.openWaitlist")}
              </Link>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}
