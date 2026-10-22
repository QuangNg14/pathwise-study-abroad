import { apiClient } from "@/lib/api";

export type MinorStatus = "adult" | "minor_blocked" | "minor_linked" | "unknown";
export type BlockReason =
  | "birth_year_required"
  | "minor_blocked"
  | "adults_only"
  | "journey_consent_required";

export const ACTIVITY_CATEGORIES = [
  "academic",
  "art",
  "athletics_club",
  "athletics_jv_varsity",
  "career_oriented",
  "community_service",
  "computer_technology",
  "cultural",
  "dance",
  "debate_speech",
  "environmental",
  "family_responsibilities",
  "foreign_exchange",
  "foreign_language",
  "internship",
  "journalism_publication",
  "junior_rotc",
  "lgbt",
  "music_instrumental",
  "music_vocal",
  "religious",
  "research",
  "robotics",
  "school_spirit",
  "science_math",
  "social_justice",
  "student_govt_politics",
  "theater_drama",
  "work_paid",
  "other",
] as const;
export type ActivityCategory = (typeof ACTIVITY_CATEGORIES)[number];

/** Common App grade levels; 13 is post-graduate. */
export const GRADE_LEVELS = [9, 10, 11, 12, 13] as const;
export const HONOR_LEVELS = ["school", "provincial", "national", "international"] as const;
export type HonorLevel = (typeof HONOR_LEVELS)[number];

export const LIMITS = {
  activities: 10,
  honors: 5,
  role: 50,
  org: 100,
  desc: 150,
  impact: 200,
  honorTitle: 100,
  hoursWeek: 168,
  weeksYear: 52,
} as const;

/** Characters as the backend counts them (NFC code points). */
export function charCount(value: string): number {
  return [...value.normalize("NFC")].length;
}

export interface AdmissionsStatus {
  minor_status: MinorStatus;
  allow_minors: boolean;
  journey_consent: boolean;
  can_write: boolean;
  blocked_reason: BlockReason | null;
}

export interface ActivityInput {
  category: ActivityCategory;
  role: string;
  org: string;
  grades: number[];
  hours_week: number | null;
  weeks_year: number | null;
  desc_150: string;
  impact_metric: string | null;
}

export interface Activity extends ActivityInput {
  id: string;
  position: number;
}

export interface HonorInput {
  title: string;
  level: HonorLevel;
  grades: number[];
}

export interface Honor extends HonorInput {
  id: string;
  position: number;
}

export type GpaBand = "9_plus" | "8_to_9" | "7_to_8" | "below_7";
export type BudgetBand = "under_15k" | "15k_30k" | "30k_50k" | "50k_70k" | "over_70k";
export const GPA_BANDS: GpaBand[] = ["9_plus", "8_to_9", "7_to_8", "below_7"];
export const BUDGET_BANDS: BudgetBand[] = ["under_15k", "15k_30k", "30k_50k", "50k_70k", "over_70k"];
export const DESTINATIONS = ["US", "GB", "CA", "AU", "SG", "KR", "JP", "DE", "NL", "FI"] as const;
export const SCHOOL_BANDS = ["reach", "target", "likely", "unrated"] as const;
export type SchoolBand = (typeof SCHOOL_BANDS)[number];
export type Affordability = "within_budget" | "over_budget" | "need_based_aid" | "unknown";

export interface ExamScores {
  sat?: number;
  act?: number;
  ielts?: number;
  toefl?: number;
  duolingo?: number;
}

export interface SchoolListRequest {
  gpa_band: GpaBand;
  budget_band: BudgetBand;
  test_scores?: ExamScores;
  countries: string[];
  intended_fields: string[];
}

export interface Rule {
  code: string;
  params: Record<string, string | number>;
}

export interface SuggestedSchool {
  institution_id: string;
  name: string;
  country: string;
  city: string | null;
  website: string | null;
  source_url: string | null;
  verified_at: string | null;
  intl_aid_policy: string;
  band: SchoolBand;
  affordability: Affordability;
  admission_rate: number | null;
  size: number | null;
  cost_of_attendance_usd: number | null;
  matched_programs: string[];
  rules: Rule[];
}

export interface SchoolListResult {
  academic_strength: number;
  profile_rules: Rule[];
  schools: SuggestedSchool[];
  list_rules: Rule[];
  notes: Rule[];
  scorecard: "disabled" | "used" | "unavailable";
  truncated: boolean;
}

