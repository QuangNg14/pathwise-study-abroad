/**
 * Typed API client. All requests include the Clerk session token.
 * Base URL from NEXT_PUBLIC_API_URL env var (defaults to localhost:8000).
 */
import axios from "axios";
import { hasAnalyticsConsent } from "@/lib/consent";
import { cookieLocale } from "@/lib/i18n-config";
import { translate } from "@/lib/i18n-dict";
import type {
  Resume,
  ResumeSummary,
  ResumeCreate,
  ResumeUpdate,
  ResumeSnapshot,
  SnapshotCreate,
  TemplateId,
  DocxStyle,
} from "@/types/resume";
import type { InterviewCompany, InterviewCompanyPage, InterviewQuestion, InterviewSearchResponse, TrendingResponse, CompanyStats, SimilarResponse, StructuredQuestion, StructuredQuestionList, StructuredQuestionSimilarResponse, StructuredQuestionSearchResponse, StructuredQuestionStats, SolutionRevealState, QuestionFeedFilters, QuestionFeedPage } from "@/types/interview";
import type { ExampleResume } from "@/types/example";
import type { UserProfileRead, UserProfileUpdate } from "@/types/profile";
import type {
  LearningTrackRead,
  TrackDetailRead,
  LearningModuleRead,
  LearningLessonRead,
  UserProgressSummary,
  PracticeProblemRead,
  PracticeProblemDetail,
  PracticeSubmissionRead,
} from "@/types/learning";
import type { JobBoardItem, JobBoardPage, JobBoardQuery } from "@/types/job";
import type { KBInsightsResponse } from "@/types/kb";
import type { ResumeCardPage, ResumeDetail, ResumeFilters, ResumeQuery, ResumeAccess, ContributeResult } from "@/types/resume-profile";
import type { Entitlements, UpgradeRequired } from "@/types/entitlements";
import type {
  Bounties,
  CreatedPost,
  DiscussionList,
  DiscussionTargetType,
  PointsSummary,
  ReviewDecision,
  ReviewerAccuracy,
  ReviewItemType,
  ReviewQueue,
  RulesQuiz,
  UnlockItemType,
} from "@/types/points";
import type { CompanyMeta } from "@/types/company";
import type { QuestionSolution } from "@/types/solution";

import type {
  MockInterviewPhase,
  MockInterviewPhaseAnswer,
  MockInterviewProblem,
  MockInterviewSession,
  MockInterviewTrackCard,
} from "@/types/mock-interview";
import type {
  ApplicationCreate,
  ApplicationUpdate,
  FunnelStats,
  JobApplication,
  OutreachGenerateRequest,
  OutreachVariant,
  ProjectBrainstormResponse,
  ProjectIdea,
} from "@/types/jobsearch";

interface BillingPlan {
  id: string;
  label: string;
  credits: number;
  price_usd: number;
  type: string;
}

export type Market = "vn" | "us" | "other";
export type Currency = "usd" | "vnd";
/** "none": no configured gateway for this market, so checkout is unavailable. */
export type PaymentGateway = "stripe" | "payos" | "sepay" | "dodo" | "none";
/** card: USD card/wallet checkout (Dodo or Stripe); bank: VND bank transfer (SePay/PayOS). */
export type PaymentMethod = "card" | "bank";

export interface MarketInfo {
  market: Market;
  currency: Currency;
  gateway: PaymentGateway;
  explicit: boolean;
  /** Method the gateway above takes; null when no gateway is configured. */
  method?: PaymentMethod | null;
  /** Methods this market can pay with; more than one means the buyer can choose. */
  methods?: PaymentMethod[];
}

export interface TierPeriodPrice {
  plan_id: string;
  gateway: PaymentGateway;
  currency: Currency;
  /** False for VND passes: one-time payment, no auto-renewal. */
  renews: boolean;
  months: number;
  credits: number;
  price: number;
  per_month: number;
  savings_percent: number;
  /** USD list price the VND amount was converted from (buyers outside Vietnam). */
  approx_usd?: number;
}

export type BillingPeriod = "monthly" | "quarterly" | "yearly";

export interface CreditCost {
  feature: string;
  label: string;
  description: string;
  credits: number;
}

export interface SubscriptionTier {
  id: string;
  label: string;
  tagline: string;
  highlight: boolean;
  credits_per_month: number;
  prices: Partial<Record<BillingPeriod, TierPeriodPrice>> | null;
  features: string[];
}

export interface SePayPlan {
  id: string;
  label: string;
  credits: number;
  price_vnd: number;
  price_usd: number;
  type: string;
}

export interface SePayCheckoutResponse {
  payment_code: string;
  amount_vnd: number;
  credits: number;
  plan_id: string;
  bank_code: string;
  account_number: string;
  account_name: string;
  qr_url: string;
  instructions: string;
}

export interface SePayStatusResponse {
  status: string;
  credits: number;
  completed_at: string | null;
}

export interface PayOSPlan {
  id: string;
  label: string;
  credits: number;
  price_vnd: number;
  price_usd: number;
  type: string;
}

export interface PayOSCheckoutResponse {
  order_code: string;
  amount_vnd: number;
  credits: number;
  plan_id: string;
  checkout_url: string;
  qr_code: string;
  payment_link_id: string;
}

export interface PayOSStatusResponse {
  status: string;
  credits: number;
  completed_at: string | null;
}

interface BalanceResponse {
  credits_remaining: number;
  tier: "free" | "pathwise" | "pro" | "team" | "max";
  /** The account has card payments, so the Dodo customer portal can be opened. */
  card_portal?: boolean;
}

interface CheckoutResponse {
  checkout_url: string;
}

/** Detect region from browser language — used for payment routing. */
export function detectRegion(): "vn" | "international" {
  if (typeof window !== "undefined") {
    const lang = navigator.language;
    if (lang === "vi" || lang.startsWith("vi-")) return "vn";
  }
  return "international";
}

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const apiClient = axios.create({ baseURL: BASE });

// ── Dev-mode auth bypass (server-side) ─────────────────────────────────────
if (typeof window === "undefined" && process.env.NODE_ENV === "development") {
  apiClient.interceptors.request.use((config) => {
    if (BASE.includes("localhost")) {
      config.headers.Authorization = "Bearer dev";
    }
    return config;
  });
}

type ClerkGlobal = { loaded?: boolean; session?: { getToken(): Promise<string | null> } | null };

const CLERK_LOAD_TIMEOUT_MS = 10_000;

/**
 * Session token for the signed-in user. Queries fire on mount, often before clerk-js has
 * loaded, so a browser holding a Clerk session (non-zero `__client_uat` cookie) waits for
 * Clerk instead of sending the request unauthenticated and getting a 401.
 */
