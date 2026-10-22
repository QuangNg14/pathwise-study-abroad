import type { AccessLevel } from "./entitlements";

export type PillarStage = "break_in" | "get_interviews" | "ace_interviews" | "grow";
export type PillarEntryStatus = "draft" | "in_review" | "verified" | "rejected";
export type PillarLinkKind = "track" | "company" | "resource";
export type EntryLevel = Exclude<AccessLevel, "anonymous">;

export interface PillarLink {
  kind: PillarLinkKind;
  ref: string;
  label: string;
}

export interface PillarSummary {
  slug: string;
  name: string;
  entry_count: number;
  verified_count: number;
  stages: Record<PillarStage, number>;
}

export interface PillarIndex {
  stages: PillarStage[];
  pillars: PillarSummary[];
}

export interface PillarEntry {
  id: string;
  stage: PillarStage;
  title: string;
  summary: string;
  status: PillarEntryStatus;
  verified: boolean;
  verified_at: string | null;
  min_level: EntryLevel;
  locked: boolean;
  required_level: EntryLevel | null;
  /** null when locked (anonymous teaser or below min_level). */
  body_md: string | null;
  links: PillarLink[];
  updated_at: string | null;
}

export interface PillarDetail {
  slug: string;
  name: string;
  can_edit: boolean;
  can_verify: boolean;
  stages: { stage: PillarStage; entries: PillarEntry[] }[];
}

export interface PillarEditorEntry {
  id: string;
  pillar_slug: string;
  stage: PillarStage;
  title: string;
  summary: string;
  body_md: string;
  min_level: EntryLevel;
  status: PillarEntryStatus;
  verified: boolean;
  sort_order: number;
  author_id: string | null;
  verifier_id: string | null;
  verified_at: string | null;
  review_note: string | null;
  seeded: boolean;
  links: PillarLink[];
  created_at: string | null;
  updated_at: string | null;
}

export interface PillarEntryInput {
  stage: PillarStage;
  title: string;
  summary: string;
  body_md: string;
  min_level: EntryLevel;
  sort_order?: number;
  links: PillarLink[];
}
