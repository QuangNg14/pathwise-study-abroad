"use client";

import { useSyncExternalStore } from "react";
import Link from "next/link";
import { Cookie } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useI18n } from "@/lib/i18n";
import { clearConsent, hasConsentChoice, onConsentChange, setConsent } from "@/lib/consent";

const subscribe = (cb: () => void) => onConsentChange(() => cb());
// The server cannot read localStorage; rendering as "decided" there avoids a banner flash
// and a hydration mismatch for visitors who already chose.
const serverSnapshot = () => true;

/** Bottom banner asking for optional analytics cookies; hidden once a choice is stored. */
export function CookieConsentBanner() {
  const { t } = useI18n();
  const decided = useSyncExternalStore(subscribe, hasConsentChoice, serverSnapshot);
  if (decided) return null;

  return (
    <div
      role="region"
      aria-label={t("cookies.bannerLabel")}
      className="fixed inset-x-0 bottom-0 z-50 border-t bg-background/95 shadow-lg backdrop-blur supports-[backdrop-filter]:bg-background/80"
    >
      <div className="mx-auto flex max-w-5xl flex-col gap-3 px-4 py-3 sm:flex-row sm:items-center sm:gap-6">
        <p className="flex flex-1 items-start gap-2 text-sm text-muted-foreground">
          <Cookie className="mt-0.5 h-4 w-4 shrink-0 text-primary" aria-hidden />
          <span>
            {t("cookies.bannerText")}{" "}
            <Link href="/privacy#cookies" className="underline hover:text-foreground">
              {t("cookies.learnMore")}
            </Link>
          </span>
        </p>
        <div className="flex shrink-0 gap-2">
          <Button variant="outline" size="sm" onClick={() => setConsent({ analytics: false })}>
            {t("cookies.essentialOnly")}
          </Button>
          <Button size="sm" onClick={() => setConsent({ analytics: true })}>
            {t("cookies.allowAnalytics")}
          </Button>
        </div>
      </div>
    </div>
  );
}

/** Clears the stored choice so the banner asks again. */
export function CookieSettingsButton({ className }: { className?: string }) {
  const { t } = useI18n();
  return (
    <Button variant="outline" size="sm" className={className} onClick={() => clearConsent()}>
      {t("cookies.changeChoice")}
    </Button>
  );
}