async function clerkSessionToken(): Promise<string | null> {
  const clerk = () => (window as Window & typeof globalThis & { Clerk?: ClerkGlobal }).Clerk;
  if (!clerk()?.loaded && /(?:^|;\s*)__client_uat(?:_[^=]+)?=[1-9]/.test(document.cookie)) {
    const deadline = Date.now() + CLERK_LOAD_TIMEOUT_MS;
    while (!clerk()?.loaded && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
  }
  return (await clerk()?.session?.getToken()) ?? null;
}

/** Attach Clerk session token + region header before every request (client-side only). */
if (typeof window !== "undefined") {
  apiClient.interceptors.request.use(async (config) => {
    // Dev-mode bypass: skip Clerk auth entirely for local development
    if (process.env.NODE_ENV === "development" && BASE.includes("localhost")) {
      config.headers.Authorization = "Bearer dev";
      // Still set region header in dev mode
      config.headers["X-Region"] = detectRegion();
      return config;
    }

    // Clerk's getToken is available via window.Clerk on the client
    try {
      const token = await clerkSessionToken();
      if (token) config.headers.Authorization = `Bearer ${token}`;
    } catch {
      // Clerk not yet initialised — request will be unauthenticated
    }

    // Region header for payment routing
    config.headers["X-Region"] = detectRegion();
    return config;
  });
}

/** Lets the API record server-side analytics events only for visitors who opted in. */
if (typeof window !== "undefined") {
  apiClient.interceptors.request.use((config) => {
    if (hasAnalyticsConsent()) config.headers["X-Analytics-Consent"] = "granted";
    return config;
  });
}

/** Human-readable message from an API error; FastAPI details may be a string, an object, or a validation array. */
export function apiErrorMessage(err: unknown, fallback: string): string {
  const detail = (err as { response?: { data?: { detail?: unknown } } })?.response?.data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const messages = detail.flatMap((item) => {
      const msg = (item as { msg?: unknown })?.msg;
      if (typeof msg !== "string" || !msg) return [];
      const loc = (item as { loc?: unknown })?.loc;
      const field = Array.isArray(loc) ? loc.filter((p) => typeof p === "string" && p !== "body").pop() : undefined;
      // Pydantic v2 prefixes custom validator messages with "Value error, ".
      const text = msg.replace(/^Value error, /, "");
      return [field ? `${field}: ${text}` : text];
    });
    if (messages.length) return messages.join("; ");
  }
  if (detail && typeof detail === "object" && "message" in detail) {
    const message = (detail as { message?: unknown }).message;
    if (typeof message === "string" && message) return message;
  }
  return fallback;
}

/** Backend detail for rejected uploads (413 too large, 415 unsupported type, 422 invalid); otherwise the fallback. */
export function uploadErrorMessage(err: unknown, fallback: string): string {
  const status = (err as { response?: { status?: number } })?.response?.status;
  // A 413 from the edge proxy has no JSON body, so give it a specific default.
  if (status === 413) return apiErrorMessage(err, translate(cookieLocale(), "api.uploadTooLarge"));
  if (status === 415 || status === 422) return apiErrorMessage(err, fallback);
  return fallback;
}

export const RESUME_FILE_ACCEPT = ".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document";
export const PROOF_IMAGE_ACCEPT = ".png,.jpg,.jpeg,.webp,image/png,image/jpeg,image/webp";

/** Checkout failure copy; 503 means the payment provider is not configured on the server. */
export function checkoutErrorMessage(err: unknown, lang: "en" | "vi" = "en"): string {
  const status = (err as { response?: { status?: number } })?.response?.status;
  const detail = (err as { response?: { data?: { detail?: { error?: unknown } } } })?.response?.data?.detail;
  if (status === 403 && detail?.error === "beta_checkout_disabled" && lang === "vi") {
    return "Thanh toán sẽ mở khi ra mắt. Mọi tính năng trong bản beta đều miễn phí.";
  }
  if (status === 503) {
    return lang === "vi"
      ? "Thanh toán tạm thời chưa khả dụng. Vui lòng thử lại sau."
      : "Payments are temporarily unavailable. Please try again later.";
  }
  return lang === "vi"
    ? "Khởi tạo thanh toán thất bại. Vui lòng thử lại."
    : apiErrorMessage(err, "Checkout failed. Please try again.");
}

// ── Credits ──────────────────────────────────────────────────────────────────

/** Fired after any call that may charge or refund credits; Providers refreshes the balance. */
export const CREDITS_CHANGED_EVENT = "hireready:credits-changed";

export function notifyCreditsChanged(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(CREDITS_CHANGED_EVENT));
}

// Non-streaming endpoints that charge credits (see backend ai_gate callers).
const CREDIT_PATHS =
  /^\/(ai\/|practice\/|mock-interview\/(sessions\/|tailored)|profile\/extract|resumes\/upload|jobsearch\/(outreach|projects\/brainstorm))/;

if (typeof window !== "undefined") {
  const onSettled = (config?: { method?: string; url?: string }) => {
    if (config?.method?.toLowerCase() === "post" && CREDIT_PATHS.test(config.url ?? "")) {
      notifyCreditsChanged();
    }
  };
  apiClient.interceptors.response.use(
    (response) => {
      onSettled(response.config);
      return response;
    },
    (error) => {
      onSettled(error?.config);
      return Promise.reject(error);
    }
  );
}

// ── Entitlements (content access ladder) ─────────────────────────────────────

export const entitlementsApi = {
  get: (): Promise<Entitlements> => apiClient.get("/me/entitlements").then((r) => r.data),
};

// ── Contribution points ──────────────────────────────────────────────────────

export const pointsApi = {
  me: (): Promise<PointsSummary> => apiClient.get("/points/me").then((r) => r.data),
  quiz: (): Promise<RulesQuiz> => apiClient.get("/points/quiz").then((r) => r.data),
  submitQuiz: (answers: number[]): Promise<{ passed: boolean; wrong: number[]; awarded: number }> =>
    apiClient.post("/points/quiz", { answers }).then((r) => r.data),
  redeemReferral: (code: string): Promise<{ linked: boolean }> =>
    apiClient.post("/points/referral", { code }).then((r) => r.data),
  unlock: (
    item_type: UnlockItemType,
    item_id: string
  ): Promise<{ item_type: UnlockItemType; item_id: string; expires_at: string; balance: number }> =>
    apiClient.post("/points/unlock", { item_type, item_id }).then((r) => r.data),
  convert: (
    credits: number
  ): Promise<{ credits: number; points_spent: number; points_balance: number; credits_remaining: number }> =>
    apiClient.post("/points/convert", { credits }).then((r) => r.data),
  startProTrial: (): Promise<{ tier: string; expires_at: string; credits: number }> =>
    apiClient.post("/points/pro-trial").then((r) => r.data),
  bounties: (): Promise<Bounties> => apiClient.get("/points/bounties").then((r) => r.data),
};

export const reviewApi = {
  queue: (): Promise<ReviewQueue> => apiClient.get("/review/queue").then((r) => r.data),
  vote: (item_type: ReviewItemType, item_id: string, decision: ReviewDecision): Promise<{ decision: ReviewDecision }> =>
    apiClient.post(`/review/${item_type}/${encodeURIComponent(item_id)}`, { decision }).then((r) => r.data),
  accuracy: (): Promise<{ items: ReviewerAccuracy[] }> => apiClient.get("/review/accuracy").then((r) => r.data),
};

// ── Discussions ──────────────────────────────────────────────────────────────

export const discussionsApi = {
  list: (target_type: DiscussionTargetType, target_id: string): Promise<DiscussionList> =>
    apiClient.get("/discussions", { params: { target_type, target_id } }).then((r) => r.data),
  createThread: (body: {
    target_type: DiscussionTargetType;
    target_id: string;
    title: string;
    body: string;
  }): Promise<{ id: string; status: string; post: CreatedPost }> =>
    apiClient.post("/discussions/threads", body).then((r) => r.data),
  reply: (threadId: string, body: string, parentId?: string): Promise<CreatedPost> =>
    apiClient
      .post(`/discussions/threads/${threadId}/posts`, { body, parent_id: parentId ?? null })
      .then((r) => r.data),
  vote: (postId: string): Promise<{ voted: boolean }> =>
    apiClient.post(`/discussions/posts/${postId}/vote`).then((r) => r.data),
  unvote: (postId: string): Promise<{ voted: boolean }> =>
    apiClient.delete(`/discussions/posts/${postId}/vote`).then((r) => r.data),
  markHelpful: (postId: string): Promise<{ helpful: boolean }> =>
    apiClient.post(`/discussions/posts/${postId}/helpful`).then((r) => r.data),
  confirm: (postId: string): Promise<{ confirmed: boolean }> =>
    apiClient.post(`/discussions/posts/${postId}/confirm`).then((r) => r.data),
};

