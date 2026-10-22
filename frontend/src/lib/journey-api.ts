import { apiClient } from "@/lib/api";

export type JourneyGoal = "job" | "undergrad" | "master" | "phd" | "ai_skills";
export type JourneyStage = "exploring" | "preparing" | "applying" | "submitted" | "deciding";
export type BudgetBand = "lt_10k" | "10k_25k" | "25k_50k" | "50k_plus" | "need_full_funding";
export type WaitlistPillar = "undergrad" | "master" | "phd" | "ai_work";
export type WaitlistRole = "student" | "parent";
export type CatalogLevel = "bachelor" | "master" | "phd";
export type CatalogCoverage = "full" | "tuition" | "stipend" | "partial";

// "job" stays in the type for stored profiles, but its pathway is not part of this repo.
export const JOURNEY_GOALS: JourneyGoal[] = ["undergrad", "master", "phd", "ai_skills"];
export const JOURNEY_STAGES: JourneyStage[] = ["exploring", "preparing", "applying", "submitted", "deciding"];
export const BUDGET_BANDS: BudgetBand[] = ["lt_10k", "10k_25k", "25k_50k", "50k_plus", "need_full_funding"];
export const WAITLIST_PILLARS: WaitlistPillar[] = ["undergrad", "master", "phd", "ai_work"];

/** Mirrors backend may_be_minor: only the year is known, so anyone who could be 17 is treated as a minor. */
export function mayBeMinor(birthYear: number, today = new Date()): boolean {
  return today.getFullYear() - birthYear <= 18;
}

export type Bilingual = { en: string; vi: string };

export interface JourneyProfile {
  birth_year: number | null;
  is_minor: boolean;
  goal?: JourneyGoal | null;
  stage?: JourneyStage | null;
  target_countries?: string[];
  intake_term?: string | null;
  fields?: string[];
  budget_band?: BudgetBand | null;
  completed_steps?: string[];
  has_calendar_token?: boolean;
}

export interface JourneyProfileState {
  profile: JourneyProfile | null;
  consent: boolean;
  minors_allowed: boolean;
}

export interface JourneyProfileInput {
  birth_year: number;
  consent?: boolean;
  goal?: JourneyGoal;
  stage?: JourneyStage | null;
  target_countries?: string[];
  intake_term?: string | null;
  fields?: string[];
  budget_band?: BudgetBand | null;
}

export interface PlanStep {
  key: string;
  title: Bilingual;
  href: string | null;
  done: boolean;
}

export interface PlanStage {
  key: string;
  title: Bilingual;
  steps: PlanStep[];
}

export interface CalendarItem {
  uid: string;
  date: string;
  kind: string;
  title: string;
  ref_kind: string;
  ref_id: string;
  url: string | null;
  source_url: string | null;
  verified_at: string | null;
  levels: string[];
}

export interface JourneyPlan {
  version: string;
  goal: JourneyGoal | null;
  stages: PlanStage[];
  completed_steps: string[];
  next_actions: PlanStep[];
  deadlines: CalendarItem[];
  deadlines_source: "shortlist" | "general" | null;
}

export interface Scholarship {
  id: string;
  slug: string;
  name: string;
  provider: string | null;
  countries: string[];
  levels: CatalogLevel[];
  fields: string[];
  coverage: CatalogCoverage | null;
  amount_text: string | null;
  eligibility_vn: string | null;
  deadline_rule: string | null;
  next_deadline: string | null;
  url: string | null;
  language: string | null;
  source_url: string | null;
  verified_at: string | null;
}

export interface ScholarshipFilters {
  country?: string;
  level?: CatalogLevel;
  field?: string;
  coverage?: CatalogCoverage;
  upcoming?: boolean;
}

export interface WaitlistInput {
  email: string;
  pillar: WaitlistPillar;
  role: WaitlistRole;
  is_adult_confirmed: boolean;
  locale?: "vi" | "en";
  source?: string;
  website?: string;
}

export const journeyKeys = {
  features: ["journey-features"] as const,
  profile: ["journey", "profile"] as const,
  plan: ["journey", "plan"] as const,
  scholarships: (filters: ScholarshipFilters) => ["catalog", "scholarships", filters] as const,
  calendar: ["catalog", "calendar"] as const,
};

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

/** Absolute .ics URL; calendar apps fetch it directly from the API. */
export function calendarFeedUrl(token?: string): string {
  const base = `${API_BASE.replace(/\/$/, "")}/catalog/calendar.ics`;
  return token ? `${base}?token=${encodeURIComponent(token)}` : base;
}

/** Backend detail string from a failed request (e.g. "minor_blocked"), if any. */
export function journeyErrorDetail(err: unknown): string | null {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" ? detail : null;
}

export const journeyApi = {
  profile: (): Promise<JourneyProfileState> => apiClient.get("/journey/profile").then((r) => r.data),
  saveProfile: (body: JourneyProfileInput): Promise<JourneyProfileState> =>
    apiClient.put("/journey/profile", body).then((r) => r.data),
  plan: (): Promise<JourneyPlan> => apiClient.get("/journey/plan").then((r) => r.data),
  setStep: (key: string, done: boolean): Promise<{ completed_steps: string[] }> =>
    apiClient.post(`/journey/plan/steps/${encodeURIComponent(key)}`, { done }).then((r) => r.data),
  calendarToken: (): Promise<{ token: string; path: string }> =>
    apiClient.post("/journey/calendar-token").then((r) => r.data),
  joinWaitlist: (body: WaitlistInput): Promise<{ status: string }> =>
    apiClient.post("/journey/waitlist", body).then((r) => r.data),
};

export const catalogApi = {
  scholarships: (filters: ScholarshipFilters): Promise<{ items: Scholarship[] }> =>
    apiClient
      .get("/catalog/scholarships", {
        params: { ...filters, upcoming: filters.upcoming || undefined, limit: 100 },
      })
      .then((r) => r.data),
  calendar: (): Promise<{ items: CalendarItem[] }> =>
    apiClient.get("/catalog/calendar").then((r) => r.data),
};