export type LinkStatus = "pending" | "active" | "withdrawn" | "expired";

export interface GuardianLinkItem {
  id: string;
  role: "guardian" | "student";
  status: LinkStatus;
  permissions: { view_progress: boolean; view_deadlines: boolean };
  student_user_id: string | null;
  counterpart_email: string | null;
  verified_at: string | null;
  invite_expires_at: string | null;
  withdrawn_at: string | null;
  created_at: string;
}

export interface InviteResult {
  id: string;
  code: string;
  expires_at: string;
}

export interface StudentOverview {
  student_user_id: string;
  counts: {
    activities: number;
    honors: number;
    application_documents: number;
    shortlist_items: number;
  };
  deadlines: { program: string; institution: string; round: string; deadline: string }[] | null;
}

export const admissionsKeys = {
  status: ["admissions", "status"] as const,
  activities: ["admissions", "activities"] as const,
  honors: ["admissions", "honors"] as const,
  links: ["guardian", "links"] as const,
  overview: (studentId: string) => ["guardian", "overview", studentId] as const,
};

export const admissionsApi = {
  status: (): Promise<AdmissionsStatus> => apiClient.get("/admissions/status").then((r) => r.data),
  grantJourneyConsent: (): Promise<unknown> =>
    apiClient.post("/me/consents", { purposes: ["journey_profile"] }).then((r) => r.data),

  activities: (): Promise<{ items: Activity[] }> =>
    apiClient.get("/admissions/activities").then((r) => r.data),
  createActivity: (body: ActivityInput): Promise<Activity> =>
    apiClient.post("/admissions/activities", body).then((r) => r.data),
  updateActivity: (id: string, body: ActivityInput): Promise<Activity> =>
    apiClient.put(`/admissions/activities/${id}`, body).then((r) => r.data),
  deleteActivity: (id: string): Promise<void> =>
    apiClient.delete(`/admissions/activities/${id}`).then(() => undefined),
  reorderActivities: (ids: string[]): Promise<unknown> =>
    apiClient.patch("/admissions/activities/order", { ids }).then((r) => r.data),

  honors: (): Promise<{ items: Honor[] }> => apiClient.get("/admissions/honors").then((r) => r.data),
  createHonor: (body: HonorInput): Promise<Honor> =>
    apiClient.post("/admissions/honors", body).then((r) => r.data),
  updateHonor: (id: string, body: HonorInput): Promise<Honor> =>
    apiClient.put(`/admissions/honors/${id}`, body).then((r) => r.data),
  deleteHonor: (id: string): Promise<void> =>
    apiClient.delete(`/admissions/honors/${id}`).then(() => undefined),

  suggestSchools: (body: SchoolListRequest): Promise<SchoolListResult> =>
    apiClient.post("/admissions/school-list/suggest", body).then((r) => r.data),
};

export const guardianApi = {
  links: (): Promise<{ items: GuardianLinkItem[] }> =>
    apiClient.get("/guardian/links").then((r) => r.data),
  invite: (body: {
    confirm_adult: boolean;
    permissions: { view_progress: boolean; view_deadlines: boolean };
  }): Promise<InviteResult> => apiClient.post("/guardian/invite", body).then((r) => r.data),
  accept: (code: string): Promise<unknown> =>
    apiClient.post("/guardian/accept", { code }).then((r) => r.data),
  withdraw: (id: string): Promise<unknown> =>
    apiClient.post(`/guardian/links/${id}/withdraw`).then((r) => r.data),
  overview: (studentId: string): Promise<StudentOverview> =>
    apiClient.get(`/guardian/students/${studentId}/overview`).then((r) => r.data),
};

const KNOWN_ERRORS = new Set([
  "activity_limit",
  "honor_limit",
  "birth_year_required",
  "minor_blocked",
  "adults_only",
  "journey_consent_required",
  "activity_not_found",
  "honor_not_found",
  "order_mismatch",
  "guardian_must_be_adult",
  "adult_confirmation_required",
  "invite_not_found",
  "invite_expired",
  "self_link",
  "already_linked",
  "link_not_found",
  "permission_denied",
]);

/** i18n key for a backend error detail, or the generic message. */
export function errorKey(err: unknown): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  return typeof detail === "string" && KNOWN_ERRORS.has(detail)
    ? `admissions.error.${detail}`
    : "admissions.error.generic";
}