/** The structured 403 body when an item is beyond the caller's limit, else null. */
export function upgradeRequiredFrom(error: unknown): UpgradeRequired | null {
  if (!axios.isAxiosError(error) || error.response?.status !== 403) return null;
  const body = error.response.data as Partial<UpgradeRequired> | undefined;
  return body?.detail === "upgrade_required" ? (body as UpgradeRequired) : null;
}

// ── AI processing consent ────────────────────────────────────────────────────

/** Backend 403 detail from the shared AI gate until the user consents (app/services/ai_gate.py). */
export const AI_CONSENT_REQUIRED = "ai_consent_required";
/** Fired when an AI call is refused for missing consent; AiConsentProvider opens the dialog. */
export const AI_CONSENT_REQUIRED_EVENT = "hireready:ai-consent-required";

export function requestAiConsent(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(AI_CONSENT_REQUIRED_EVENT));
}

export function isAiConsentRequired(error: unknown): boolean {
  if (!axios.isAxiosError(error) || error.response?.status !== 403) return false;
  return (error.response.data as { detail?: unknown } | undefined)?.detail === AI_CONSENT_REQUIRED;
}

/** Backend 403 detail until the signup consents (terms, cross-border) are on record (app/services/consents.py). */
export const CONSENT_REQUIRED = "consent_required";
/** Fired when a write is refused for missing signup consents; SignupConsentProvider opens the dialog. */
export const CONSENT_REQUIRED_EVENT = "hireready:consent-required";

export function requestSignupConsent(): void {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(CONSENT_REQUIRED_EVENT));
}

export function isConsentRequired(error: unknown): boolean {
  if (!axios.isAxiosError(error) || error.response?.status !== 403) return false;
  return (error.response.data as { detail?: unknown } | undefined)?.detail === CONSENT_REQUIRED;
}

if (typeof window !== "undefined") {
  apiClient.interceptors.response.use(undefined, (error) => {
    if (isAiConsentRequired(error)) requestAiConsent();
    else if (isConsentRequired(error)) requestSignupConsent();
    else {
      const reason = ageGateReason(error);
      if (reason) window.dispatchEvent(new CustomEvent(AGE_GATE_EVENT, { detail: reason }));
    }
    return Promise.reject(error);
  });
}

// ── Study-abroad age gate ────────────────────────────────────────────────────

/** Fired when /apply or /research refuses a write until the age gate passes (app/services/guardian.py). */
export const AGE_GATE_EVENT = "hireready:age-gate";
export type AgeGateReason =
  | "birth_year_required"
  | "minor_blocked"
  | "adults_only"
  | "journey_profile_consent_required";
const AGE_GATE_REASONS: readonly string[] = [
  "birth_year_required",
  "minor_blocked",
  "adults_only",
  "journey_profile_consent_required",
];

export function ageGateReason(error: unknown): AgeGateReason | null {
  if (!axios.isAxiosError(error) || error.response?.status !== 403) return null;
  const url = error.config?.url ?? "";
  if (!url.startsWith("/apply") && !url.startsWith("/research")) return null;
  const detail = (error.response.data as { detail?: unknown } | undefined)?.detail;
  return typeof detail === "string" && AGE_GATE_REASONS.includes(detail)
    ? (detail as AgeGateReason)
    : null;
}

export type ConsentPurpose =
  | "ai_processing"
  | "marketing_email"
  | "cross_border_transfer"
  | "terms"
  | "talent_pool"
  | "journey_profile"
  | "ai_document_feedback"
  | "guardian_link"
  | "research_tools";

export interface ConsentState {
  policy_version: string;
  signup_required: ConsentPurpose[];
  active: Record<ConsentPurpose, boolean>;
  history: {
    id: string;
    purpose: ConsentPurpose;
    policy_version: string;
    granted_at: string;
    withdrawn_at: string | null;
  }[];
}

export const meApi = {
  consents: (): Promise<ConsentState> => apiClient.get("/me/consents").then((r) => r.data),
  grantConsents: (purposes: ConsentPurpose[]): Promise<ConsentState> =>
    apiClient.post("/me/consents", { purposes }).then((r) => r.data),
  withdrawConsent: (purpose: ConsentPurpose): Promise<ConsentState> =>
    apiClient.delete(`/me/consents/${purpose}`).then((r) => r.data),
  /** Every personal record we hold, as a JSON file download. */
  exportData: (): Promise<Blob> =>
    apiClient.get("/me/export", { responseType: "blob" }).then((r) => r.data as Blob),
  /** Irreversible. The backend requires the literal confirmation phrase. */
  deleteAccount: (): Promise<{ message: string; deleted: Record<string, unknown> }> =>
    apiClient.delete("/profile/account", { data: { confirm: "DELETE" } }).then((r) => r.data),
};

export interface DiscordLinkState {
  enabled: boolean;
  linked: boolean;
  username: string | null;
  linked_at: string | null;
  server_url: string | null;
  joined?: boolean;
  roles_synced?: boolean;
}

export const discordApi = {
  status: (): Promise<DiscordLinkState> => apiClient.get("/me/discord").then((r) => r.data),
  /** Discord consent URL; the browser navigates there and returns to /settings/discord. */
  authorize: (): Promise<{ url: string }> => apiClient.post("/me/discord/authorize").then((r) => r.data),
  complete: (code: string, state: string): Promise<DiscordLinkState> =>
    apiClient.post("/me/discord/callback", { code, state }).then((r) => r.data),
  unlink: (): Promise<DiscordLinkState> => apiClient.delete("/me/discord").then((r) => r.data),
};

// ── Moderation (report / block / moderator queue) ────────────────────────────

export type ReportTargetType =
  | "resume_profile"
  | "interview_question"
  | "structured_question"
  | "oa_problem"
  | "practice_problem"
  | "solution"
  | "user"
  | "discussion_post";

export type ReportReason = "personal_data" | "inaccurate" | "copyright" | "offensive" | "spam" | "other";
export type ReportStatus = "open" | "resolved" | "dismissed";

export interface ContentReportItem {
  id: string;
  reporter_id: string | null;
  target_type: ReportTargetType;
  target_id: string;
  reason: ReportReason;
  details: string | null;
  status: ReportStatus;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
}

export const moderationApi = {
  report: (body: {
    target_type: ReportTargetType;
    target_id: string;
    reason: ReportReason;
    details?: string;
  }): Promise<{ id: string; status: ReportStatus; duplicate: boolean }> =>
    apiClient.post("/moderation/report", body).then((r) => r.data),
  listReports: (status?: ReportStatus): Promise<{ items: ContentReportItem[]; counts: Record<string, number> }> =>
    apiClient.get("/moderation/reports", { params: status ? { status } : {} }).then((r) => r.data),
  resolve: (id: string, status: ReportStatus): Promise<ContentReportItem> =>
    apiClient.post(`/moderation/reports/${id}`, { status }).then((r) => r.data),
  block: (userId: string): Promise<{ blocked: boolean }> =>
    apiClient.post(`/moderation/block/${userId}`).then((r) => r.data),
  unblock: (userId: string): Promise<{ blocked: boolean }> =>
    apiClient.delete(`/moderation/block/${userId}`).then((r) => r.data),
};

// ── Resumes ──────────────────────────────────────────────────────────────────

