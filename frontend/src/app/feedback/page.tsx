import Link from "next/link";
import type { Metadata } from "next";
import { BrandLogo } from "@/components/brand/BrandMark";
import { LanguageToggle } from "@/components/layout/LanguageToggle";
import { BackToDashboard } from "@/components/layout/BackToDashboard";
import { FeedbackForm } from "@/components/feedback/FeedbackForm";
import { getDictionary } from "@/lib/i18n-server";

export async function generateMetadata(): Promise<Metadata> {
  const { t } = await getDictionary();
  return { title: `${t("feedback.metaTitle")} | Pathwise Prep` };
}

/** Only same-origin paths are accepted so the field can't carry arbitrary URLs. */
function safePagePath(value: string | string[] | undefined): string | undefined {
  const page = Array.isArray(value) ? value[0] : value;
  if (!page || page.length > 500 || !page.startsWith("/") || page.startsWith("//")) return undefined;
  return page;
}

export default async function FeedbackPage({
  searchParams,
}: {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const [{ t }, params] = await Promise.all([getDictionary(), searchParams]);
  const pagePath = safePagePath(params.page);

  return (
    <div className="min-h-screen bg-background">
      <header className="border-b border-border/40">
        <div className="mx-auto flex h-14 max-w-3xl items-center justify-between px-4 sm:px-6">
          <Link href="/" aria-label="Pathwise Prep">
            <BrandLogo />
          </Link>
          <LanguageToggle />
        </div>
      </header>

      <main className="mx-auto max-w-2xl px-4 py-10 sm:px-6 sm:py-14">
        <BackToDashboard publicPage className="mb-6" />
        <p className="mb-3 text-[11px] font-semibold uppercase tracking-wider text-pathwise-teal">{t("feedback.eyebrow")}</p>
        <h1 className="mb-2 text-2xl font-black tracking-tight sm:text-3xl">{t("feedback.title")}</h1>
        <p className="mb-8 text-sm leading-relaxed text-muted-foreground">{t("feedback.subtitle")}</p>
        <FeedbackForm pagePath={pagePath} />
      </main>
    </div>
  );
}
