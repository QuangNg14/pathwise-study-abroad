"use client";

import { useEffect, useState, type ReactNode } from "react";
import Link from "next/link";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, ShieldCheck } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { CONSENT_REQUIRED_EVENT, apiErrorMessage, meApi } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { useI18n } from "@/lib/i18n";

export const SIGNUP_PURPOSES = ["terms", "cross_border_transfer"] as const;

/** The two consents every account needs before it stores personal data (terms, cross-border). */
export function SignupConsentFields({
  agreeTerms,
  agreeCrossBorder,
  onTermsChange,
  onCrossBorderChange,
  onNavigate,
}: {
  agreeTerms: boolean;
  agreeCrossBorder: boolean;
  onTermsChange: (value: boolean) => void;
  onCrossBorderChange: (value: boolean) => void;
  onNavigate?: () => void;
}) {
  const { t } = useI18n();
  return (
    <>
      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          className="mt-0.5 h-4 w-4 accent-primary"
          checked={agreeTerms}
          onChange={(e) => onTermsChange(e.target.checked)}
          required
        />
        <span>
          {t("consent.iAgreeTo")}{" "}
          <Link href="/terms" target="_blank" className="underline" onClick={onNavigate}>
            {t("consent.termsOfService")}
          </Link>{" "}
          {t("consent.and")}{" "}
          <Link href="/privacy" target="_blank" className="underline" onClick={onNavigate}>
            {t("consent.privacyPolicy")}
          </Link>
          . <span className="text-muted-foreground">{t("consent.required")}</span>
        </span>
      </label>
      <label className="flex items-start gap-3 text-sm">
        <input
          type="checkbox"
          className="mt-0.5 h-4 w-4 accent-primary"
          checked={agreeCrossBorder}
          onChange={(e) => onCrossBorderChange(e.target.checked)}
          required
        />
        <span>
          {t("consent.crossBorder")}{" "}
          <span className="text-muted-foreground">{t("consent.required")}</span>
        </span>
      </label>
    </>
  );
}

/** Opens the signup consent dialog whenever a write is refused with consent_required. */
export function SignupConsentProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const [agreeTerms, setAgreeTerms] = useState(false);
  const [agreeCrossBorder, setAgreeCrossBorder] = useState(false);
  const queryClient = useQueryClient();
  const { t } = useI18n();

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(CONSENT_REQUIRED_EVENT, show);
    return () => window.removeEventListener(CONSENT_REQUIRED_EVENT, show);
  }, []);

  const grant = useMutation({
    mutationFn: () => meApi.grantConsents([...SIGNUP_PURPOSES]),
    onSuccess: (state) => {
      queryClient.setQueryData(queryKeys.me.consents, state);
      setOpen(false);
    },
  });

  return (
    <>
      {children}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent
          className="mx-auto max-w-lg"
          role="dialog"
          aria-modal="true"
          aria-labelledby="signup-consent-title"
        >
          <DialogHeader>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-primary" />
              <DialogTitle id="signup-consent-title">{t("consent.signup.title")}</DialogTitle>
            </div>
          </DialogHeader>
          <form
            className="space-y-4 px-6 py-5 text-sm"
            onSubmit={(e) => {
              e.preventDefault();
              grant.mutate();
            }}
          >
            <DialogDescription className="text-sm">
              {t("consent.signup.body")}
            </DialogDescription>
            <SignupConsentFields
              agreeTerms={agreeTerms}
              agreeCrossBorder={agreeCrossBorder}
              onTermsChange={setAgreeTerms}
              onCrossBorderChange={setAgreeCrossBorder}
            />
            {grant.isError && (
              <p role="alert" className="text-xs text-destructive">
                {apiErrorMessage(grant.error, t("consent.saveFailed"))}
              </p>
            )}
            <div className="flex justify-end gap-2 pt-1">
              <Button type="button" variant="outline" onClick={() => setOpen(false)} disabled={grant.isPending}>
                {t("consent.notNow")}
              </Button>
              <Button type="submit" disabled={!agreeTerms || !agreeCrossBorder || grant.isPending}>
                {grant.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                {t("consent.agree")}
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">{t("consent.signup.repeat")}</p>
          </form>
        </DialogContent>
      </Dialog>
    </>
  );
}
