import axios from "axios";
import { apiClient } from "@/lib/api";

export type ShortlistKind = "program" | "institution" | "scholarship";
export type Tier = "reach" | "target" | "likely";
export const TIERS: Tier[] = ["reach", "target", "likely"];
export const SHORTLIST_STATUSES = [
  "considering",
  "applying",
  "submitted",
  "interview",
  "admitted",
  "waitlisted",
  "rejected",
  "declined",
  "enrolled",
] as const;
export type ShortlistStatus = (typeof SHORTLIST_STATUSES)[number];

export interface ShortlistItem {
  id: string;
  kind: ShortlistKind;
  ref_id: string;
  tier: Tier | null;
  status: ShortlistStatus;
  notes: string | null;
  name: string;
  institution_name: string | null;
  level: string | null;
  next_deadline: string | null;
  deadline_name: string | null;
  documents: number;
  recommenders: number;
  missing: ("documents" | "recommenders")[];
}

export interface CatalogHit {
  kind: ShortlistKind;
  id: string;
  name: string;
  institution_name: string | null;
  level: string | null;
}

export const DOCUMENT_KINDS = [
  "sop",
  "personal_statement",
  "research_statement",
  "diversity_statement",
  "writing_sample",
  "common_app_main",
  "supplement",
  "why_us",
  "cv_ref",
] as const;
export type DocumentKind = (typeof DOCUMENT_KINDS)[number];
/** Undergraduate essays: the editor shows the Common App integrity rule beside them. */
export const UNDERGRAD_KINDS: DocumentKind[] = ["common_app_main", "supplement", "why_us"];

export interface ApplicationDocument {
  id: string;
  kind: DocumentKind;
  title: string;
  program_id: string | null;
  program_name: string | null;
  prompt_text: string | null;
  word_limit: number | null;
  current_version_id: string | null;
  word_count: number | null;
  updated_at: string | null;
}

export interface DocumentCreate {
  kind: DocumentKind;
  title?: string;
  program_id?: string | null;
  prompt_text?: string | null;
  word_limit?: number | null;
}

export interface VersionSummary {
  id: string;
  word_count: number;
  created_by: "user" | "mentor";
  created_at: string | null;
  has_coach_feedback: boolean;
}

export interface Anchor {
  start: number;
  end: number;
  quote: string;
}

export interface CoachComment {
  sentence_index: number | null;
  anchor: Anchor | null;
  criterion: string;
  kind: "comment" | "question";
  text: string;
  code: string | null;
  vars: Record<string, string | number> | null;
  source: "ai" | "rule";
}

export type FacultyStatus =
  | "listed_at_target"
  | "check_official_page"
  | "not_found"
  | "could_not_check"
  | "no_target_program";

export interface CoachFeedback {
  version_id: string;
  rubric_version: string;
  comments: CoachComment[];
  rubric: { criterion: string; level: "strong" | "developing" | "missing"; note: string; code: string | null }[];
  questions: string[];
  word_count: number;
  word_limit: number | null;
  faculty_fit: {
    name: string;
    institution: string | null;
    status: FacultyStatus;
    candidates: { display_name: string; institutions: string[]; source_url: string | null }[];
  }[];
  free_trial: boolean;
  credits_charged: number;
  language: "en" | "vi";
  created_at: string;
}

export interface Version extends VersionSummary {
  body: string;
  coach_feedback: CoachFeedback | null;
  coach_rubric_version: string | null;
}

export interface DocumentDetail extends ApplicationDocument {
  current_version: Version | null;
}

export type AuthorshipActor =
  | "user_typed"
  | "user_pasted"
  | "ai_feedback_viewed"
  | "ai_suggestion_accepted"
  | "mentor_comment";

export interface AuthorshipSummary {
  totals: Partial<Record<AuthorshipActor, { events: number; chars: number }>>;
  pasted_share: number | null;
  events: { actor: AuthorshipActor; chars: number; at: string | null; version_id: string | null }[];
}

export interface CoachStatus {
  consented: boolean;
  free_trial_available: boolean;
  cost: number;
}

export interface ReviewComment {
  id: string;
  version_id: string;
  anchor: Anchor;
  body: string;
  created_at: string | null;
}

export type ReviewStatus = "assigned" | "in_review" | "returned" | "revoked";

export interface StudentReview {
  id: string;
  document_id: string;
  mentor_email: string | null;
  round: number;
  status: ReviewStatus;
  due_at: string | null;
  revoked_at: string | null;
  comments: ReviewComment[];
}

export interface MentorAssignment {
  id: string;
  document_id: string;
  document_title: string;
  document_kind: DocumentKind;
  student_email: string | null;
  round: number;
  status: ReviewStatus;
  due_at: string | null;
  created_at: string | null;
}

