import Link from "next/link";
import { Fragment, type ReactNode } from "react";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import type { Locale } from "@/lib/i18n-config";
import { translate, type TranslateKey, type TranslateVars } from "@/lib/i18n-dict";

// Single place to update once the operating entity and mailboxes are confirmed.
export const LEGAL_CONTACT = {
  entity: "Pathwise Prep",
  privacyEmail: "privacy@pathwiseprep.com",
  supportEmail: "support@pathwiseprep.com",
};

export interface LegalSection {
  heading: string;
  /** Anchor for deep links such as /privacy#cookies. */
  id?: string;
  body: ReactNode;
}

/**
 * Replaces `{name}` placeholders in a translated string with nodes, so links, emails and code
 * keep the same markup in every language.
 */
export function fillNodes(template: string, nodes: Record<string, ReactNode>): ReactNode[] {
  return template.split(/\{(\w+)\}/).map((part, i) => (i % 2 ? <Fragment key={i}>{nodes[part]}</Fragment> : part));
}

/**
 * Server pages pass the request locale because this module is also imported by client
 * components (for LEGAL_CONTACT), so it cannot read the cookie through i18n-server.
 */
export function LegalPage({
  locale,
  title,
  updated,
  sections,
}: {
  locale: Locale;
  title: string;
  /** ISO date (YYYY-MM-DD) of the last change. */
  updated: string;
  sections: LegalSection[];
}) {
  const t = (key: TranslateKey, vars?: TranslateVars) => translate(locale, key, vars);
  const updatedLabel = new Date(updated).toLocaleDateString(locale === "vi" ? "vi-VN" : "en-US", {
    year: "numeric",
    month: "long",
    day: "numeric",
    timeZone: "UTC",
  });
  return (
    <main className="min-h-screen bg-background">
      <div className="mx-auto max-w-3xl px-6 py-12">
        <BackToDashboard publicPage className="text-xs" />
        <h1 className="mt-4 text-3xl font-bold tracking-tight">{title}</h1>
        <p className="mt-2 text-xs text-muted-foreground">{t("legal.lastUpdated", { date: updatedLabel })}</p>
        <p
          role="note"
          className="mt-6 rounded-md border border-amber-500/30 bg-amber-500/5 px-4 py-3 text-xs text-muted-foreground"
        >
          {t("legal.draftNote")}
        </p>
        <div className="mt-8 space-y-8">
          {sections.map((s) => (
            <section key={s.heading} id={s.id} className="scroll-mt-6">
              <h2 className="text-lg font-semibold">{s.heading}</h2>
              <div className="mt-2 space-y-3 text-sm leading-relaxed text-muted-foreground">{s.body}</div>
            </section>
          ))}
        </div>
        <nav aria-label={t("legal.navLabel")} className="mt-12 flex flex-wrap gap-4 border-t pt-6 text-xs text-muted-foreground">
          <Link href="/privacy" className="hover:text-foreground">{t("legal.nav.privacy")}</Link>
          <Link href="/terms" className="hover:text-foreground">{t("legal.nav.terms")}</Link>
          <Link href="/refund" className="hover:text-foreground">{t("legal.nav.refund")}</Link>
          <Link href="/account/delete" className="hover:text-foreground">{t("legal.nav.delete")}</Link>
          <a href={`mailto:${LEGAL_CONTACT.supportEmail}`} className="hover:text-foreground">
            {t("legal.nav.support", { email: LEGAL_CONTACT.supportEmail })}
          </a>
        </nav>
      </div>
    </main>
  );
}
