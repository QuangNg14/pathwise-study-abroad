import type { PillarStage } from "@/types/pillar";

export const PILLAR_SLUGS = [
  "software-engineering",
  "data",
  "product-management",
  "graphic-design",
  "marketing",
  "consulting",
  "finance-ib",
] as const;

export type PillarSlug = (typeof PILLAR_SLUGS)[number];

export const PILLAR_STAGES: PillarStage[] = ["break_in", "get_interviews", "ace_interviews", "grow"];

export function isPillarSlug(value: unknown): value is PillarSlug {
  return typeof value === "string" && (PILLAR_SLUGS as readonly string[]).includes(value);
}

const ROLE_PILLARS: [RegExp, PillarSlug][] = [
  [/\bdesign/i, "graphic-design"],
  [/\b(data|machine learning|ml|analytics?|analyst)\b/i, "data"],
  [/\b(product|program) (manager|management)\b/i, "product-management"],
  [/\b(investment|banking|equity|trading|finance|quant)/i, "finance-ib"],
  [/\b(consult|strategy)/i, "consulting"],
  [/\b(marketing|growth|brand)/i, "marketing"],
  [/\b(software|engineer|developer|devops|sre)\b/i, "software-engineering"],
];

const FIELD_PILLARS: Record<string, PillarSlug> = {
  "Software & Data": "software-engineering",
  "Product & Design": "product-management",
  Finance: "finance-ib",
  Consulting: "consulting",
  Marketing: "marketing",
};

/** Best pillar for an onboarding answer: the first target role that maps wins, then the field. */
export function defaultPillarFor(field: string | null | undefined, roles: string[] = []): PillarSlug | null {
  for (const role of roles) {
    const hit = ROLE_PILLARS.find(([pattern]) => pattern.test(role));
    if (hit) return hit[1];
  }
  return (field && FIELD_PILLARS[field]) || null;
}

/** Pillars the caller can edit, from role grants (admin and content_moderator edit every pillar). */
export function editablePillars(roles: { role: string; scope: string }[]): PillarSlug[] {
  if (roles.some((r) => r.role === "admin" || r.role === "content_moderator")) return [...PILLAR_SLUGS];
  const scopes = roles.filter((r) => r.role === "pillar_expert").map((r) => r.scope);
  if (scopes.includes("")) return [...PILLAR_SLUGS];
  return PILLAR_SLUGS.filter((slug) => scopes.includes(slug));
}

/** Verification is reserved for pillar experts (unscoped or scoped to the slug) and admins. */
export function canVerifyPillar(roles: { role: string; scope: string }[], slug: string): boolean {
  return roles.some(
    (r) => r.role === "admin" || (r.role === "pillar_expert" && (r.scope === "" || r.scope === slug))
  );
}
