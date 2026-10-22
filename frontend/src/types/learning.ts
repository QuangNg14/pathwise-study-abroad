import type { SolutionRevealState } from "./interview";
import type { QuestionSolution } from "./solution";

// ── Learning Track ──────────────────────────────────────────────────────────

export interface LearningTrackRead {
  id: string;
  slug: string;
  title: string;
  description: string;
  icon: string | null;
  order: number;
  career_track: string;
  is_active: boolean;
  module_count: number;
  completed_lessons: number;
  total_lessons: number;
}

export interface LearningModuleRead {
  id: string;
  track_id: string;
  title: string;
  slug: string;
  description: string | null;
  order: number;
  is_free: boolean;
  estimated_minutes: number | null;
  lessons: LearningLessonSummary[];
}

export interface TrackDetailRead extends LearningTrackRead {
  modules: LearningModuleRead[];
}

// ── Lesson ──────────────────────────────────────────────────────────────────

export interface LearningLessonSummary {
  id: string;
  module_id: string;
  title: string;
  slug: string;
  order: number;
  is_free: boolean;
  estimated_minutes: number | null;
  is_completed: boolean;
}

export interface LearningLessonRead {
  id: string;
  module_id: string;
  title: string;
  slug: string;
  order: number;
  is_free: boolean;
  estimated_minutes: number | null;
  content: string;
  is_completed: boolean;
}

// ── Progress ────────────────────────────────────────────────────────────────

export interface TrackProgress {
  track_slug: string;
  track_title: string;
  completed: number;
  total: number;
}

export interface UserProgressSummary {
  total_lessons: number;
  completed_lessons: number;
  completion_percentage: number;
  tracks: TrackProgress[];
}

// ── Practice ────────────────────────────────────────────────────────────────

export interface PracticeProblemRead {
  id: string;
  track_id: string;
  title: string;
  difficulty: string;
  category: string | null;
  hints: string[];
  is_free: boolean;
}

export interface PracticeProblemDetail extends PracticeProblemRead {
  description: string;
  solution_guide: string | null;
  solution?: QuestionSolution | null;
  /** True when a solution exists but is withheld until the caller reveals it. */
  solution_locked?: boolean;
  solution_reveal?: SolutionRevealState | null;
}

export interface PracticeSubmissionRead {
  id: string;
  problem_id: string;
  answer: string;
  ai_feedback: string | null;
  score: number | null;
  created_at: string;
}

// ── Company Guides ──────────────────────────────────────────────────────────

export interface CompanyGuideRead {
  id: string;
  company: string;
  track_id: string;
  title: string;
  content: string;
  sections: unknown[];
  is_free: boolean;
}
