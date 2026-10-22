export type MockInterviewPhase = {
  key: string;
  label: string;
  minutes: number;
  instructions: string;
  rubric: string[];
};

export type MockInterviewProblem = {
  id: string;
  title: string;
  description: string;
  difficulty: "easy" | "medium" | "hard";
  category: string | null;
  is_free: boolean;
};

export type MockInterviewTrackCard = {
  slug: string;
  title: string;
  description: string;
  icon: string | null;
  is_popular: boolean;
  problem_count: number;
  minutes_per_problem: number;
  sample_problem_titles: string[];
};

export type MockInterviewPhaseAnswer = {
  id: string;
  session_id: string;
  phase_key: string;
  user_answer: string;
  ai_feedback: {
    score: number;
    strengths: string[];
    gaps: string[];
    suggestion: string;
    referenced_lesson_slugs: string[];
  } | null;
  score: number | null;
  created_at: string;
};

export type MockInterviewFinalReport = {
  overall_score: number;
  total_phases: number;
  completed_phases: number;
  summary: string;
  strengths: string[];
  next_steps: string[];
  recommended_lessons: string[];
  per_phase_scores: Record<string, number>;
};

export type MockInterviewSession = {
  id: string;
  user_id: string;
  problem_id: string;
  track_slug: string;
  status: "in_progress" | "completed" | "abandoned";
  current_phase_key: string | null;
  final_report: MockInterviewFinalReport | null;
  started_at: string;
  completed_at: string | null;
  problem: MockInterviewProblem;
  phases: MockInterviewPhase[];
  answers: MockInterviewPhaseAnswer[];
};