export const resumeApi = {
  list: (): Promise<ResumeSummary[]> =>
    apiClient.get("/resumes").then((r) => r.data),

  get: (id: string): Promise<Resume> =>
    apiClient.get(`/resumes/${id}`).then((r) => r.data),

  create: (body: ResumeCreate): Promise<Resume> =>
    apiClient.post("/resumes", body).then((r) => r.data),

  update: (id: string, body: ResumeUpdate): Promise<Resume> =>
    apiClient.patch(`/resumes/${id}`, body).then((r) => r.data),

  delete: (id: string): Promise<void> =>
    apiClient.delete(`/resumes/${id}`).then(() => undefined),

  listSnapshots: (id: string): Promise<ResumeSnapshot[]> =>
    apiClient.get(`/resumes/${id}/versions`).then((r) => r.data),

  createSnapshot: (id: string, body: SnapshotCreate): Promise<ResumeSnapshot> =>
    apiClient.post(`/resumes/${id}/snapshot`, body).then((r) => r.data),

  /** Upload a PDF or DOCX file. The backend parses it and returns a fully-populated Resume. */
  upload: (file: File): Promise<Resume> => {
    const form = new FormData();
    form.append("file", file);
    return apiClient
      .post("/resumes/upload", form, { headers: { "Content-Type": "multipart/form-data" } })
      .then((r) => r.data);
  },
};

// ── Examples ──────────────────────────────────────────────────────────────────

export const examplesApi = {
  list: (track?: string, company?: string, seniority?: string): Promise<ExampleResume[]> => {
    const params: Record<string, string> = {};
    if (track) params.track = track;
    if (company) params.company = company;
    if (seniority) params.seniority = seniority;
    return apiClient.get("/examples", { params }).then((r) => r.data);
  },
};

// ── Interviews ────────────────────────────────────────────────────────────────

export const interviewsApi = {
  listCompanies: (careerTrack?: string): Promise<InterviewCompany[]> => {
    const params: Record<string, string> = {};
    if (careerTrack) params.career_track = careerTrack;
    return apiClient.get("/interviews/companies", { params }).then((r) => r.data);
  },

  getCompany: (
    company: string,
    careerTrack?: string,
    limit = 20,
    offset = 0
  ): Promise<InterviewCompanyPage> => {
    const params: Record<string, string | number> = { limit, offset };
    if (careerTrack) params.career_track = careerTrack;
    return apiClient.get(`/interviews/companies/${encodeURIComponent(company)}`, { params }).then((r) => r.data);
  },

  getQuestion: (id: string): Promise<InterviewQuestion> =>
    apiClient.get(`/interviews/questions/${id}`).then((r) => r.data),

  revealQuestionSolution: (id: string): Promise<InterviewQuestion> =>
    apiClient.post(`/interviews/questions/${id}/reveal-solution`).then((r) => r.data),

  search: (query: string, careerTrack?: string, signal?: AbortSignal): Promise<InterviewSearchResponse> => {
    const params: Record<string, string> = {};
    if (careerTrack) params.career_track = careerTrack;
    return apiClient
      .post("/interviews/search", null, { params: { query, ...params }, signal })
      .then((r) => r.data);
  },

  getTrending: (careerTrack?: string, limit = 12): Promise<TrendingResponse> => {
    const params: Record<string, string | number> = { limit };
    if (careerTrack) params.career_track = careerTrack;
    return apiClient.get("/interviews/trending", { params }).then((r) => r.data);
  },

  getFeed: (
    filters: QuestionFeedFilters,
    page = 1,
    limit = 24,
    signal?: AbortSignal
  ): Promise<QuestionFeedPage> =>
    apiClient
      .get("/interviews/feed", { params: { ...filters, page, limit }, signal })
      .then((r) => r.data),

  getCompanyStats: (company: string, careerTrack?: string): Promise<CompanyStats> => {
    const params: Record<string, string> = {};
    if (careerTrack) params.career_track = careerTrack;
    return apiClient.get(`/interviews/companies/${encodeURIComponent(company)}/stats`, { params }).then((r) => r.data);
  },

  getSimilarQuestions: (questionId: string, limit = 5): Promise<SimilarResponse> =>
    apiClient.get(`/interviews/questions/${questionId}/similar`, { params: { limit } }).then((r) => r.data),

  // ── Structured questions ──────────────────────────────────────────────────

  listStructured: (
    page = 1,
    limit = 24,
    filters?: {
      company?: string;
      type?: string;
      difficulty?: string;
      career_track?: string;
    }
  ): Promise<StructuredQuestionList> => {
    const params: Record<string, string | number> = { page, limit };
    if (filters?.company) params.company = filters.company;
    if (filters?.type) params.type = filters.type;
    if (filters?.difficulty) params.difficulty = filters.difficulty;
    if (filters?.career_track) params.career_track = filters.career_track;
    return apiClient.get("/interviews/structured", { params }).then((r) => r.data);
  },

  getStructured: (id: string): Promise<StructuredQuestion> =>
    apiClient.get(`/interviews/structured/${id}`).then((r) => r.data),

  revealStructuredSolution: (id: string): Promise<StructuredQuestion> =>
    apiClient.post(`/interviews/structured/${id}/reveal-solution`).then((r) => r.data),

  searchStructured: (
    query: string,
    filters?: { company?: string; type?: string; difficulty?: string },
    signal?: AbortSignal
  ): Promise<StructuredQuestionSearchResponse> => {
    const params: Record<string, string> = { query };
    if (filters?.company) params.company = filters.company;
    if (filters?.type) params.type = filters.type;
    if (filters?.difficulty) params.difficulty = filters.difficulty;
    return apiClient.post("/interviews/structured/search", null, { params, signal }).then((r) => r.data);
  },

  getStructuredSimilar: (questionId: string, limit = 5): Promise<StructuredQuestionSimilarResponse> =>
    apiClient.get(`/interviews/structured/${questionId}/similar`, { params: { limit } }).then((r) => r.data),

  getStructuredStats: (): Promise<StructuredQuestionStats> =>
    apiClient.get("/interviews/structured/stats").then((r) => r.data),

  access: (): Promise<{ unlocked: boolean; level: string; tier: string | null; has_contributed: boolean; free_limit: number | null; daily_detail_limit: number | null }> =>
    apiClient.get("/interviews/access").then((r) => r.data),

  contributeQuestions: (
    form: FormData
  ): Promise<{ verified: boolean; pending: boolean; reasons: string[]; unlocked: boolean }> =>
    apiClient.post("/interviews/contribute-questions", form).then((r) => r.data),

  getCompanyMeta: (name: string): Promise<CompanyMeta> =>
    apiClient.get(`/interviews/company-meta/${encodeURIComponent(name)}`).then((r) => r.data),
};

// ── Profile ───────────────────────────────────────────────────────────────────

export const profileApi = {
  get: (): Promise<UserProfileRead> =>
    apiClient.get("/profile").then((r) => r.data),

  update: (body: UserProfileUpdate): Promise<UserProfileRead> =>
    apiClient.patch("/profile", body).then((r) => r.data),
};

// ── Learning ──────────────────────────────────────────────────────────────────

export const learningApi = {
  listTracks: (): Promise<LearningTrackRead[]> =>
    apiClient.get("/learning/tracks").then((r) => r.data),

  getTrack: (slug: string): Promise<TrackDetailRead> =>
    apiClient.get(`/learning/tracks/${slug}`).then((r) => r.data),

  getModule: (slug: string): Promise<LearningModuleRead> =>
    apiClient.get(`/learning/modules/${slug}`).then((r) => r.data),

  getLesson: (slug: string, module_slug?: string): Promise<LearningLessonRead> =>
    apiClient.get(`/learning/lessons/${slug}`, { params: { module_slug } }).then((r) => r.data),

  completeLesson: (slug: string): Promise<{ status: string }> =>
    apiClient.post(`/learning/lessons/${slug}/complete`).then((r) => r.data),

  getProgress: (): Promise<UserProgressSummary> =>
    apiClient.get("/learning/progress").then((r) => r.data),
};

