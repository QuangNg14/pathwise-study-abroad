import type { Metadata } from "next";
import type { Locale } from "@/lib/i18n-config";
import { SITE_NAME } from "@/lib/site";

/** Title/description/canonical/OG/Twitter for a public page; robots is inherited from the root layout. */
export function publicPageMetadata({
  title,
  description,
  path,
  keywords,
  locale = "en",
}: {
  title: string;
  description: string;
  path: string;
  keywords?: string[];
  locale?: Locale;
}): Metadata {
  return {
    title,
    description,
    keywords,
    alternates: { canonical: path },
    openGraph: { type: "website", siteName: SITE_NAME, url: path, title, description, locale: locale === "vi" ? "vi_VN" : "en_US" },
    twitter: { card: "summary_large_image", title, description },
  };
}
