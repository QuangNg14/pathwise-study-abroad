"use client";

import { useState } from "react";
import Link from "next/link";
import { useClerk } from "@clerk/nextjs";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Download, Loader2, ShieldCheck, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { LEGAL_CONTACT } from "@/components/legal/LegalPage";
import { PointsCard } from "@/components/points/PointsCard";
import { apiErrorMessage, meApi, type ConsentPurpose } from "@/lib/api";
import { queryKeys } from "@/lib/query-keys";
import { useI18n } from "@/lib/i18n";

const CONFIRM_PHRASE = "DELETE";

const PURPOSES: ConsentPurpose[] = ["terms", "cross_border_transfer", "ai_processing", "marketing_email", "talent_pool"];

// Study-abroad purposes appear once the user has granted them at least once.
const STUDY_ABROAD_PURPOSES: ConsentPurpose[] = [
  "journey_profile",
  "research_tools",
  "ai_document_feedback",
  "guardian_link",
];

function formatDate(value: string | null, locale: string): string {
  return value ? new Date(value).toLocaleString(locale === "vi" ? "vi-VN" : "en-US") : "";
}

export function AccountSettings() {
  const queryClient = useQueryClient();
  const { signOut } = useClerk();
  const { locale, t } = useI18n();
  const [confirmText, setConfirmText] = useState("");
  const [exportError, setExportError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  const consents = useQuery({ queryKey: queryKeys.me.consents, queryFn: meApi.consents });

  const change = useMutation({
    mutationFn: ({ purpose, grant }: { purpose: ConsentPurpose; grant: boolean }) =>
      grant ? meApi.grantConsents([purpose]) : meApi.withdrawConsent(purpose),
    onSuccess: (state) => queryClient.setQueryData(queryKeys.me.consents, state),
  });

  const deletion = useMutation({
    mutationFn: meApi.deleteAccount,
    onSuccess: async () => {
      queryClient.clear();
      await signOut({ redirectUrl: "/account/delete?deleted=1" });
    },
  });

  async function downloadExport() {
    setExporting(true);
    setExportError(null);
    try {
      const blob = await meApi.exportData();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `pathwise-prep-export-${new Date().toISOString().slice(0, 10)}.json`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      setExportError(
        status === 429
          ? t("settings.exportRateLimited")
          : t("settings.exportFailed")
      );
    } finally {
      setExporting(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6 px-6 py-8">
      <PointsCard />

      <Card className="p-6">
        <div className="mb-1 flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-primary" />
          <h2 className="text-base font-semibold">{t("settings.consents")}</h2>
        </div>
        <p className="text-xs text-muted-foreground">
          {t("settings.consentsIntroPrefix", { version: consents.data?.policy_version ?? "..." })}{" "}
          <Link href="/privacy" className="underline">{t("settings.privacyPolicy")}</Link> {t("settings.and")}{" "}
          <Link href="/terms" className="underline">{t("settings.terms")}</Link>.
        </p>
        {consents.isLoading ? (
          <div className="mt-4 flex items-center gap-2 text-sm text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin" /> {t("settings.loadingConsents")}
          </div>
        ) : consents.isError ? (
          <p role="alert" className="mt-4 text-sm text-destructive">
            {apiErrorMessage(consents.error, t("settings.consentsLoadFailed"))}
          </p>
        ) : (
          <ul className="mt-4 divide-y">
            {[
              ...PURPOSES,
              ...STUDY_ABROAD_PURPOSES.filter((p) =>
                consents.data?.history.some((h) => h.purpose === p),
              ),
            ].map((purpose) => {
              const label = t(`settings.purpose.${purpose}.label`);
              const detail = t(`settings.purpose.${purpose}.detail`);
              const active = consents.data?.active[purpose] ?? false;
              const last = consents.data?.history.find((h) => h.purpose === purpose);
              const busy = change.isPending && change.variables?.purpose === purpose;
              return (
                <li key={purpose} className="flex items-start justify-between gap-4 py-3">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{label}</p>
                    <p className="text-xs text-muted-foreground">{detail}</p>
                    <p className="mt-0.5 text-[11px] text-muted-foreground">
                      {active
                        ? t("settings.granted", { date: formatDate(last?.granted_at ?? null, locale) })
                        : last?.withdrawn_at
                          ? t("settings.withdrawn", { date: formatDate(last.withdrawn_at, locale) })
                          : t("settings.notGranted")}
                    </p>
                  </div>
                  <Button
                    size="sm"
                    variant={active ? "outline" : "default"}
                    disabled={busy}
                    onClick={() => change.mutate({ purpose, grant: !active })}
                    aria-label={`${active ? t("settings.withdraw") : t("settings.grant")} ${label}`}
                  >
                    {busy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                    {active ? t("settings.withdraw") : t("settings.grant")}
                  </Button>
                </li>
              );
            })}
          </ul>
        )}
        {change.isError && (
          <p role="alert" className="mt-2 text-xs text-destructive">
            {apiErrorMessage(change.error, t("settings.consentUpdateFailed"))}
          </p>
        )}
      </Card>

      <Card className="p-6">
        <div className="mb-1 flex items-center gap-2">
          <Download className="h-4 w-4 text-primary" />
          <h2 className="text-base font-semibold">{t("settings.downloadTitle")}</h2>
        </div>
        <p className="text-xs text-muted-foreground">
          {t("settings.downloadBody")}
        </p>
        <Button className="mt-4" variant="outline" onClick={downloadExport} disabled={exporting}>
          {exporting ? <Loader2 className="h-4 w-4 animate-spin" /> : <Download className="h-4 w-4" />}
          {t("settings.downloadButton")}
        </Button>
        {exportError && (
          <p role="alert" className="mt-2 text-xs text-destructive">
            {exportError}
          </p>
        )}
      </Card>

      <Card className="border-destructive/40 p-6">
        <div className="mb-1 flex items-center gap-2">
          <Trash2 className="h-4 w-4 text-destructive" />
          <h2 className="text-base font-semibold">{t("settings.deleteTitle")}</h2>
        </div>
        <p className="text-xs text-muted-foreground">
          {t("settings.deleteBody")}
        </p>
        <label htmlFor="delete-confirm" className="mt-4 block text-xs font-medium">
          {t("settings.typeToConfirm", { phrase: CONFIRM_PHRASE })}
        </label>
        <div className="mt-1.5 flex flex-col gap-2 sm:flex-row">
          <Input
            id="delete-confirm"
            value={confirmText}
            onChange={(e) => setConfirmText(e.target.value)}
            autoComplete="off"
            placeholder={CONFIRM_PHRASE}
            className="sm:max-w-xs"
          />
          <Button
            variant="destructive"
            disabled={confirmText !== CONFIRM_PHRASE || deletion.isPending}
            onClick={() => deletion.mutate()}
          >
            {deletion.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <AlertTriangle className="h-4 w-4" />}
            {t("settings.deleteTitle")}
          </Button>
        </div>
        {deletion.isError && (
          <p role="alert" className="mt-2 text-xs text-destructive">
            {apiErrorMessage(deletion.error, t("settings.deleteFailed"))}
          </p>
        )}
        <p className="mt-4 text-[11px] text-muted-foreground">
          {t("settings.needHelp")} <a className="underline" href={`mailto:${LEGAL_CONTACT.supportEmail}`}>{LEGAL_CONTACT.supportEmail}</a>.
        </p>
      </Card>
    </div>
  );
}
