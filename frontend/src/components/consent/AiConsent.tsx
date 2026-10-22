"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Loader2, ShieldCheck } from "lucide-react";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { AI_CONSENT_REQUIRED_EVENT, apiErrorMessage, meApi, requestAiConsent } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { useI18n } from "@/lib/i18n";

/** Opens the AI data notice whenever an AI call is refused for missing consent. */
export function AiConsentProvider({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const queryClient = useQueryClient();
  const { t } = useI18n();

  useEffect(() => {
    const show = () => setOpen(true);
    window.addEventListener(AI_CONSENT_REQUIRED_EVENT, show);
    return () => window.removeEventListener(AI_CONSENT_REQUIRED_EVENT, show);
  }, []);

  const grant = useMutation({
    mutationFn: () => meApi.grantConsents(["ai_processing"]),
    onSuccess: (state) => {
      queryClient.setQueryData(queryKeys.me.consents, state);
      setOpen(false);
    },
  });

  return (
    <>
      {children}
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="mx-auto max-w-lg" role="dialog" aria-modal="true" aria-labelledby="ai-consent-title">
          <DialogHeader>
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4 text-primary" />
              <DialogTitle id="ai-consent-title">{t("consent.ai.title")}</DialogTitle>
            </div>
          </DialogHeader>
          <div className="space-y-4 px-6 py-5 text-sm">
            <DialogDescription className="text-sm leading-relaxed">
              {t("consent.ai.body")}
            </DialogDescription>
            <p className="text-xs text-muted-foreground">
              {t("consent.ai.withdrawPrefix")}{" "}
              <Link href="/settings" className="underline" onClick={() => setOpen(false)}>
                {t("consent.ai.settings")}
              </Link>
              {t("consent.ai.the")}{" "}
              <Link href="/privacy" className="underline" onClick={() => setOpen(false)}>
                {t("consent.ai.privacy")}
              </Link>{" "}
              {t("consent.ai.providersSuffix")}
            </p>
            {grant.isError && (
              <p role="alert" className="text-xs text-destructive">
                {apiErrorMessage(grant.error, t("consent.saveFailed"))}
              </p>
            )}
            <div className="flex justify-end gap-2 pt-1">
              <Button variant="outline" onClick={() => setOpen(false)} disabled={grant.isPending}>
                {t("consent.notNow")}
              </Button>
              <Button onClick={() => grant.mutate()} disabled={grant.isPending}>
                {grant.isPending && <Loader2 className="h-4 w-4 animate-spin" />}
                {t("consent.agree")}
              </Button>
            </div>
          </div>
        </DialogContent>
      </Dialog>
    </>
  );
}

/** Shows the AI notice up front in flows whose first action is an AI call (editor, mock interview). */
export function useAiConsentPrompt(): void {
  const { data } = useQuery({ queryKey: queryKeys.me.consents, queryFn: meApi.consents, staleTime: 5 * 60_000 });
  const prompted = useRef(false);

  useEffect(() => {
    if (data && !data.active.ai_processing && !prompted.current) {
      prompted.current = true;
      requestAiConsent();
    }
  }, [data]);
}
