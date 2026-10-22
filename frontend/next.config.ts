import type { NextConfig } from "next";
import { buildCsp } from "./src/lib/csp";
import { withSentryConfig } from "@sentry/nextjs/config";

// Vercel builds must target a real API; a missing value silently falls back to localhost.
const apiUrl = process.env.NEXT_PUBLIC_API_URL;
if (process.env.VERCEL && !apiUrl) {
  throw new Error("NEXT_PUBLIC_API_URL must be set for Vercel builds");
}
if (process.env.VERCEL_ENV === "production" && apiUrl && /localhost|127\.0\.0\.1/.test(apiUrl)) {
  throw new Error("NEXT_PUBLIC_API_URL must not point at localhost in production");
}

const nextConfig: NextConfig = {
  // Hide the floating Next.js dev-tools badge in the bottom-left of the viewport
  // because it visually collides with our sidebar user footer.
  devIndicators: false,

  async redirects() {
    // Pathwise sections that are not part of this repository land on the study-abroad home.
    const removed = [
      "/linkedin", "/offers", "/projects", "/resources", "/mentors", "/pricing", "/billing",
      "/explore", "/editor", "/library", "/questions", "/companies", "/jobs", "/networking",
      "/applications", "/solutions", "/interview-questions",
    ];
    return [
      { source: "/refund", destination: "/terms", permanent: false },
      { source: "/practice/tailored", destination: "/practice", permanent: false },
      ...["/about", "/trust", "/contact-sales"].map((source) => ({ source, destination: "/study-abroad", permanent: false })),
      ...removed.flatMap((source) => [
        { source, destination: "/journey", permanent: false },
        { source: `${source}/:path*`, destination: "/journey", permanent: false },
      ]),
    ];
  },

  // Standalone output for production (Vercel + Docker)
  output: "standalone",

  // Allow images from Clerk and Cloudflare R2
  images: {
    remotePatterns: [
      { protocol: "https", hostname: "img.clerk.com" },
      { protocol: "https", hostname: "*.clerk.accounts.dev" },
      { protocol: "https", hostname: "*.r2.cloudflarestorage.com" },
    ],
  },

  // Security headers added at the Next.js level (Vercel also adds via vercel.json)
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
          { key: "Content-Security-Policy-Report-Only", value: buildCsp(apiUrl) },
        ],
      },
    ];
  },
};

// Source maps upload only when the Sentry build token is present; otherwise the build is unchanged.
export default process.env.SENTRY_AUTH_TOKEN
  ? withSentryConfig(nextConfig, {
      org: process.env.SENTRY_ORG,
      project: process.env.SENTRY_PROJECT,
      authToken: process.env.SENTRY_AUTH_TOKEN,
      silent: !process.env.CI,
      widenClientFileUpload: true,
      sourcemaps: { deleteSourcemapsAfterUpload: true },
    })
  : nextConfig;
