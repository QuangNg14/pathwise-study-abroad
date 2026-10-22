import type { AccessLevel } from "@/types/entitlements";

export interface CompanyChip {
  name: string;
  domain: string | null;
}

/** Server-built card teaser; contact details are scrubbed before it leaves the API. */
export interface ResumePreview {
  headline: string | null;
  bullets: string[];
  skills: string[];
}

export interface ResumeCard {
  id: string;
  candidate_name: string;
  role_display: string;
  level: string;
  university: string | null;
  verified: boolean;
  like_count: number;
  view_count: number;
  /** Work-experience companies (resume content). */
  companies: CompanyChip[];
  /** Companies where the candidate passed interview rounds — used as the card logos. */
  interview_companies: CompanyChip[];
  preview?: ResumePreview | null;
  /** "peek" opens with only the headline, education and first role visible. */
  access?: ResumeAccessMode;
}

export type ResumeAccessMode = "full" | "peek";

export interface ResumeCardPage {
  items: ResumeCard[];
  total: number;
  next_offset: number | null;
  locked?: boolean;
  /** Rows matching the filters that the caller's access level cannot see. */
  locked_count?: number;
  free_limit?: number | null;
}

export interface ResumeWork {
  name: string;
  position: string;
  location?: string;
  date?: string;
  highlights: string[];
}

export interface ResumeEducation {
  institution: string;
  studyType?: string;
  location?: string;
  date?: string;
  highlights: string[];
}

export interface ResumeProject {
  name: string;
  link?: string;
  highlights: string[];
}

export interface ResumeActivity {
  name: string;
  position?: string;
  date?: string;
  highlights: string[];
}

/** Rendering descriptor; validated at runtime by `resolveDisplay`. */
export interface ResumeDisplay {
  v: 1;
  family: "jakes" | "sb2nov" | "engineering" | "word-classic" | "word-plain" | "modern" | "sidebar" | "compact" | "executive";
  font:
    | "cm"
    | "georgia"
    | "garamond"
    | "palatino"
    | "times"
    | "cambria"
    | "book"
    | "calibri"
    | "arial"
    | "helvetica"
    | "verdana"
    | "segoe"
    | "trebuchet"
    | "tahoma";
  align: "center" | "left";
  heading: "caps-rule" | "caps" | "smallcaps-rule" | "bar" | "color" | "underline" | "title-rule";
  bullet: "disc" | "dash" | "square" | "circle" | "arrow";
  dates: "right" | "inline";
  accent: string | null;
  density: "compact" | "normal" | "airy";
  sidebar: "left" | "right" | null;
  order: string[];
}

export interface ResumeJson {
  basics?: { name?: string; profiles?: { network: string; url: string }[] };
  work?: ResumeWork[];
  education?: ResumeEducation[];
  projects?: ResumeProject[];
  activities?: ResumeActivity[];
  meta?: { display?: Partial<ResumeDisplay> };
}

export interface ResumeDetail extends ResumeCard {
  role: string;
  career_track: string;
  skills: string[];
  interview_companies: CompanyChip[];
  resume_json: ResumeJson;
  /** Section names withheld from a peek. */
  locked_sections?: string[];
  required_level?: AccessLevel | null;
}

export interface ResumeFilterOption {
  value: string;
  count: number;
}

export interface ResumeFilters {
  total: number;
  roles: ResumeFilterOption[];
  levels: ResumeFilterOption[];
  universities: ResumeFilterOption[];
  companies: ResumeFilterOption[];
}

export interface ResumeQuery {
  role?: string;
  level?: string;
  track?: string;
  university?: string;
  company?: string;
  verified?: boolean;
  q?: string;
  sort?: string;
  limit?: number;
  offset?: number;
}

export interface ResumeAccess {
  unlocked: boolean;
  level: string;
  tier: string | null;
  has_contributed: boolean;
  free_limit: number | null;
}

export interface ContributeResult {
  verified: boolean;
  reasons: string[];
  unlocked: boolean;
}
