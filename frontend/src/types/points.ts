export interface PointsHistoryItem {
  delta: number;
  reason: string;
  ref_type: string | null;
  created_at: string;
}

export interface ProTrialState {
  level_required: number;
  days: number;
  credits: number;
  used: boolean;
  eligible: boolean;
}

export interface PointsSummary {
  balance: number;
  lifetime: number;
  level: number;
  level_name: string;
  lifetime_level: number;
  decayed: boolean;
  next_level_name: string | null;
  points_to_next: number | null;
  thresholds: number[];
  level_names: string[];
  streak_days: number;
  last_contribution_at: string | null;
  decay_days: number;
  unlock_cost: number;
  unlock_days: number;
  points_per_credit: number;
  convert_max_credits: number;
  can_vote: boolean;
  can_review: boolean;
  earns_points: boolean;
  quiz_done: boolean;
  referral_code: string | null;
  referred: boolean;
  pro_trial: ProTrialState;
  history: PointsHistoryItem[];
}

export interface RulesQuiz {
  points: number;
  questions: { question: string; options: string[] }[];
}

export type UnlockItemType = "resume" | "interview_question" | "structured_question";

export interface BountyCompany {
  company: string;
  approved_questions: number;
  multiplier: number;
}

export interface Bounties {
  threshold: number;
  multiplier: number;
  companies: BountyCompany[];
}

export type DiscussionTargetType = "company" | "question" | "kb_entry";

export interface DiscussionAuthor {
  name: string;
  badge: string | null;
  level: number | null;
  level_name: string | null;
}

export interface DiscussionPost {
  id: string;
  parent_id: string | null;
  author: DiscussionAuthor;
  is_mine: boolean;
  body: string;
  status: "visible" | "pending" | "hidden" | "removed";
  helpful: boolean;
  score: number;
  confirm_count: number;
  created_at: string;
  my_vote: boolean;
  my_confirmed: boolean;
}

export interface DiscussionThread {
  id: string;
  title: string;
  is_mine: boolean;
  status: string;
  created_at: string;
  last_activity_at: string;
  posts: DiscussionPost[];
}

export interface DiscussionList {
  threads: DiscussionThread[];
  can_vote: boolean;
}

export interface CreatedPost {
  id: string;
  status: "visible" | "pending";
  created_at: string;
}

export type ReviewItemType = "discussion_post" | "contribution";
export type ReviewDecision = "approve" | "reject";

export interface ReviewItem {
  item_type: ReviewItemType;
  item_id: string;
  title: string;
  target_type: string;
  target_id: string | null;
  body: string;
  role?: string | null;
  interview_date?: string | null;
  pending_reason?: string | null;
  created_at: string;
  my_decision: ReviewDecision | null;
}

export interface ReviewQueue {
  items: ReviewItem[];
  min_level: number;
}

export interface ReviewerAccuracy {
  reviewer_id: string;
  reviewer: string;
  email: string | null;
  votes: number;
  resolved: number;
  matched: number;
  accuracy: number | null;
}