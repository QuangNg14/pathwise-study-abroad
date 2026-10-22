import type { MockInterviewSession } from "@/types/mock-interview";

export type MockHistoryRow = {
  id: string;
  trackSlug: string;
  problemTitle: string;
  startedAt: string;
  finished: boolean;
  score: number | null;
  href: string;
};

/** Newest first; a finished session opens its report, anything else resumes the session. */
export function toHistoryRows(sessions: MockInterviewSession[]): MockHistoryRow[] {
  return [...sessions]
    .sort((a, b) => Date.parse(b.started_at) - Date.parse(a.started_at))
    .map((s) => {
      const finished = s.status === "completed";
      return {
        id: s.id,
        trackSlug: s.track_slug,
        problemTitle: s.problem?.title ?? "",
        startedAt: s.started_at,
        finished,
        score: finished ? (s.final_report?.overall_score ?? null) : null,
        href: `/practice/track/${encodeURIComponent(s.track_slug)}/${s.problem_id}?session=${s.id}`,
      };
    });
}