export interface MentorReviewDetail {
  assignment: MentorAssignment;
  prompt_text: string | null;
  word_limit: number | null;
  version: { id: string; body: string; word_count: number; created_at: string | null } | null;
  comments: ReviewComment[];
}

export const RECOMMENDER_STATUSES = ["planned", "asked", "agreed", "declined", "submitted"] as const;
export type RecommenderStatus = (typeof RECOMMENDER_STATUSES)[number];

export interface Recommender {
  id: string;
  display_name: string;
  relationship: string | null;
  contact_email: string | null;
  program_ids: string[];
  status: RecommenderStatus;
  brief_md: string | null;
  requested_on: string | null;
  due_on: string | null;
  confirmed_submitted_on: string | null;
}

export type RecommenderInput = Partial<Omit<Recommender, "id" | "brief_md">> & { brief_md?: string | null };

export const LINE_KINDS = [
  "tuition",
  "fees",
  "housing",
  "living",
  "insurance",
  "travel",
  "grant",
  "scholarship",
  "tuition_waiver",
  "stipend",
  "loan",
  "work",
] as const;
export type LineKind = (typeof LINE_KINDS)[number];
export type Level = "bachelor" | "master" | "phd";
export type Assistantship = "ta" | "ra" | "fellowship" | "none";

export interface AidLine {
  year_index: number;
  kind: LineKind;
  amount: string;
}

export interface AidOffer {
  id: string;
  program_id: string | null;
  label: string;
  level: Level;
  currency: string;
  duration_years: number;
  assistantship: Assistantship;
  years_guaranteed: number | null;
  renewal_conditions: string | null;
  assumptions: string | null;
  lines: (AidLine & { id: string; is_cost: boolean })[];
}

export type AidOfferInput = Omit<AidOffer, "id" | "lines"> & { lines: AidLine[] };

export type CompareView = "net_cost" | "phd_funding";

export interface CompareOffer {
  offer_id: string;
  label: string;
  level: Level;
  currency: string;
  duration_years: number;
  assistantship: Assistantship;
  years_guaranteed: number | null;
  renewal_conditions: string | null;
  assumptions: string | null;
  years: ({ year: number; guaranteed: boolean | null } & Record<string, string | number | boolean | null>)[];
  totals: Record<string, string>;
  notes: { code: "carried_forward" | "aid_not_guaranteed"; year: number; from_year: number | null }[];
}

export interface CompareResult {
  view: CompareView;
  mixed_currency: boolean;
  offers: CompareOffer[];
}

/** HTTP status of a failed request, if the server answered. */
export function errorStatus(error: unknown): number | undefined {
  return axios.isAxiosError(error) ? error.response?.status : undefined;
}

export function errorDetail(error: unknown): string | undefined {
  if (!axios.isAxiosError(error)) return undefined;
  const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" ? detail : undefined;
}

export const AI_DOCUMENT_FEEDBACK_CONSENT_REQUIRED = "ai_document_feedback_consent_required";

export const applyKeys = {
  shortlist: ["apply", "shortlist"] as const,
  documents: ["apply", "documents"] as const,
  document: (id: string) => ["apply", "documents", id] as const,
  versions: (id: string) => ["apply", "documents", id, "versions"] as const,
  version: (id: string, versionId: string) => ["apply", "documents", id, "versions", versionId] as const,
  authorship: (id: string) => ["apply", "documents", id, "authorship"] as const,
  reviews: (id: string) => ["apply", "documents", id, "reviews"] as const,
  coachStatus: ["apply", "coach-status"] as const,
  consents: ["apply", "consents"] as const,
  recommenders: ["apply", "recommenders"] as const,
  offers: ["apply", "aid-offers"] as const,
  compare: (view: CompareView) => ["apply", "aid-offers", "compare", view] as const,
  mentorReviews: ["mentor", "reviews"] as const,
  mentorReview: (id: string) => ["mentor", "reviews", id] as const,
  search: (kind: ShortlistKind, q: string) => ["apply", "catalog-search", kind, q] as const,
};

const doc = (id: string) => `/apply/documents/${encodeURIComponent(id)}`;

