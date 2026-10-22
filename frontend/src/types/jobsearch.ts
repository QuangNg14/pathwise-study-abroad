// v5: Job search workflow types - applications, outreach, projects.

export const APPLICATION_STATUSES = [
  "wishlist",
  "applied",
  "phone_screen",
  "onsite",
  "offer",
  "rejected",
] as const;
export type ApplicationStatus = (typeof APPLICATION_STATUSES)[number];

export const STATUS_LABEL: Record<ApplicationStatus, string> = {
  wishlist: "Wishlist",
  applied: "Applied",
  phone_screen: "Phone Screen",
  onsite: "Onsite",
  offer: "Offer",
  rejected: "Rejected",
};

export type JobApplication = {
  id: string;
  user_id: string;
  company: string;
  role: string;
  location: string | null;
  jd_url: string | null;
  jd_text: string | null;
  job_posting_url?: string | null;
  status: ApplicationStatus;
  priority: "low" | "normal" | "high";
  applied_at: string | null;
  next_action: string | null;
  next_action_at: string | null;
  contact_name: string | null;
  contact_email: string | null;
  contact_linkedin: string | null;
  notes: string | null;
  resume_snapshot_id: string | null;
  salary_offered: number | null;
  rejected_at: string | null;
  offer_received_at: string | null;
  created_at: string;
  updated_at: string;
};

export type FunnelStats = {
  total: number;
  by_status: Record<string, number>;
  callback_rate: number;
  onsite_rate: number;
  offer_rate: number;
  avg_days_to_callback: number | null;
  avg_days_to_offer: number | null;
  apps_this_week: number;
  apps_last_4_weeks: number;
};

export type ApplicationCreate = {
  company: string;
  role: string;
  location?: string | null;
  jd_url?: string | null;
  jd_text?: string | null;
  status?: ApplicationStatus;
  priority?: "low" | "normal" | "high";
  contact_name?: string | null;
  contact_email?: string | null;
  contact_linkedin?: string | null;
  notes?: string | null;
};

export type ApplicationUpdate = Partial<ApplicationCreate> & {
  applied_at?: string | null;
  next_action?: string | null;
  next_action_at?: string | null;
  resume_snapshot_id?: string | null;
  rejected_at?: string | null;
  offer_received_at?: string | null;
};

// ── Outreach ────────────────────────────────────────────────────────────────

export type OutreachMessageType =
  | "cold_email"
  | "linkedin_referral"
  | "linkedin_cold"
  | "alumni";

export type OutreachVariant = {
  subject: string | null;
  body: string;
  char_count: number;
};

export type OutreachGenerateRequest = {
  message_type: OutreachMessageType;
  target_name: string;
  target_role: string;
  target_company: string;
  your_name: string;
  your_one_liner: string;
  referrer_name?: string | null;
  mutual_context?: string | null;
  tone?: "professional" | "warm" | "direct";
};

// ── Projects ────────────────────────────────────────────────────────────────

export type ProjectIdea = {
  id: string;
  slug: string;
  title: string;
  tagline: string;
  category: string | null;
  difficulty: "easy" | "medium" | "hard";
  estimated_weeks: number | null;
  tech_stack: string[];
  skills_demonstrated: string[];
  target_roles: string[];
  why_impressive: string | null;
  what_youll_build: string | null;
  implementation_outline: string | null;
  resume_bullets: string[];
  github_url: string | null;
  demo_url: string | null;
  video_url: string | null;
  article_url: string | null;
  reference_examples: Array<{ label: string; url: string }>;
};

export type ProjectBrainstormResponse = {
  rationale: string;
  recommended_ids: string[];
  custom_idea: string;
};
