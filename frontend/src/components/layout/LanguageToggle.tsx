"use client";

import { useI18n, type Locale } from "@/lib/i18n";
import { Globe } from "lucide-react";

export function LanguageToggle({ compact = false }: { compact?: boolean }) {
  const { locale, setLocale, t } = useI18n();
  return (
    <div className="flex shrink-0 items-center gap-1 rounded-md border bg-card px-1 py-1 text-xs" role="group" aria-label={t("lang.label")}>
      {!compact && <Globe className="text-muted-foreground h-3 w-3" />}
      {(["en", "vi"] as Locale[]).map((l) => (
        <button
          key={l}
          type="button"
          aria-pressed={locale === l}
          title={t(l === "en" ? "lang.en" : "lang.vi")}
          onClick={() => setLocale(l)}
          className={`rounded px-1.5 py-0.5 transition-colors ${
            locale === l ? "bg-primary text-primary-foreground font-medium" : "text-muted-foreground hover:text-foreground"
          }`}
        >
          {l.toUpperCase()}
        </button>
      ))}
    </div>
  );
}
