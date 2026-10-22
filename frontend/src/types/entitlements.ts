export type AccessLevel =
  | "anonymous"
  | "free"
  | "contributor"
  | "insider"
  | "expert"
  | "legend"
  | "pro"
  | "max";

export type GatedContent =
  | "resumes"
  | "interview_questions"
  | "oa_problems"
  | "structured_question_details";

/** Level progress from the points ledger. */
export interface EntitlementPoints {
  balance: number;
  lifetime: number;
  level: number;
  level_name: string;
  next_level_name: string | null;
  points_to_next: number | null;
  unlock_cost: number;
}

/** null means unlimited. */
export type ContentLimits = Record<GatedContent, number | null>;

export interface Entitlements {
  level: AccessLevel;
  tier: string | null;
  roles: { role: string; scope: string }[];
  bypass_limits: boolean;
  has_contributed: boolean;
  can_upgrade_via_contribution: boolean;
  points: EntitlementPoints;
  limits: ContentLimits;
  limit_units: Record<GatedContent, "total" | "per_company" | "per_day">;
  ladder: Record<AccessLevel, ContentLimits>;
}

/** 403 body returned when an item sits beyond the caller's limit. */
export interface UpgradeRequired {
  detail: "upgrade_required";
  required_level: AccessLevel;
  content_type: GatedContent;
  limit: number | null;
}
