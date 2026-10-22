import Link from "next/link";
import type { ReactNode } from "react";
import { BrandLogo } from "@/components/brand/BrandMark";
import { LEGAL_CONTACT } from "@/components/legal/LegalPage";
import { JsonLd } from "@/components/seo/JsonLd";
import { getDictionary } from "@/lib/i18n-server";
import { breadcrumbLd, type Crumb } from "@/lib/structured-data";
import { SITE_NAME, SITE_URL } from "@/lib/site";

/** Public, indexable chrome for the study-abroad pages, rendered in the visitor's language. */
export async function StudyAbroadShell({ crumbs, children }: { crumbs: Crumb[]; children: ReactNode }) {
  const { t, locale } = await getDictionary();
  const nav = [
    { href: "/study-abroad", label: t("group.studyAbroad") },
    { href: "/scholarships", label: t("nav.scholarships") },
    { href: "/journey", label: t("nav.journey") },
  ];
  return (
    <div className="min-h-screen bg-background font-body" lang={locale}>
      <JsonLd data={breadcrumbLd(SITE_URL, crumbs)} />
      <header className="border-b border-border/60 bg-card/60">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-6 py-3">
          <Link href="/" aria-label={t("journey.nav.home", { site: SITE_NAME })}>
            <BrandLogo size={28} />
          </Link>
          <nav aria-label={t("journey.nav.main")} className="flex flex-wrap items-center gap-4 text-sm text-muted-foreground">
            {nav.map((item) => (
              <Link key={item.href} href={item.href} className="hover:text-foreground">
                {item.label}
              </Link>
            ))}
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-10">
        <nav aria-label={t("journey.nav.breadcrumb")} className="mb-6 text-xs text-muted-foreground">
          <ol className="flex flex-wrap items-center gap-1">
            {crumbs.map((c, i) => (
              <li key={c.path} className="flex items-center gap-1">
                {i > 0 && <span aria-hidden="true">/</span>}
                {i === crumbs.length - 1 ? (
                  <span aria-current="page">{c.name}</span>
                ) : (
                  <Link href={c.path} className="hover:text-foreground">
                    {c.name}
                  </Link>
                )}
              </li>
            ))}
          </ol>
        </nav>
        {children}
      </main>
      <footer className="border-t border-border/60 bg-card/40">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-3 px-6 py-6 text-xs text-muted-foreground">
          <p>
            © {new Date().getFullYear()} {SITE_NAME}.{" "}
            <a href={`mailto:${LEGAL_CONTACT.supportEmail}`} className="hover:text-foreground">
              {LEGAL_CONTACT.supportEmail}
            </a>
          </p>
          <div className="flex gap-4">
            <Link href="/about" className="hover:text-foreground">
              {t("journey.footer.about")}
            </Link>
            <Link href="/privacy" className="hover:text-foreground">
              {t("journey.landing.privacyLink")}
            </Link>
            <Link href="/terms" className="hover:text-foreground">
              {t("journey.footer.terms")}
            </Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
