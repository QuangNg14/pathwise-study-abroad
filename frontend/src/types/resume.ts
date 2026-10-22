// Mirror the backend Pydantic schemas — keep in sync with backend/app/schemas/resume.py

export type CareerTrack = "swe_data" | "finance" | "undetected";
export type TemplateId = "jakes" | "sb2nov" | "engineeringresumes";
export type DocxStyle = "harvard" | "accessible";
export type SectionType =
  | "summary"
  | "experience"
  | "education"
  | "projects"
  | "skills"
  | "certifications"
  | "custom";

export interface Bullet {
  id: string;
  text: string;
  ai_suggestions: string[];
  has_metric: boolean;
  strength_score: number | null;
}

export interface SectionItem {
  id: string;
  raw_content: string;
  bullets: Bullet[];
  metadata: Record<string, unknown>;
}

export interface Section {
  id: string;
  type: SectionType;
  title: string;
  visible: boolean;
  order: number;
  items: SectionItem[];
}

export interface ResumeSummary {
  id: string;
  title: string;
  career_track: CareerTrack;
  template_id: TemplateId;
  ats_score: number | null;
  version: number;
  created_at: string;
  updated_at: string;
  focus?: string | null;
  top_skills?: string[];
}

export interface Resume extends ResumeSummary {
  target_jd: string | null;
  sections: Section[];
}

export interface ResumeCreate {
  title?: string;
  career_track: CareerTrack;
  template_id?: TemplateId;
}

export interface ResumeUpdate {
  title?: string;
  sections?: Section[];
  target_jd?: string | null;
  template_id?: TemplateId;
}

export interface SnapshotCreate {
  label: string;
}

export interface ResumeSnapshot {
  id: string;
  resume_id: string;
  label: string;
  sections_snapshot: Section[];
  version: number;
  created_at: string;
}

// AI types
export interface BulletRewriteRequest {
  resume_id: string;
  bullet_text: string;
  context?: string;
}

export interface ScoreBreakdown {
  score: number;
  max: number;
  feedback: string;
}

export interface ScoreResult {
  total_score: number;
  breakdown: Record<string, ScoreBreakdown>;
  top_fixes: string[];
}
