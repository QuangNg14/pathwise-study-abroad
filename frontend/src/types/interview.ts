import type { QuestionSolution } from "./solution";

export interface InterviewCompany {
  company: string;
  interview_count: number;
  structured_count?: number;
  career_track: string;
}

export interface InterviewQuestion {
  id: string;
  career_track: string;
  company: string;
  role_category: string | null;
  year_range: string | null;
  interview_stage: string | null;
  sentiment: string | null;
  outcome: string | null;
  body_text: string;
  /** Server-derived: true for Pathwise-authored rows; the thread id itself is never sent. */
  pathwise_authored?: boolean;
  /** Original post; the server only sends absolute http(s) URLs. */
  source_url?: string | null;
  created_at: string | null;
  structured?: QuestionStructured;
  solution_count?: number;
  /** Detail only: generated worked solution, present once revealed. */
  solution?: QuestionSolution | null;
  /** Detail only: null when the question has no worked solution. */
  solution_reveal?: SolutionRevealState | null;
}

export interface SolutionRevealState {
  revealed: boolean;
  unlimited: boolean;
  free_daily: number;
  free_left: number;
  cost: number;
  balance: number;
}

export interface InterviewCompanyPage {
  company: string;
  total: number;
  locked?: boolean;
  locked_count?: number;
  limit_per_company?: number | null;
  interviews: InterviewQuestion[];
}

export interface InterviewSearchResult {
  id: string;
  career_track: string;
  company: string;
  role_category: string | null;
  year_range: string | null;
  interview_stage: string | null;
  body_text: string;
  /** Server-derived: true for Pathwise-authored rows; provenance itself is never sent. */
  pathwise_authored?: boolean;
  created_at: string | null;
  relevance: number;
  structured?: QuestionStructured;
}

export interface InterviewSearchResponse {
  query: string;
  results: InterviewSearchResult[];
}

export interface CompanyStats {
  company: string;
  total_questions: number;
  questions_this_week: number;
  top_roles: string[];
  stage_distribution: Record<string, number>;
  sentiment_breakdown: Record<string, number>;
}

export interface QuestionStructured {
  title: string | null;
  difficulty: string | null;
  frequency: string | null;
  url: string | null;
  topics: string[];
  hints: string[];
  solutions: string[];
  clean_body: string;
  has_structure: boolean;
}

export interface TrendingItem {
  id: string;
  career_track: string;
  company: string;
  role_category: string | null;
  year_range: string | null;
  interview_stage: string | null;
  body_text: string;
  /** Server-derived: true for Pathwise-authored rows; provenance itself is never sent. */
  pathwise_authored?: boolean;
  created_at: string | null;
  trending_score: number;
  structured?: QuestionStructured;
}

export interface TrendingResponse {
  trending: TrendingItem[];
}

export interface SimilarQuestion {
  id: string;
  career_track: string;
  company: string;
  role_category: string | null;
  year_range: string | null;
  interview_stage: string | null;
  body_text: string;
  /** Server-derived: true for Pathwise-authored rows; provenance itself is never sent. */
  pathwise_authored?: boolean;
  created_at: string | null;
  similarity: number;
  structured?: QuestionStructured;
}

export interface SimilarResponse {
  question_id: string;
  similar: SimilarQuestion[];
}

// ── Structured Questions ──────────────────────────────────────────────────────

export interface StructuredQuestion {
  id: string;
  narrative_id: string | null;
  source: string;
  source_question_id: string | null;
  company: string;
  career_track: string;
  question_type: string;
  language: string;
  title: string;
  full_description: string;
  difficulty: string;
  leetcode_number: number;
  hints: string[];
  solutions: string[];
  followups: string[];
  related_topics: string[];
  created_at: string | null;
  /** Present on list rows; hints/solutions are emptied there for callers on a daily detail quota. */
  hint_count?: number;
  solution_count?: number;
  /** Detail only: generated or expert-reviewed worked solution. */
  solution?: QuestionSolution | null;
  /** Detail only: solutions are withheld until revealed. */
  has_solution?: boolean;
  solution_reveal?: SolutionRevealState | null;
}

export type QuestionProvenance = "practice" | "company" | "community";

export interface QuestionFeedItem {
  id: string;
  kind: "experience" | "structured";
  company: string | null;
  career_track: string;
  interview_stage: string | null;
  question_type: string | null;
  difficulty: string | null;
  title: string | null;
  preview: string;
  topics: string[];
  hint_count: number;
  year_range: string | null;
  created_at: string | null;
  pathwise_authored: boolean;
  provenance: QuestionProvenance;
}

export interface QuestionFeedFacet {
  value: string;
  count: number;
}

export interface QuestionFeedFilters {
  stage?: string;
  type?: string;
  difficulty?: string;
  career_track?: string;
  company?: string;
  q?: string;
}

export interface QuestionFeedPage {
  total: number;
  page: number;
  limit: number;
  items: QuestionFeedItem[];
  locked: boolean;
  locked_count: number;
  free_limit: number | null;
  facets: { stage: QuestionFeedFacet[]; type: QuestionFeedFacet[] };
}

export interface StructuredQuestionList {
  total: number;
  page: number;
  limit: number;
  questions: StructuredQuestion[];
  locked?: boolean;
  locked_count?: number;
  /** Per-company cap for the caller's level; null when unlimited. */
  free_limit?: number | null;
}

export interface StructuredQuestionSimilar {
  id: string;
  company: string;
  question_type: string;
  title: string;
  difficulty: string;
  similarity: number;
}

export interface StructuredQuestionSimilarResponse {
  question_id: string;
  similar: StructuredQuestionSimilar[];
}

export interface StructuredQuestionSearchResult {
  id: string;
  company: string;
  question_type: string;
  title: string;
  full_description: string;
  difficulty: string;
  relevance: number;
}

export interface StructuredQuestionSearchResponse {
  query: string;
  total: number;
  results: StructuredQuestionSearchResult[];
}

export interface StructuredQuestionStats {
  total_questions: number;
  enriched: number;
  by_source: { source: string; count: number }[];
  by_type: { type: string; count: number }[];
  by_difficulty: { difficulty: string; count: number }[];
  top_companies: { company: string; count: number }[];
}
