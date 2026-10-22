import Link from "next/link";
import type { Metadata } from "next";
import { ExternalLink } from "lucide-react";
import { LEGAL_CONTACT } from "@/components/legal/LegalPage";
import { publicPageMetadata } from "@/components/seo/metadata";
import { StudyAbroadShell } from "@/components/journey/StudyAbroadShell";
import { WaitlistForm } from "@/components/journey/WaitlistForm";
import { WAITLIST_PILLARS, type WaitlistPillar } from "@/lib/journey-api";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return publicPageMetadata({
    title: t("journey.landing.metaTitle"),
    description: t("journey.landing.metaDescription"),
    path: "/study-abroad",
    keywords: ["du học", "học bổng", "thạc sĩ", "tiến sĩ", "study abroad", "scholarships", "Vietnam"],
  });
}

function isPillar(value: unknown): value is WaitlistPillar {
  return typeof value === "string" && (WAITLIST_PILLARS as string[]).includes(value);
}

export default async function StudyAbroadPage({
  searchParams,
}: {
  searchParams: Promise<{ pillar?: string | string[] }>;
}) {
  const { t } = await getDictionary();
  const requested = (await searchParams).pillar;
  const initialPillar = isPillar(requested) ? requested : "master";

  return (
    <StudyAbroadShell
      crumbs={[
        { name: "Pathwise Prep", path: "/" },
        { name: t("journey.landing.crumb"), path: "/study-abroad" },
      ]}
    >
      <article className="space-y-12">
        <header className="max-w-3xl space-y-4">
          <p className="text-xs font-semibold uppercase tracking-widest text-primary">{t("journey.landing.kicker")}</p>
          <h1 className="font-display text-3xl font-bold tracking-tight md:text-4xl">{t("journey.landing.title")}</h1>
          <p className="text-base text-muted-foreground">{t("journey.landing.subtitle")}</p>
          <div className="flex flex-wrap gap-3">
            <a
              href="#waitlist"
              className="rounded-full bg-pathwise-teal px-5 py-2 text-sm font-semibold text-white hover:opacity-90"
            >
              {t("journey.wl.formTitle")}
            </a>
            <Link href="/scholarships" className="rounded-full border px-5 py-2 text-sm font-medium hover:bg-muted">
              {t("journey.landing.scholarshipsCta")}
            </Link>
          </div>
        </header>

        <section aria-labelledby="pillars-heading" className="space-y-4">
          <h2 id="pillars-heading" className="font-display text-xl font-bold">
            {t("journey.landing.pillarsTitle")}
          </h2>
          <ul className="grid gap-4 sm:grid-cols-2">
            {WAITLIST_PILLARS.map((pillar) => (
              <li key={pillar} className="flex flex-col gap-2 rounded-2xl border bg-card p-5">
                <h3 className="text-base font-semibold">{t(`journey.pillar.${pillar}.title`)}</h3>
                <p className="text-sm text-muted-foreground">{t(`journey.pillar.${pillar}.body`)}</p>
                <Link
                  href={`/study-abroad?pillar=${pillar}#waitlist`}
                  className="mt-auto text-sm font-medium text-primary hover:underline"
                >
                  {t("journey.landing.join")}
                </Link>
              </li>
            ))}
          </ul>
          <p className="text-xs text-muted-foreground">{t("journey.landing.noGuarantee")}</p>
        </section>

        <section id="waitlist" aria-labelledby="waitlist-heading" className="grid gap-8 md:grid-cols-2">
          <div className="space-y-4 rounded-2xl border bg-card p-6">
            <h2 id="waitlist-heading" className="font-display text-xl font-bold">
              {t("journey.wl.formTitle")}
            </h2>
            <p className="text-sm text-muted-foreground">{t("journey.landing.adultsOnly")}</p>
            <WaitlistForm key={initialPillar} initialPillar={initialPillar} />
          </div>
          <aside aria-labelledby="privacy-heading" className="space-y-3 text-sm">
            <h2 id="privacy-heading" className="text-base font-semibold">
              {t("journey.landing.privacyTitle")}
            </h2>
            <p className="leading-relaxed text-muted-foreground">
              {t("journey.landing.privacy", { email: LEGAL_CONTACT.privacyEmail })}
            </p>
            <Link href="/privacy" className="font-medium text-primary hover:underline">
              {t("journey.landing.privacyLink")}
            </Link>
            <div className="space-y-2 border-t pt-4">
              <h2 className="text-base font-semibold">{t("journey.community.title")}</h2>
              <a
                href="https://phd-hub.com/"
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-1 font-medium text-primary hover:underline"
              >
                {t("journey.community.phdhub")}
                <ExternalLink className="h-3 w-3" aria-hidden="true" />
              </a>
              <p className="text-xs text-muted-foreground">{t("journey.community.attribution")}</p>
            </div>
          </aside>
        </section>
      </article>
    </StudyAbroadShell>
  );
}
