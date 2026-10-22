import type { Metadata } from "next";
import type { ComponentProps } from "react";
import { headers } from "next/headers";
import { Be_Vietnam_Pro, Bricolage_Grotesque, Geist, Geist_Mono } from "next/font/google";
import { ClerkProvider } from "@clerk/nextjs";
import { Providers } from "./providers";
import { getDictionary, getLocale } from "@/lib/i18n-server";
import { SITE_NAME, SITE_URL, isIndexable } from "@/lib/site";
import "./globals.css";
import "highlight.js/styles/atom-one-dark.css";
import "katex/dist/katex.min.css";

const geistSans = Geist({
  variable: "--font-geist-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

// Marketing surfaces only (landing, pricing); both families ship full Vietnamese diacritics.
const displayFont = Bricolage_Grotesque({
  variable: "--font-bricolage",
  subsets: ["latin", "vietnamese"],
  display: "swap",
});

const bodyFont = Be_Vietnam_Pro({
  variable: "--font-be-vietnam",
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
  display: "swap",
});

// Clerk interpolates its dashboard application name (still the old "HireReady") into these.
const CLERK_BRAND = "Pathwise Prep";
const CLERK_TO_CONTINUE = `to continue to ${CLERK_BRAND}`;
const CLERK_LOCALIZATION: ComponentProps<typeof ClerkProvider>["localization"] = {
  signIn: {
    start: { title: `Sign in to ${CLERK_BRAND}`, titleCombined: `Continue to ${CLERK_BRAND}` },
    emailCode: { subtitle: CLERK_TO_CONTINUE },
    emailCodeMfa: { subtitle: CLERK_TO_CONTINUE },
    emailLink: { subtitle: CLERK_TO_CONTINUE },
    emailLinkMfa: { subtitle: CLERK_TO_CONTINUE },
    phoneCode: { subtitle: CLERK_TO_CONTINUE },
  },
  signUp: { emailLink: { subtitle: CLERK_TO_CONTINUE } },
};

export async function generateMetadata(): Promise<Metadata> {
  const indexable = isIndexable((await headers()).get("host"));
  const { t, locale } = await getDictionary();
  const title = t("site.title");
  const description = t("site.description");
  return {
    metadataBase: new URL(SITE_URL),
    title,
    description,
    applicationName: SITE_NAME,
    openGraph: {
      type: "website",
      siteName: SITE_NAME,
      title,
      description,
      locale: locale === "vi" ? "vi_VN" : "en_US",
      alternateLocale: [locale === "vi" ? "en_US" : "vi_VN"],
    },
    twitter: {
      card: "summary_large_image",
      title,
      description,
    },
    robots: indexable ? undefined : { index: false, follow: false },
  };
}

export default async function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  const locale = await getLocale();
  return (
    <html
      lang={locale}
      className={`${geistSans.variable} ${geistMono.variable} ${displayFont.variable} ${bodyFont.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col bg-background text-foreground">
        <ClerkProvider localization={CLERK_LOCALIZATION}>
          <Providers initialLocale={locale}>{children}</Providers>
        </ClerkProvider>
      </body>
    </html>
  );
}