// ── Practice ──────────────────────────────────────────────────────────────────

export const practiceApi = {
  listProblems: (
    trackSlug?: string,
    difficulty?: string,
    order: "default" | "random" = "default",
    seed?: string
  ): Promise<PracticeProblemRead[]> => {
    const params: Record<string, string> = {};
    if (trackSlug) params.track_slug = trackSlug;
    if (difficulty) params.difficulty = difficulty;
    if (order === "random") {
      params.order = "random";
      // Same seed, same shuffle: a refetch must not move the list mid-problem.
      if (seed) params.seed = seed;
    }
    return apiClient.get("/practice/problems", { params }).then((r) => r.data);
  },

  getProblem: (id: string): Promise<PracticeProblemDetail> =>
    apiClient.get(`/practice/problems/${id}`).then((r) => r.data),

  revealSolution: (id: string): Promise<PracticeProblemDetail> =>
    apiClient.post(`/practice/problems/${id}/reveal-solution`).then((r) => r.data),

  getSubmissions: (): Promise<PracticeSubmissionRead[]> =>
    apiClient.get("/practice/submissions").then((r) => r.data),
};

// ── Jobs ──────────────────────────────────────────────────────────────────────

export const jobsApi = {
  list: (params: JobBoardQuery): Promise<JobBoardPage> =>
    apiClient.get("/jobs/", { params }).then((r) => r.data),

  get: (id: string): Promise<JobBoardItem> =>
    apiClient.get(`/jobs/${id}`).then((r) => r.data),
};

// ── KB Insights ───────────────────────────────────────────────────────────────

export const kbApi = {
  getInsights: (company: string, track?: string, limit = 20): Promise<KBInsightsResponse> => {
    const params: Record<string, string | number> = { company, limit };
    if (track) params.track = track;
    return apiClient.get("/kb/insights", { params }).then((r) => r.data);
  },
};

// ── Billing ──────────────────────────────────────────────────────────────────

export const billingApi = {
  getBalance: (): Promise<BalanceResponse> =>
    apiClient.get("/billing/balance").then((r) => r.data),

  getPlans: (): Promise<BillingPlan[]> =>
    apiClient.get("/billing/plans").then((r) => r.data),

  getTiers: (market?: Market, method?: PaymentMethod): Promise<SubscriptionTier[]> =>
    apiClient
      .get<SubscriptionTier[] | { beta: boolean; tiers: SubscriptionTier[] }>("/billing/tiers", {
        params: { ...(market ? { market } : {}), ...(method ? { method } : {}) },
      })
      // Older API builds return a bare array; newer ones wrap it with the beta flag.
      .then((r) => (Array.isArray(r.data) ? r.data : r.data.tiers)),

  getMarket: (market?: Market, method?: PaymentMethod): Promise<MarketInfo> =>
    apiClient
      .get("/billing/market", {
        params: { ...(market ? { market } : {}), ...(method ? { method } : {}) },
      })
      .then((r) => r.data),

  setMarket: (market: Market): Promise<MarketInfo> =>
    apiClient.put("/billing/market", { market }).then((r) => r.data),

  getCosts: (): Promise<CreditCost[]> =>
    apiClient.get("/billing/costs").then((r) => r.data),

  checkout: (planId: string): Promise<CheckoutResponse> =>
    apiClient
      .post("/billing/checkout", {
        plan_id: planId,
        success_url: `${window.location.origin}/billing?success=true`,
        cancel_url: `${window.location.origin}/billing?canceled=true`,
      })
      .then((r) => r.data),

  // ── Dodo (international cards and wallets, USD) ─────────────────────────

  getDodoPlans: (): Promise<BillingPlan[]> =>
    apiClient.get("/billing/dodo/plans").then((r) => r.data),

  dodoCheckout: (planId: string): Promise<CheckoutResponse> =>
    apiClient
      .post("/billing/dodo/checkout", {
        plan_id: planId,
        success_url: `${window.location.origin}/billing?success=true`,
        cancel_url: `${window.location.origin}/billing?canceled=true`,
      })
      .then((r) => r.data),

  dodoPortal: (): Promise<{ url: string }> =>
    apiClient.post("/billing/dodo/portal").then((r) => r.data),

  // ── SePay (Vietnam bank transfer) ────────────────────────────────────────

  getSePayPlans: (market?: Market): Promise<SePayPlan[]> =>
    apiClient.get("/billing/sepay/plans", { params: market ? { market } : {} }).then((r) => r.data),

  sepayCheckout: (planId: string): Promise<SePayCheckoutResponse> =>
    apiClient.post("/billing/sepay/checkout", { plan_id: planId }).then((r) => r.data),

  sepayPaymentStatus: (paymentCode: string): Promise<SePayStatusResponse> =>
    apiClient.get(`/billing/sepay/status/${paymentCode}`).then((r) => r.data),

  // ── PayOS (Vietnam QR / wallet) ─────────────────────────────────────────

  getPayOSPlans: (): Promise<PayOSPlan[]> =>
    apiClient.get("/billing/payos/plans").then((r) => r.data),

  payosCheckout: (planId: string): Promise<PayOSCheckoutResponse> =>
    apiClient
      .post("/billing/payos/checkout", {
        plan_id: planId,
        success_url: `${window.location.origin}/billing?success=true`,
        cancel_url: `${window.location.origin}/billing?canceled=true`,
      })
      .then((r) => r.data),

  payosPaymentStatus: (orderCode: string): Promise<PayOSStatusResponse> =>
    apiClient.get(`/billing/payos/status/${orderCode}`).then((r) => r.data),
};

// ── Resume profiles (resumes.fyi-style Explore gallery) ─────────────────────

function rpParams(query: ResumeQuery): string {
  const p = new URLSearchParams();
  Object.entries(query).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
  });
  return p.toString();
}

export const resumeProfilesApi = {
  list: (query: ResumeQuery): Promise<ResumeCardPage> =>
    apiClient.get(`/resume-profiles?${rpParams(query)}`).then((r) => r.data),
  filters: (): Promise<ResumeFilters> =>
    apiClient.get("/resume-profiles/filters").then((r) => r.data),
  access: (): Promise<ResumeAccess> =>
    apiClient.get("/resume-profiles/access").then((r) => r.data),
  contribute: (form: FormData): Promise<ContributeResult> =>
    apiClient.post("/resume-profiles/contribute", form).then((r) => r.data),
  get: (id: string): Promise<ResumeDetail> =>
    apiClient.get(`/resume-profiles/${id}`).then((r) => r.data),
};

// ── Export (LaTeX / Overleaf, PDF) ───────────────────────────────────────────

export const exportApi = {
  /** Compile a resume to LaTeX source (.tex) for download or Overleaf. */
  latex: (resumeId: string, template?: TemplateId): Promise<string> =>
    apiClient
      .post("/export/latex", { resume_id: resumeId, template }, { responseType: "text" })
      .then((r) => r.data as string),
  /** Compile a resume to a PDF blob. */
  pdf: (resumeId: string, template?: TemplateId): Promise<Blob> =>
    apiClient
      .post("/export/pdf", { resume_id: resumeId, template }, { responseType: "blob" })
      .then((r) => r.data as Blob),
  /** Build a Word file in the Harvard bullet-point or accessible layout. */
  docx: (resumeId: string, style: DocxStyle): Promise<Blob> =>
    apiClient
      .post("/export/docx", { resume_id: resumeId, style }, { responseType: "blob" })
      .then((r) => r.data as Blob),
};

