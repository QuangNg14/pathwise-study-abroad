import Link from "next/link";
import type { Metadata } from "next";
import { ExternalLink } from "lucide-react";
import { publicPageMetadata } from "@/components/seo/metadata";
import { StudyAbroadShell } from "@/components/journey/StudyAbroadShell";
import { ScholarshipsBrowser } from "@/components/journey/ScholarshipsBrowser";
import { fetchPublicCatalog } from "@/components/journey/catalog-server";
import type { CalendarItem, Scholarship } from "@/lib/journey-api";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return publicPageMetadata({
    title: t("journey.sch.metaTitle"),
    description: t("journey.sch.metaDescription"),
    path: "/scholarships",
    keywords: ["học bổng", "học bổng du học", "scholarships", "Chevening", "Fulbright", "MEXT", "GKS", "DAAD"],
  });
}

export default async function ScholarshipsPage() {
  const [{ t }, scholarships, calendar] = await Promise.all([
    getDictionary(),
    fetchPublicCatalog<{ items: Scholarship[] }>("/catalog/scholarships?limit=100"),
    fetchPublicCatalog<{ items: CalendarItem[] }>("/catalog/calendar"),
  ]);

  return (
    <StudyAbroadShell
      crumbs={[
        { name: "Pathwise Prep", path: "/" },
        { name: t("journey.landing.crumb"), path: "/study-abroad" },
        { name: t("journey.sch.title"), path: "/scholarships" },
      ]}
    >
      <div className="space-y-8">
        <header className="max-w-3xl space-y-3">
          <h1 className="font-display text-3xl font-bold tracking-tight md:text-4xl">{t("journey.sch.title")}</h1>
          <p className="text-sm text-muted-foreground">{t("journey.sch.subtitle")}</p>
          <Link href="/journey" className="text-sm font-medium text-primary hover:underline">
            {t("journey.sch.myJourney")}
          </Link>
        </header>
        <ScholarshipsBrowser
          initialScholarships={scholarships?.items ?? null}
          initialCalendar={calendar?.items ?? null}
        />
        <aside className="space-y-1 border-t pt-6 text-sm">
          <h2 className="font-semibold">{t("journey.sch.more")}</h2>
          <a
            href="https://phd-hub.com/"
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 text-primary hover:underline"
          >
            {t("journey.community.phdhub")}
            <ExternalLink className="h-3 w-3" aria-hidden="true" />
          </a>
          <p className="text-xs text-muted-foreground">{t("journey.community.attribution")}</p>
        </aside>
      </div>
    </StudyAbroadShell>
  );
}
