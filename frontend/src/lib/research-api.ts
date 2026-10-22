import axios from "axios";
import { apiClient } from "@/lib/api";

export type WatchStatus = "saved" | "emailed" | "replied" | "meeting" | "declined" | "not_taking";
export const WATCH_STATUSES: WatchStatus[] = ["saved", "emailed", "replied", "meeting", "declined", "not_taking"];
export type CareerPref = "any" | "early" | "established";
export type CitationStatus =
  | "verified"
  | "metadata_mismatch"
  | "not_found"
  | "retracted"
  | "preprint_only"
  | "unresolved";

export interface SourceNote {
  source: string;
  reason: string;
}

export interface Fact {
  label: string;
  value: string;
  source_url: string;
}

export interface Topic {
  openalex_id: string;
  display_name: string;
  subfield: string | null;
  field: string | null;
  description: string | null;
  works_count: number;
  source_url: string;
}

export interface Grant {
  agency: string;
  award_id: string;
  title: string;
  institution: string;
  start_date: string | null;
  end_date: string | null;
  source_url: string;
}

export interface Institution {
  name: string;
  country_code: string | null;
  source_url: string;
}

export interface EvidenceItem {
  key: "lab_page" | "prospective_students" | "student_coauthors";
  search_url: string | null;
}

export interface Candidate {
  openalex_id: string;
  display_name: string;
  source_url: string;
  institutions: Institution[];
  orcid: string | null;
  score: number;
  components: Record<string, number>;
  career_stage: "early" | "established" | "unknown";
  facts: Fact[];
  grants: Grant[];
  checks: { grants: boolean; orcid: boolean };
  evidence_checklist: EvidenceItem[];
}

export interface AdvisorSearchResult {
  candidates: Candidate[];
  weights: Record<string, number>;
  deep_checked: number;
  since_year: number;
  notes: SourceNote[];
  usage: { method: "free" | "credits" | "repeat"; credits: number };
}

export interface AdvisorSearchInput {
  topic_ids: string[];
  countries: string[];
  institutions: string[];
  career_stage_pref: CareerPref;
}

export interface LabWork {
  openalex_id: string;
  title: string;
  year: number | null;
  venue: string | null;
  doi: string | null;
  url: string;
  arxiv_url: string | null;
  source_url: string;
}

export interface LabCard {
  openalex_id: string;
  display_name: string;
  source_url: string;
  orcid: string | null;
  institutions: Institution[];
  topics: string[];
  metrics: Fact[];
  career_stage: "early" | "established" | "unknown";
  works: LabWork[];
  likely_students: {
    openalex_id: string;
    display_name: string;
    shared_works: number;
    first_year: number | null;
    source_url: string;
  }[];
  grants: Grant[];
  grants_checked: boolean;
  orcid_employments: {
    organization: string;
    role_title: string | null;
    start_year: number | null;
    end_year: number | null;
    current: boolean;
    source_url: string;
  }[];
  links: {
    openalex: string;
    orcid: string | null;
    semantic_scholar: string | null;
    dblp: string[];
    arxiv: string[];
  };
  evidence_checklist: EvidenceItem[];
  notes: SourceNote[];
}

export interface LabSummary {
  summary: string;
  questions: string[];
  cited_works: { title: string; year: number | null; url: string; source_url: string }[];
  language: "vi" | "en";
  credits_charged: number;
}

export interface WatchItem {
  id: string;
  openalex_author_id: string;
  orcid: string | null;
  display_name: string;
  institution_name: string | null;
  fit_note: string | null;
  status: WatchStatus;
  last_contacted_on: string | null;
  follow_up_due: string | null;
  source_url: string;
  created_at: string | null;
  updated_at: string | null;
}

export interface CitedWork {
  title: string;
  url?: string | null;
  doi?: string | null;
}

export interface CheckItem {
  key: string;
  passed: boolean;
  params: Record<string, unknown>;
}

export interface OutreachChecks {
  passed?: boolean;
  items?: CheckItem[];
  warnings?: { key: string; params: Record<string, unknown> }[];
  cited_works?: { title: string; status: CitationStatus; reason: string | null; match: CitationMatch | null }[];
  word_count?: number;
  checked_at?: string;
  usage?: { method: string; credits: number };
  notes?: SourceNote[];
}

