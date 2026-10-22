/**
 * schema.org JSON-LD builders for the public pages. Pure functions (no runtime imports) so
 * the unit test can load this file directly. Only mark up content that is visible on the page.
 */

export type JsonLdObject = { "@context"?: string; "@type": string; [key: string]: unknown };

export interface Crumb {
  name: string;
  path: string;
}

export interface FaqEntry {
  question: string;
  answer: string;
}

const CONTEXT = "https://schema.org";

function absolute(origin: string, path: string): string {
  return path === "/" ? origin : `${origin}${path}`;
}

export function organizationLd(origin: string, name: string, email: string): JsonLdObject {
  return {
    "@context": CONTEXT,
    "@type": "Organization",
    "@id": `${origin}/#organization`,
    name,
    url: origin,
    logo: `${origin}/icon.svg`,
    email,
    contactPoint: { "@type": "ContactPoint", contactType: "customer support", email, availableLanguage: ["English", "Vietnamese"] },
  };
}

export function websiteLd(origin: string, name: string, searchPath?: string): JsonLdObject {
  return {
    "@context": CONTEXT,
    "@type": "WebSite",
    "@id": `${origin}/#website`,
    name,
    url: origin,
    inLanguage: ["en", "vi"],
    publisher: { "@id": `${origin}/#organization` },
    ...(searchPath
      ? {
          potentialAction: {
            "@type": "SearchAction",
            target: { "@type": "EntryPoint", urlTemplate: `${origin}${searchPath}{search_term_string}` },
            "query-input": "required name=search_term_string",
          },
        }
      : {}),
  };
}

export function webApplicationLd(origin: string, name: string, description: string, beta: boolean): JsonLdObject {
  return {
    "@context": CONTEXT,
    "@type": "WebApplication",
    name,
    url: origin,
    description,
    applicationCategory: "EducationalApplication",
    operatingSystem: "Web",
    inLanguage: ["en", "vi"],
    offers: {
      "@type": "Offer",
      price: "0",
      priceCurrency: "USD",
      description: beta ? "Free during the beta" : "Free plan",
    },
    publisher: { "@id": `${origin}/#organization` },
  };
}

export function breadcrumbLd(origin: string, crumbs: Crumb[]): JsonLdObject {
  return {
    "@context": CONTEXT,
    "@type": "BreadcrumbList",
    itemListElement: crumbs.map((c, i) => ({
      "@type": "ListItem",
      position: i + 1,
      name: c.name,
      item: absolute(origin, c.path),
    })),
  };
}

export function faqPageLd(faqs: FaqEntry[]): JsonLdObject {
  return {
    "@context": CONTEXT,
    "@type": "FAQPage",
    mainEntity: faqs.map((f) => ({
      "@type": "Question",
      name: f.question,
      acceptedAnswer: { "@type": "Answer", text: f.answer },
    })),
  };
}

export function itemListLd(origin: string, name: string, items: Crumb[]): JsonLdObject {
  return {
    "@context": CONTEXT,
    "@type": "ItemList",
    name,
    numberOfItems: items.length,
    itemListElement: items.map((item, i) => ({
      "@type": "ListItem",
      position: i + 1,
      name: item.name,
      url: absolute(origin, item.path),
    })),
  };
}

/** Script-safe JSON: "<" is escaped so content can never close the script element. */
export function serializeJsonLd(data: JsonLdObject | JsonLdObject[]): string {
  return JSON.stringify(data).replace(/</g, "\\u003c");
}