// ── LinkedIn import ──────────────────────────────────────────────────────────
export interface LinkedInPosition {
  title: string;
  company: string;
  dates: string;
  location: string;
  description: string;
}

export interface LinkedInSchool {
  school: string;
  degree: string;
  dates: string;
}

export interface LinkedInImportedProfile {
  source: "pdf" | "zip";
  name: string;
  headline: string;
  location: string;
  about: string;
  experience: LinkedInPosition[];
  education: LinkedInSchool[];
  skills: string[];
}

export const LINKEDIN_FILE_ACCEPT = ".pdf,.zip,application/pdf,application/zip,application/x-zip-compressed";

export const linkedinApi = {
  /** Parse a LinkedIn Save-to-PDF profile or data-export ZIP. No AI call, no charge. */
  importProfile: (file: File): Promise<LinkedInImportedProfile> => {
    const form = new FormData();
    form.append("file", file);
    return apiClient
      .post("/linkedin/import", form, { headers: { "Content-Type": "multipart/form-data" } })
      .then((r) => r.data);
  },
};

// ── Admin (contribution review) ──────────────────────────────────────────────
export interface AdminContribution {
  id: string;
  user_id: string | null;
  submitter_email: string | null;
  kind: string;
  claimed_name: string | null;
  claimed_company: string | null;
  has_resume_file: boolean;
  has_screenshot: boolean;
  status: string;
  ai_verified: boolean;
  ai_reasons: string[];
  ai_extracted: Record<string, unknown> | null;
  submitted_questions: string | null;
  role: string | null;
  matched_company: string | null;
  created_at: string | null;
  submitter_unlocked: boolean;
}

export interface AdminContributionPage {
  total: number;
  limit: number;
  offset: number;
  items: AdminContribution[];
  counts: Record<string, number>;
}

export interface AdminRetention {
  tracking_since: string | null;
  dau: number;
  wau: number;
  mau: number;
  actions_30d: Record<"visit" | "practice" | "mock" | "export", { users: number; total: number }>;
  cohorts: { week: string; signups: number; activated: number; returned_week1: number | null; returned_month1: number | null }[];
}

export const adminApi = {
  retention: (weeks = 8): Promise<AdminRetention> =>
    apiClient.get("/admin/retention", { params: { weeks } }).then((r) => r.data),
  me: (): Promise<{
    is_admin: boolean;
    can_review_contributions: boolean;
    roles: { role: string; scope: string }[];
    email: string;
  }> =>
    apiClient.get("/admin/me").then((r) => r.data),
  listContributions: (filters?: { kind?: string; status?: string; limit?: number; offset?: number }): Promise<AdminContributionPage> => {
    const params: Record<string, string | number> = {};
    if (filters?.kind) params.kind = filters.kind;
    if (filters?.status) params.status = filters.status;
    if (filters?.limit) params.limit = filters.limit;
    if (filters?.offset) params.offset = filters.offset;
    return apiClient.get("/admin/contributions", { params }).then((r) => r.data);
  },
  review: (id: string, action: "approve" | "reject"): Promise<{ id: string; status: string }> =>
    apiClient.post(`/admin/contributions/${id}/review`, { action }).then((r) => r.data),
  listUsers: (filters: AdminUserFilters = {}): Promise<AdminUserPage> => {
    const params: Record<string, string | number> = {};
    if (filters.q) params.q = filters.q;
    if (filters.role) params.role = filters.role;
    if (filters.tier) params.tier = filters.tier;
    if (filters.talent_pool) params.talent_pool = "true";
    if (filters.limit) params.limit = filters.limit;
    if (filters.offset) params.offset = filters.offset;
    return apiClient.get("/admin/users", { params }).then((r) => r.data);
  },
  updateUser: (userId: string, patch: AdminUserPatch): Promise<AdminUser> =>
    apiClient.patch(`/admin/users/${userId}`, patch).then((r) => r.data),
  grantRole: (userId: string, role: AdminRole, scope = ""): Promise<{ granted: boolean }> =>
    apiClient.post(`/admin/users/${userId}/roles`, { role, scope }).then((r) => r.data),
  revokeRole: (userId: string, role: AdminRole, scope = ""): Promise<{ revoked: boolean }> =>
    apiClient.delete(`/admin/users/${userId}/roles/${role}`, { params: { scope } }).then((r) => r.data),
  listBans: (): Promise<AdminBan[]> => apiClient.get("/admin/abuse/bans").then((r) => r.data),
  createBan: (body: { subject: string; reason: string; duration_minutes?: number; permanent?: boolean }): Promise<AdminBan> =>
    apiClient.post("/admin/abuse/bans", body).then((r) => r.data),
  liftBan: (id: string): Promise<{ id: string; unbanned: boolean }> =>
    apiClient.delete(`/admin/abuse/bans/${id}`).then((r) => r.data),
  listFeedback: (status?: FeedbackStatus): Promise<{ items: AdminFeedback[]; counts: Record<FeedbackStatus, number> }> =>
    apiClient.get("/admin/feedback", { params: status ? { status, limit: 100 } : { limit: 100 } }).then((r) => r.data),
  setFeedbackStatus: (id: string, status: FeedbackStatus): Promise<{ id: string; status: FeedbackStatus }> =>
    apiClient.post(`/admin/feedback/${id}/status`, { status }).then((r) => r.data),
};

// ── Admin (users, roles, bans, feedback) ─────────────────────────────────────
export type AdminRole =
  | "admin"
  | "content_moderator"
  | "data_moderator"
  | "pillar_expert"
  | "pathwise_team"
  | "pathwise_mentor";

export type UserTierValue = "free" | "pathwise" | "pro" | "team" | "max";

/** "grant" rows live in user_roles; "is_admin" and "env" (ADMIN_EMAILS) are legacy admin sources. */
export type RoleSource = "grant" | "is_admin" | "env";

export interface RoleGrant {
  role: string;
  scope: string;
  source: RoleSource;
  granted_by: string | null;
  granted_at: string | null;
}

export interface AdminUser {
  id: string;
  email: string;
  name: string | null;
  tier: UserTierValue;
  tier_expires_at: string | null;
  access_level: string;
  credits_remaining: number;
  points_lifetime: number;
  has_contributed: boolean;
  is_admin: boolean;
  banned: boolean;
  created_at: string | null;
  roles: RoleGrant[];
}