export const applyApi = {
  shortlist: (): Promise<ShortlistItem[]> => apiClient.get("/apply/shortlist").then((r) => r.data),
  addShortlist: (body: { kind: ShortlistKind; ref_id: string; tier?: Tier | null }): Promise<ShortlistItem> =>
    apiClient.post("/apply/shortlist", body).then((r) => r.data),
  updateShortlist: (
    id: string,
    body: Partial<{ tier: Tier | null; status: ShortlistStatus; notes: string | null }>
  ): Promise<ShortlistItem> => apiClient.patch(`/apply/shortlist/${id}`, body).then((r) => r.data),
  removeShortlist: (id: string): Promise<void> => apiClient.delete(`/apply/shortlist/${id}`).then(() => undefined),
  searchCatalog: (kind: ShortlistKind, q: string): Promise<CatalogHit[]> =>
    apiClient.get("/apply/catalog/search", { params: { kind, q } }).then((r) => r.data),

  documents: (): Promise<ApplicationDocument[]> => apiClient.get("/apply/documents").then((r) => r.data),
  createDocument: (body: DocumentCreate): Promise<DocumentDetail> =>
    apiClient.post("/apply/documents", body).then((r) => r.data),
  document: (id: string): Promise<DocumentDetail> => apiClient.get(doc(id)).then((r) => r.data),
  deleteDocument: (id: string): Promise<void> => apiClient.delete(doc(id)).then(() => undefined),
  saveVersion: (id: string, body: { body: string; paste_chars: number; typed_chars: number }): Promise<Version> =>
    apiClient.post(`${doc(id)}/versions`, body).then((r) => r.data),
  versions: (id: string): Promise<VersionSummary[]> => apiClient.get(`${doc(id)}/versions`).then((r) => r.data),
  version: (id: string, versionId: string): Promise<Version> =>
    apiClient.get(`${doc(id)}/versions/${versionId}`).then((r) => r.data),
  authorship: (id: string): Promise<AuthorshipSummary> =>
    apiClient.get(`${doc(id)}/authorship`).then((r) => r.data),

  coachStatus: (): Promise<CoachStatus> => apiClient.get("/apply/coach/status").then((r) => r.data),
  coach: (
    id: string,
    body: { version_id?: string; professor_names: string[]; language: "en" | "vi" }
  ): Promise<CoachFeedback> => apiClient.post(`${doc(id)}/coach`, body).then((r) => r.data),
  /** The shared consent endpoint; documents need their own purpose before the coach runs. */
  documentConsent: (): Promise<boolean> =>
    apiClient
      .get("/me/consents")
      .then((r) => Boolean((r.data as { active?: Record<string, boolean> }).active?.ai_document_feedback)),
  grantDocumentConsent: (): Promise<void> =>
    apiClient.post("/me/consents", { purposes: ["ai_document_feedback"] }).then(() => undefined),

  reviews: (id: string): Promise<StudentReview[]> => apiClient.get(`${doc(id)}/reviews`).then((r) => r.data),
  requestReview: (id: string, body: { mentor_email: string; due_at?: string | null }): Promise<StudentReview> =>
    apiClient.post(`${doc(id)}/reviews`, body).then((r) => r.data),
  revokeReview: (id: string, assignmentId: string): Promise<void> =>
    apiClient.delete(`${doc(id)}/reviews/${assignmentId}`).then(() => undefined),

  mentorReviews: (): Promise<MentorAssignment[]> => apiClient.get("/apply/reviews").then((r) => r.data),
  mentorReview: (id: string): Promise<MentorReviewDetail> =>
    apiClient.get(`/apply/reviews/${encodeURIComponent(id)}`).then((r) => r.data),
  addMentorComment: (id: string, body: { version_id: string; anchor: Anchor; body: string }): Promise<ReviewComment> =>
    apiClient.post(`/apply/reviews/${encodeURIComponent(id)}/comments`, body).then((r) => r.data),
  returnReview: (id: string): Promise<void> =>
    apiClient.post(`/apply/reviews/${encodeURIComponent(id)}/return`).then(() => undefined),

  recommenders: (): Promise<Recommender[]> => apiClient.get("/apply/recommenders").then((r) => r.data),
  createRecommender: (body: RecommenderInput): Promise<Recommender> =>
    apiClient.post("/apply/recommenders", body).then((r) => r.data),
  updateRecommender: (id: string, body: RecommenderInput): Promise<Recommender> =>
    apiClient.patch(`/apply/recommenders/${id}`, body).then((r) => r.data),
  deleteRecommender: (id: string): Promise<void> =>
    apiClient.delete(`/apply/recommenders/${id}`).then(() => undefined),
  draftBrief: (
    id: string,
    body: { achievements: string; emphasis: string; language: "en" | "vi" }
  ): Promise<Recommender> => apiClient.post(`/apply/recommenders/${id}/brief`, body).then((r) => r.data),

  offers: (): Promise<AidOffer[]> => apiClient.get("/apply/aid-offers").then((r) => r.data),
  createOffer: (body: AidOfferInput): Promise<AidOffer> =>
    apiClient.post("/apply/aid-offers", body).then((r) => r.data),
  deleteOffer: (id: string): Promise<void> => apiClient.delete(`/apply/aid-offers/${id}`).then(() => undefined),
  compare: (view: CompareView): Promise<CompareResult> =>
    apiClient.get("/apply/aid-offers/compare", { params: { view } }).then((r) => r.data),
};
