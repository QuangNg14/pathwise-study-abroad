import type { MetadataRoute } from "next";
import { headers } from "next/headers";
import { PROTECTED_PREFIXES } from "@/lib/route-access";
import { AI_CRAWLERS, SITE_URL, isIndexable } from "@/lib/site";

export default async function robots(): Promise<MetadataRoute.Robots> {
  if (!isIndexable((await headers()).get("host"))) {
    return { rules: { userAgent: "*", disallow: "/" } };
  }
  const access = { allow: "/", disallow: [...PROTECTED_PREFIXES, "/sign-in", "/sign-up"] };
  return {
    rules: [
      { userAgent: "*", ...access },
      { userAgent: [...AI_CRAWLERS], ...access },
    ],
    sitemap: `${SITE_URL}/sitemap.xml`,
    host: SITE_URL,
  };
}