export interface OutreachDraft {
  id: string;
  watchlist_id: string;
  subject: string;
  body: string;
  personal_paragraph: string;
  cited_works: CitedWork[];
  checks: OutreachChecks;
  state: "draft" | "ready" | "marked_sent";
  is_follow_up: boolean;
  marked_sent_at: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface OutreachInput {
  subject: string;
  body: string;
  personal_paragraph: string;
  cited_works: CitedWork[];
}

export interface CitationMatch {
  source: string;
  title: string;
  authors: string[];
  year: number | null;
  venue: string | null;
  doi: string | null;
  url: string;
  source_url: string;
}

export interface CitationResult {
  index: number;
  raw: string;
  status: CitationStatus;
  reason: "add_doi" | "source_unavailable" | null;
  match: CitationMatch | null;
  mismatches: { field: string; given: string | number | null; correct: string | number | null }[];
  notes: string[];
  published_version: CitationMatch | null;
  retraction: { notice_doi: string | null; url: string } | null;
  apa: string | null;
  bibtex: string | null;
}

export interface CitationRun {
  id: string;
  results: CitationResult[];
  summary: {
    total: number;
    counts: Record<CitationStatus, number>;
    notes: SourceNote[];
    llm_structured: number;
    usage?: { method: string; credits: number };
  };
  created_at: string | null;
  expires_at: string | null;
}

export interface ResearchQuota {
  caps: Record<
    "advisor_search" | "outreach_check" | "citation_check",
    { free: number; window_days: number; free_left: number; credits: number }
  >;
  lab_summary_credits: number;
  credits_remaining: number;
  research_consent: boolean;
  ai_consent: boolean;
}

export const researchKeys = {
  quota: ["research", "quota"] as const,
  topics: (q: string) => ["research", "topics", q] as const,
  lab: (id: string) => ["research", "lab", id] as const,
  watchlist: ["research", "watchlist"] as const,
  outreach: ["research", "outreach"] as const,
  citation: (id: string) => ["research", "citation", id] as const,
};

export const researchApi = {
  quota: (): Promise<ResearchQuota> => apiClient.get("/research/quota").then((r) => r.data),
  grantConsent: (): Promise<unknown> =>
    apiClient.post("/me/consents", { purposes: ["research_tools"] }).then((r) => r.data),
  suggestTopics: (q: string): Promise<{ topics: Topic[]; notes: SourceNote[] }> =>
    apiClient.get("/research/topics/suggest", { params: { q } }).then((r) => r.data),
  searchAdvisors: (body: AdvisorSearchInput): Promise<AdvisorSearchResult> =>
    apiClient.post("/research/advisors/search", body).then((r) => r.data),
  labCard: (id: string): Promise<LabCard> =>
    apiClient.get(`/research/advisors/${encodeURIComponent(id)}`).then((r) => r.data),
  labSummary: (id: string, language: "vi" | "en"): Promise<LabSummary> =>
    apiClient.post(`/research/advisors/${encodeURIComponent(id)}/summary`, { language }).then((r) => r.data),
  watchlist: (): Promise<WatchItem[]> => apiClient.get("/research/watchlist").then((r) => r.data),
  addToWatchlist: (openalex_author_id: string, fit_note?: string): Promise<WatchItem> =>
    apiClient.post("/research/watchlist", { openalex_author_id, fit_note: fit_note || null }).then((r) => r.data),
  updateWatch: (
    id: string,
    body: Partial<{ status: WatchStatus; fit_note: string | null; follow_up_due: string | null }>,
  ): Promise<WatchItem> => apiClient.patch(`/research/watchlist/${id}`, body).then((r) => r.data),
  removeWatch: (id: string): Promise<void> => apiClient.delete(`/research/watchlist/${id}`).then(() => undefined),
  drafts: (): Promise<OutreachDraft[]> => apiClient.get("/research/outreach").then((r) => r.data),
  createDraft: (body: OutreachInput & { watchlist_id: string; is_follow_up: boolean }): Promise<OutreachDraft> =>
    apiClient.post("/research/outreach", body).then((r) => r.data),
  updateDraft: (id: string, body: Partial<OutreachInput>): Promise<OutreachDraft> =>
    apiClient.patch(`/research/outreach/${id}`, body).then((r) => r.data),
  removeDraft: (id: string): Promise<void> => apiClient.delete(`/research/outreach/${id}`).then(() => undefined),
  checkDraft: (id: string): Promise<OutreachDraft> =>
    apiClient.post(`/research/outreach/${id}/check`).then((r) => r.data),
  markSent: (id: string): Promise<{ draft: OutreachDraft; watchlist: WatchItem }> =>
    apiClient.post(`/research/outreach/${id}/mark-sent`).then((r) => r.data),
  checkCitations: (text: string): Promise<CitationRun> =>
    apiClient.post("/research/citations/check", { text }).then((r) => r.data),
  citationRun: (id: string): Promise<CitationRun> =>
    apiClient.get(`/research/citations/${encodeURIComponent(id)}`).then((r) => r.data),
};

/** Backend 403 detail until the research_tools consent is on record. */
export const RESEARCH_CONSENT_REQUIRED = "research_consent_required";

export function isResearchConsentRequired(error: unknown): boolean {
  if (!axios.isAxiosError(error) || error.response?.status !== 403) return false;
  return (error.response.data as { detail?: unknown } | undefined)?.detail === RESEARCH_CONSENT_REQUIRED;
}

/** An i18n key (and vars) for a research API error, so messages stay in the user's language. */
export function researchErrorKey(error: unknown): { key: string; vars?: Record<string, string | number> } {
  if (!axios.isAxiosError(error)) return { key: "research.error.generic" };
  const status = error.response?.status;
  const detail = (error.response?.data as { detail?: unknown } | undefined)?.detail;
  if (status === 402) return { key: "research.error.credits" };
  if (status === 403 && detail === RESEARCH_CONSENT_REQUIRED) return { key: "research.error.consent" };
  if (status === 403 && detail === "ai_consent_required") return { key: "research.error.aiConsent" };
  if (status === 404) return { key: "research.error.notFound" };
  if (status === 422) return { key: "research.error.invalid" };
  if (status === 429) return { key: "research.error.rateLimited" };
  if (status === 503) return { key: "research.error.unavailable" };
  if (status === 409 && detail && typeof detail === "object" && "error" in detail) {
    const d = detail as { error: string; limit?: number; min_days?: number; max_days?: number };
    return {
      key: `research.error.${d.error}`,
      vars: { limit: d.limit ?? "", min: d.min_days ?? "", max: d.max_days ?? "" },
    };
  }
  return { key: "research.error.generic" };
}

export function mailtoLink(subject: string, body: string): string {
  return `mailto:?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}
