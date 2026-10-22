export const JOB_MARKETS = ["us", "vietnam", "remote", "international"] as const;
export type JobMarket = (typeof JOB_MARKETS)[number];

export const JOB_LEVELS = ["intern", "new_grad", "entry", "mid", "senior"] as const;
export type JobLevel = (typeof JOB_LEVELS)[number];

/** A /jobs board row (job_postings, de-duplicated, newest first). */
export interface JobBoardItem {
  id: string;
  company: string;
  role: string;
  location: string | null;
  /** "unknown" when the posting names no usable place. */
  market: JobMarket | "unknown";
  level: string | null;
  career_track: string;
  is_remote: boolean;
  sponsors_h1b: boolean;
  salary_min: number | null;
  salary_max: number | null;
  apply_url: string;
  posted_at: string;
  description_snippet: string | null;
  posted_days_ago: number;
}

export interface JobBoardPage {
  items: JobBoardItem[];
  total: number;
}

export interface JobBoardQuery {
  q?: string;
  market?: JobMarket;
  level?: string;
  track?: string;
  include_off_target?: boolean;
  limit?: number;
  offset?: number;
}