export interface AdminUserPage {
  items: AdminUser[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminUserFilters {
  q?: string;
  role?: AdminRole | "";
  tier?: UserTierValue | "";
  talent_pool?: boolean;
  limit?: number;
  offset?: number;
}

/** Credits: send either an absolute `credits` balance or a signed `credits_delta`. */
export interface AdminUserPatch {
  tier?: UserTierValue;
  tier_expires_at?: string | null;
  is_admin?: boolean;
  credits?: number;
  credits_delta?: number;
  note?: string;
}

export interface AdminBan {
  id: string;
  subject: string;
  reason: string;
  strikes: number;
  banned_until: string | null;
  permanent: boolean;
  last_path: string | null;
  last_user_agent: string | null;
  created_at: string | null;
  updated_at: string | null;
}

export type FeedbackStatus = "new" | "read" | "resolved";

export interface AdminFeedback {
  id: string;
  user_id: string | null;
  email: string | null;
  category: string;
  message: string;
  page_url: string | null;
  locale: string | null;
  user_agent: string | null;
  status: FeedbackStatus;
  created_at: string | null;
}

// ── Solution review (pillar experts, content moderators, admins) ─────────────
export type ReviewStatus = "ai_pending_review" | "expert_approved" | "rejected";

export interface SolutionReviewItem extends Omit<QuestionSolution, "status"> {
  status: ReviewStatus;
  source_table: string;
  source_id: string;
  question_title: string | null;
  career_track: string | null;
  generated_by: string | null;
  vault_refs: string[];
  created_at: string | null;
}

export interface SolutionReviewPage {
  total: number;
  limit: number;
  offset: number;
  items: SolutionReviewItem[];
}

export type SolutionEdit = Partial<
  Pick<SolutionReviewItem, "approach" | "solution_md" | "complexity" | "pitfalls" | "follow_ups" | "language">
>;

export const solutionReviewApi = {
  queue: (filters: { status?: ReviewStatus; source_table?: string; limit?: number; offset?: number }): Promise<SolutionReviewPage> => {
    const params: Record<string, string | number> = {};
    if (filters.status) params.status = filters.status;
    if (filters.source_table) params.source_table = filters.source_table;
    if (filters.limit) params.limit = filters.limit;
    if (filters.offset) params.offset = filters.offset;
    return apiClient.get("/solutions/review-queue", { params }).then((r) => r.data);
  },
  approve: (id: string): Promise<{ id: string; status: ReviewStatus }> =>
    apiClient.post(`/solutions/${id}/approve`).then((r) => r.data),
  reject: (id: string): Promise<{ id: string; status: ReviewStatus }> =>
    apiClient.post(`/solutions/${id}/reject`).then((r) => r.data),
  edit: (id: string, changes: SolutionEdit): Promise<SolutionReviewItem> =>
    apiClient.patch(`/solutions/${id}`, changes).then((r) => r.data),
};

// ── Streaming SSE helper ─────────────────────────────────────────────────────

export async function* streamAI(
  endpoint: string,
  body: Record<string, unknown>,
  token?: string
): AsyncGenerator<string> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };

  // Dev-mode bypass
  if (process.env.NODE_ENV === "development" && BASE.includes("localhost")) {
    headers.Authorization = "Bearer dev";
  } else if (token) {
    headers.Authorization = `Bearer ${token}`;
  }

  const resp = await fetch(`${BASE}${endpoint}`, {
    method: "POST",
    headers,
    body: JSON.stringify(body),
  });

  try {
    if (resp.status === 403) {
      const detail = await resp
        .clone()
        .json()
        .then((b: { detail?: unknown }) => b?.detail)
        .catch(() => undefined);
      if (detail === AI_CONSENT_REQUIRED) {
        requestAiConsent();
        throw new Error(translate(cookieLocale(), "api.aiConsent"));
      }
      if (detail === CONSENT_REQUIRED) {
        requestSignupConsent();
        throw new Error(translate(cookieLocale(), "api.signupConsent"));
      }
    }
    if (!resp.ok || !resp.body) throw new Error(translate(cookieLocale(), "api.aiFailed", { status: resp.status }));

    const reader = resp.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      const lines = buffer.split("\n\n");
      buffer = lines.pop() ?? "";
      for (const line of lines) {
        if (line.startsWith("data: ")) {
          const payload = line.slice(6).trim();
          if (payload === "[DONE]") return;
          yield payload;
        }
      }
    }
  } finally {
    notifyCreditsChanged();
  }
}

export const mockInterviewApi = {
  listTracks: (): Promise<MockInterviewTrackCard[]> =>
    apiClient.get("/mock-interview/tracks").then((r) => r.data),

  listProblems: (
    trackSlug: string,
    order: "default" | "random" = "default",
    seed?: string
  ): Promise<MockInterviewProblem[]> =>
    apiClient
      .get(`/mock-interview/tracks/${trackSlug}/problems`, {
        // Same seed, same shuffle: a refetch must not reorder the list.
        params: order === "random" ? { order: "random", ...(seed ? { seed } : {}) } : {},
      })
      .then((r) => r.data),

  listPhases: (trackSlug: string): Promise<MockInterviewPhase[]> =>
    apiClient
      .get(`/mock-interview/tracks/${trackSlug}/phases`)
      .then((r) => r.data),

  createSession: (problemIdOrSlug: string): Promise<MockInterviewSession> => {
    // If it looks like a UUID, send as problem_id; otherwise send as slug.
    const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
    const body = UUID_RE.test(problemIdOrSlug)
      ? { problem_id: problemIdOrSlug }
      : { problem_slug: problemIdOrSlug };
    return apiClient.post("/mock-interview/sessions", body).then((r) => r.data);
  },

  getSession: (sessionId: string): Promise<MockInterviewSession> =>
    apiClient.get(`/mock-interview/sessions/${sessionId}`).then((r) => r.data),

  listSessions: (): Promise<MockInterviewSession[]> =>
    apiClient.get("/mock-interview/sessions").then((r) => r.data),

  submitPhase: (
    sessionId: string,
    phaseKey: string,
    answer: string
  ): Promise<MockInterviewPhaseAnswer> =>
    apiClient
      .post(
        `/mock-interview/sessions/${sessionId}/phases/${phaseKey}/submit`,
        { answer }
      )
      .then((r) => r.data),

  ask: (
    sessionId: string,
    message: string,
    phaseKey: string | null
  ): Promise<{ reply: string }> =>
    apiClient
      .post(`/mock-interview/sessions/${sessionId}/ask`, {
        message,
        phase_key: phaseKey,
      })
      .then((r) => r.data),

  complete: (sessionId: string): Promise<MockInterviewSession> =>
    apiClient
      .post(`/mock-interview/sessions/${sessionId}/complete`)
      .then((r) => r.data),

  tailoredPlan: (body: {
    job_description: string;
    resume_id?: string | null;
    question_count?: number;
  }): Promise<TailoredMockPlan> =>
    apiClient.post("/mock-interview/tailored", body).then((r) => r.data),

  gradeTailored: (body: {
    job_description: string;
    question: string;
    good_answer_covers: string[];
    answer: string;
  }): Promise<TailoredMockFeedback> =>
    apiClient.post("/mock-interview/tailored/grade", body).then((r) => r.data),
};

export interface TailoredMockQuestion {
  key: string;
  kind: "behavioral" | "technical" | "role_fit" | "motivation";
  question: string;
  good_answer_covers: string[];
  minutes: number;
}

export interface TailoredMockPlan {
  role_title: string;
  company: string | null;
  focus_areas: string[];
  questions: TailoredMockQuestion[];
}

export interface TailoredMockFeedback {
  score: number;
  strengths: string[];
  gaps: string[];
  suggestion: string;
}

// ── Job Search (v5: applications, outreach, projects) ───────────────────────

