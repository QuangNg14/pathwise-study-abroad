import axios from "axios";
import { apiClient } from "@/lib/api";
import type { PracticeProblemDetail, PracticeProblemRead, TrackDetailRead } from "@/types/learning";

export const AI_WORK_CAREER_TRACK = "ai_work";

/** Track detail plus whether the caller can open its non-free lessons (Pro or a course pass). */
export interface CourseTrackDetail extends TrackDetailRead {
  has_access?: boolean;
}

export interface RubricCriterionInfo {
  key: string;
  label_en: string;
  label_vi: string;
  max_score: number;
}

export interface RubricInfo {
  rubric_id: string;
  version: string;
  category: string;
  is_writing: boolean;
  pass_threshold: number;
  criteria: RubricCriterionInfo[];
}

export interface CourseProblemDetail extends PracticeProblemDetail {
  rubric?: RubricInfo | null;
  track_slug?: string | null;
  course_locked?: boolean;
}

export interface CriterionScore extends RubricCriterionInfo {
  score: number;
  comment: string;
}

export interface RubricGradeResult {
  submission_id: string;
  problem_id: string;
  rubric_id: string;
  rubric_version: string;
  category: string;
  is_writing: boolean;
  criteria: CriterionScore[];
  total_score: number;
  pass_threshold: number;
  passed: boolean;
  score: number;
  strengths: string[];
  improvements: string[];
}

export const aiWorkApi = {
  /** Labs of a course track; the backend returns [] while the pillar is off. */
  listLabs: (trackSlug: string): Promise<PracticeProblemRead[]> =>
    apiClient.get("/practice/problems", { params: { track_slug: trackSlug } }).then((r) => r.data),

  /** Rubric-graded labs answer with JSON (one rubric_grade credit), not an SSE stream. */
  submitLab: (problemId: string, answer: string): Promise<RubricGradeResult> =>
    apiClient.post(`/practice/problems/${problemId}/submit`, { answer }).then((r) => r.data),
};

/** Backend error code for a failed lab submission or lesson fetch (e.g. "course_access_required"). */
export function errorCode(err: unknown): { status?: number; code?: string } {
  if (!axios.isAxiosError(err)) return {};
  const detail = (err.response?.data as { detail?: unknown } | undefined)?.detail;
  const code =
    detail && typeof detail === "object" && "error" in detail
      ? String((detail as { error?: unknown }).error)
      : undefined;
  return { status: err.response?.status, code };
}
