export type SolutionStatus = "ai_pending_review" | "expert_approved";

export interface QuestionSolution {
  id: string;
  status: SolutionStatus;
  is_ai_generated: boolean;
  approach: string;
  solution_md: string;
  complexity: string | null;
  pitfalls: string | null;
  follow_ups: string[];
  language: string | null;
  reviewed_at: string | null;
  updated_at: string | null;
}