export const jobSearchApi = {
  // Applications
  listApplications: (): Promise<JobApplication[]> =>
    apiClient.get("/jobsearch/applications").then((r) => r.data),

  getApplication: (id: string): Promise<JobApplication> =>
    apiClient.get(`/jobsearch/applications/${id}`).then((r) => r.data),

  createApplication: (body: ApplicationCreate): Promise<JobApplication> =>
    apiClient.post("/jobsearch/applications", body).then((r) => r.data),

  updateApplication: (
    id: string,
    body: ApplicationUpdate
  ): Promise<JobApplication> =>
    apiClient.patch(`/jobsearch/applications/${id}`, body).then((r) => r.data),

  deleteApplication: (id: string): Promise<void> =>
    apiClient.delete(`/jobsearch/applications/${id}`).then(() => undefined),

  funnel: (): Promise<FunnelStats> =>
    apiClient.get("/jobsearch/applications/_stats/funnel").then((r) => r.data),

  // Outreach
  generateOutreach: (
    body: OutreachGenerateRequest
  ): Promise<{ variants: OutreachVariant[] }> =>
    apiClient.post("/jobsearch/outreach/generate", body).then((r) => r.data),

  // Projects
  listProjects: (): Promise<ProjectIdea[]> =>
    apiClient.get("/jobsearch/projects").then((r) => r.data),

  getProject: (slug: string): Promise<ProjectIdea> =>
    apiClient.get(`/jobsearch/projects/${slug}`).then((r) => r.data),

  brainstormProject: (body: {
    target_role: string;
    current_skills?: string[];
    interests?: string;
    time_budget_weeks?: number;
  }): Promise<ProjectBrainstormResponse> =>
    apiClient.post("/jobsearch/projects/brainstorm", body).then((r) => r.data),
};

// ── v6 Library: OAs / Resources / Jobs / Company prep ───────────────────────

export interface OAListItem {
  id: string;
  slug: string;
  company: string;
  title: string;
  platform: string | null;
  time_limit_minutes: number | null;
  num_problems: number | null;
  difficulty: string | null;
  format?: string | null;
  topics?: unknown[];
}

export interface OADetail extends OAListItem {
  career_track: string;
  body: string;
  topics: unknown[];
  tips: string | null;
  solution?: QuestionSolution | null;
  /** Null when the OA has no worked solution. */
  solution_reveal?: SolutionRevealState | null;
}

export interface ResourceItem {
  id: string;
  slug: string;
  resource_type: string;
  title: string;
  organization: string | null;
  description: string;
  url: string | null;
  h1b_count_2024: number | null;
  h1b_approval_rate: number | null;
  is_cap_exempt: boolean | null;
  sponsors_h1b: boolean | null;
  tags: string[];
  career_tracks: string[];
  structured?: {
    summary: string;
    companies: { name: string; count: number | null; domain: string | null }[];
    links: { label: string; url: string; domain: string | null }[];
  } | null;
  stage?: string | null;
  is_affiliate?: boolean;
  last_verified_at?: string | null;
}

export interface JobPostingItem {
  id: string;
  company: string;
  role: string;
  location: string | null;
  is_remote: boolean;
  sponsors_h1b: boolean;
  is_cap_exempt: boolean;
  career_track: string;
  level: string | null;
  season: string | null;
  salary_min: number | null;
  salary_max: number | null;
  apply_url: string;
  posted_at: string;
  description_snippet: string | null;
  tags: string[];
}

export interface CompanyPrep {
  id: string;
  company: string;
  career_track: string;
  interview_rounds: Array<{ title: string; summary: string }>;
  what_they_value: string | null;
  common_questions: Array<{
    q: string;
    stage?: string;
    insight?: string;
    solution?: QuestionSolution | null;
  }>;
  prep_tips: string | null;
  /** Free tiers receive only the leading sections of `body`; the rest is withheld server-side. */
  body_locked?: boolean;
  body_sections_visible?: number | null;
  body_sections_total?: number | null;
  body: string;
}

export interface CompanyPrepSummary {
  company: string;
  label: string;
  source: string;
  has_interview_rounds: boolean;
  common_question_count: number;
}

export const libraryApi = {
  listOAs: (params: { company?: string; difficulty?: string; q?: string; limit?: number } = {}): Promise<OAListItem[]> =>
    apiClient.get("/library/oas", { params }).then((r) => r.data),
  listOACompanies: (): Promise<Array<{ company: string; count: number }>> =>
    apiClient.get("/library/oas/companies").then((r) => r.data),
  getOA: (slug: string): Promise<OADetail> =>
    apiClient.get(`/library/oas/${slug}`).then((r) => r.data),
  revealOASolution: (slug: string): Promise<OADetail> =>
    apiClient.post(`/library/oas/${slug}/reveal-solution`).then((r) => r.data),
  /** OA list plus the unpaginated total and the count hidden by the caller's access level. */
  listOAsPage: (
    params: { company?: string; difficulty?: string; q?: string; limit?: number } = {}
  ): Promise<{ items: OAListItem[]; total: number; locked: number }> =>
    apiClient.get("/library/oas", { params }).then((r) => ({
      items: r.data,
      total: Number(r.headers["x-total-count"] ?? r.data.length),
      locked: Number(r.headers["x-locked-count"] ?? 0),
    })),

  listResources: (
    params: {
      resource_type?: string;
      sponsors_h1b?: boolean;
      cap_exempt?: boolean;
      career_track?: string;
      market?: string;
      q?: string;
      limit?: number;
    } = {}
  ): Promise<ResourceItem[]> => apiClient.get("/library/resources", { params }).then((r) => r.data),

  listJobs: (
    params: {
      company?: string;
      career_track?: string;
      level?: string;
      sponsors_h1b?: boolean;
      is_remote?: boolean;
      cap_exempt?: boolean;
      market?: string;
      q?: string;
      limit?: number;
    } = {}
  ): Promise<JobPostingItem[]> => apiClient.get("/library/jobs", { params }).then((r) => r.data),

  /**
   * Same endpoint, but returns the unpaginated total from `X-Total-Count`
   * alongside the page. The board needs the total to say "120 of 6,666"; the
   * plain `listJobs` above keeps its bare-array contract for callers that only
   * want rows.
   */
  listJobsPage: (
    params: {
      company?: string;
      career_track?: string;
      level?: string;
      sponsors_h1b?: boolean;
      is_remote?: boolean;
      cap_exempt?: boolean;
      market?: string;
      q?: string;
      limit?: number;
      offset?: number;
    } = {}
  ): Promise<{ items: JobPostingItem[]; total: number }> =>
    apiClient.get("/library/jobs", { params }).then((r) => ({
      items: r.data,
      total: Number(r.headers["x-total-count"] ?? r.data.length),
    })),

  // Guide keys can contain "/", so they travel as a query param rather than in the path.
  getCompanyPrep: (company: string, guide?: string): Promise<CompanyPrep> =>
    apiClient
      .get(`/library/companies/${encodeURIComponent(company)}/prep`, {
        params: guide ? { guide } : undefined,
      })
      .then((r) => r.data),
  listCompanyPrepGuides: (name: string): Promise<CompanyPrepSummary[]> =>
    apiClient.get(`/library/companies/${encodeURIComponent(name)}/prep-guides`).then((r) => r.data),
  listCompaniesWithPrep: (): Promise<CompanyPrepSummary[]> =>
    apiClient.get("/library/companies-with-prep").then((r) => r.data),
};

/** Public newsletter endpoints. Unauthenticated: these are reached from a
 *  footer form and from links inside email, so no session is involved. */
export const newsletterApi = {
  subscribe: (body: {
    email: string;
    source?: string;
    career_track?: string;
  }): Promise<{ status: string; message: string }> =>
    apiClient.post("/newsletter/subscribe", body).then((r) => r.data),
};

export type FeedbackCategory = "bug" | "idea" | "content" | "other" | "sales";

export interface FeedbackSubmission {
  message: string;
  category: FeedbackCategory;
  email?: string;
  page_url?: string;
  locale?: "en" | "vi";
  /** Honeypot; the backend rejects non-empty values. Real users never see the field. */
  website?: string;
}

/** Auth is optional; the shared client attaches the session token when signed in. */
export const feedbackApi = {
  submit: (body: FeedbackSubmission): Promise<{ ok: boolean }> =>
    apiClient.post("/feedback", { ...body, website: body.website ?? "" }).then((r) => r.data),
};
