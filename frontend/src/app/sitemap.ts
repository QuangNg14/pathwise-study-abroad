import type { MetadataRoute } from "next";
import { SITEMAP_PATHS, SITE_URL } from "@/lib/site";

export const revalidate = 86400;

export default function sitemap(): MetadataRoute.Sitemap {
  return SITEMAP_PATHS.map((path) => ({
    url: `${SITE_URL}${path}`,
    changeFrequency: "monthly",
    priority: path === "/study-abroad" ? 1 : 0.5,
  }));
}
