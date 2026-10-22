import type { CareerTrack } from "./resume";

export interface EducationEntry {
  institution: string;
  degree: string;
  field_of_study: string;
  graduation_date: string | null;
  gpa: string | null;
}

export type SearchStage = "exploring" | "applying" | "interviewing" | "offer";
export type PrepTimeline = "this_week" | "within_month" | "one_to_three_months" | "no_date";
export type PrepMarket = "us" | "vietnam" | "remote" | "other";

export interface PrepContext {
  search_stage: SearchStage | null;
  timeline: PrepTimeline | null;
  field: string | null;
  markets: PrepMarket[];
}

export interface UserProfileRead {
  id: string;
  user_id: string;
  full_name: string | null;
  current_role: string | null;
  years_experience: number | null;
  career_track: CareerTrack;
  target_roles: string[];
  target_companies: string[];
  education: EducationEntry[];
  skills: string[];
  background_summary: string | null;
  graduation_year: number | null;
  extracted_experiences: unknown[];
  inferred_strengths: unknown[];
  inferred_gaps: unknown[];
  goals: string[] | null;
  linkedin_url: string | null;
  is_job_seeking: boolean | null;
  onboarding_completed: boolean;
  acquisition_completed?: boolean;
  prep_context: PrepContext;
}

export interface UserProfileUpdate {
  full_name?: string;
  current_role?: string;
  years_experience?: number;
  career_track?: CareerTrack;
  target_roles?: string[];
  target_companies?: string[];
  education?: EducationEntry[];
  skills?: string[];
  background_summary?: string;
  graduation_year?: number;
  goals?: string[];
  linkedin_url?: string;
  is_job_seeking?: boolean;
  onboarding_completed?: boolean;
  prep_context?: PrepContext;
}
