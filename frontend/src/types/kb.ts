export interface KBInsight {
  id: string;
  entry_type: "company_insight" | "interview_question" | "oa_question";
  title: string;
  description: string;
  why_it_matters: string;
  difficulty: string;
  target_roles: string[];
  tech_stack: string[];
  career_track: string;
  tier_rank: number | null;
  deadline_window: string | null;
}

export interface KBInsightsResponse {
  company: string;
  total: number;
  insights: KBInsight[];
}
