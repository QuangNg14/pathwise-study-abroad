import type { PrepContext } from "@/types/profile";
import type { Locale } from "./i18n-config";

export type PlanStepId =
  | "resume"
  | "mock"
  | "drill"
  | "learn"
  | "referrals"
  | "jobs_vn_remote"
  | "jobs_vn"
  | "jobs_remote"
  | "jobs"
  | "company";

export interface PlanStep {
  id: PlanStepId;
  /** Set on company steps so localized copy can name the company. */
  company?: string;
  title: string;
  why: string;
  href: string;
  cta: string;
}

interface PlanInput {
  context: PrepContext;
  companies: string[];
  /** Companies that have a guide; a target outside this list gets the question bank instead. */
  knownCompanies?: string[];
}

const RESUME: PlanStep = {
  id: "resume",
  title: "Get your resume screen-ready",
  why: "Upload it once for an ATS score and bullet rewrites tailored to your target role.",
  href: "/dashboard",
  cta: "Upload resume",
};

const MOCK: PlanStep = {
  id: "mock",
  title: "Run a mock interview today",
  why: "Your interview is close. One realistic rehearsal finds the gaps that reading cannot.",
  href: "/practice",
  cta: "Start a mock",
};

const DRILL: PlanStep = {
  id: "drill",
  title: "Drill 3 real questions a day",
  why: "Short daily practice beats weekend cramming. Filter by company and round.",
  href: "/questions",
  cta: "Open question bank",
};

const LEARN: PlanStep = {
  id: "learn",
  title: "Build the fundamentals first",
  why: "A structured track gets you interview-ready before you start applying.",
  href: "/learn",
  cta: "Pick a track",
};

export const REFERRAL_URL = "https://www.referralhub.dev/";

const REFERRALS: PlanStep = {
  id: "referrals",
  title: "Ask for 3 referrals this week",
  why: "Referred applications get far more replies. Find employees open to referring you.",
  href: REFERRAL_URL,
  cta: "Find referrals",
};

const JOBS_VN_REMOTE: PlanStep = {
  id: "jobs_vn_remote",
  title: "Browse Vietnam and remote roles",
  why: "Fresh postings from Vietnamese and remote-friendly employers, updated daily.",
  href: "/jobs",
  cta: "See jobs",
};

const JOBS_VN: PlanStep = {
  id: "jobs_vn",
  title: "Browse roles in Vietnam",
  why: "Fresh postings from Vietnamese employers, updated daily.",
  href: "/jobs",
  cta: "See jobs",
};

const JOBS_REMOTE: PlanStep = {
  id: "jobs_remote",
  title: "Browse remote roles",
  why: "Fresh postings from remote-friendly employers, updated daily.",
  href: "/jobs",
  cta: "See jobs",
};

const JOBS: PlanStep = {
  id: "jobs",
  title: "Shortlist 10 roles to target",
  why: "A focused list makes every resume and referral more specific.",
  href: "/jobs",
  cta: "See jobs",
};

function companyStep(company: string): PlanStep {
  return {
    id: "company",
    company,
    title: `Study how ${company} interviews`,
    why: "Rounds, common questions, and what interviewers look for, from community reports.",
    href: `/companies/${encodeURIComponent(company)}`,
    cta: `Open ${company} guide`,
  };
}

// The /jobs page has no market filter yet, so every variant links to the full board.
function jobsStep(markets: PrepContext["markets"]): PlanStep {
  const vietnam = markets.includes("vietnam");
  const remote = markets.includes("remote");
  if (vietnam && remote) return JOBS_VN_REMOTE;
  if (vietnam) return JOBS_VN;
  if (remote) return JOBS_REMOTE;
  return JOBS;
}

function guidedCompany(companies: string[], knownCompanies: string[] = []): string | undefined {
  const known = new Map(knownCompanies.map((c) => [c.trim().toLowerCase(), c]));
  for (const c of companies) {
    const match = known.get(c.trim().toLowerCase());
    if (match) return match;
  }
  return undefined;
}

/**
 * Deterministic 3-step plan from onboarding answers; no AI call, so it is free.
 * Stage picks the core path, timeline decides whether rehearsal comes before study,
 * a target company with a guide replaces generic steps, and markets pick the job-board copy.
 */
export function buildPrepPlan({ context, companies, knownCompanies }: PlanInput): PlanStep[] {
  const { search_stage: stage, timeline, markets } = context;
  const urgent = timeline === "this_week" || timeline === "within_month";
  const target = guidedCompany(companies, knownCompanies);
  const jobs = jobsStep(markets);

  let ordered: PlanStep[];
  switch (stage) {
    case "offer":
      ordered = [...(target ? [companyStep(target)] : []), jobs, REFERRALS, RESUME];
      break;
    case "interviewing":
      ordered = urgent
        ? [...(target ? [companyStep(target)] : []), MOCK, DRILL, jobs]
        : [...(target ? [companyStep(target)] : []), DRILL, LEARN, MOCK];
      break;
    case "applying":
      ordered = [RESUME, REFERRALS, target ? companyStep(target) : jobs, DRILL];
      break;
    case "exploring":
      ordered = [LEARN, jobs, RESUME, DRILL];
      break;
    default:
      ordered = [RESUME, jobs, DRILL, MOCK];
  }

  const seen = new Set<string>();
  return ordered.filter((s) => !seen.has(s.title) && seen.add(s.title)).slice(0, 3);
}

type StepCopy = Pick<PlanStep, "title" | "why" | "cta">;

const PLAN_STEP_VI: Record<Exclude<PlanStepId, "company">, StepCopy> = {
  resume: {
    title: "Chuẩn bị CV sẵn sàng vượt vòng lọc",
    why: "Tải CV lên một lần để nhận điểm ATS và gợi ý viết lại từng gạch đầu dòng theo vị trí bạn nhắm tới.",
    cta: "Tải CV lên",
  },
  mock: {
    title: "Phỏng vấn thử ngay hôm nay",
    why: "Buổi phỏng vấn đã gần. Một lần tập dượt sát thực tế sẽ chỉ ra những lỗ hổng mà đọc tài liệu không thấy được.",
    cta: "Bắt đầu phỏng vấn thử",
  },
  drill: {
    title: "Luyện 3 câu hỏi thực tế mỗi ngày",
    why: "Luyện đều mỗi ngày hiệu quả hơn dồn sức vào cuối tuần. Lọc theo công ty và vòng phỏng vấn.",
    cta: "Mở ngân hàng câu hỏi",
  },
  learn: {
    title: "Nắm chắc kiến thức nền trước",
    why: "Một lộ trình có cấu trúc giúp bạn sẵn sàng phỏng vấn trước khi bắt đầu ứng tuyển.",
    cta: "Chọn lộ trình",
  },
  referrals: {
    title: "Xin 3 lời giới thiệu trong tuần này",
    why: "Hồ sơ được giới thiệu nhận phản hồi nhiều hơn hẳn. Tìm nhân viên sẵn sàng giới thiệu bạn.",
    cta: "Tìm người giới thiệu",
  },
  jobs_vn_remote: {
    title: "Xem việc làm tại Việt Nam và làm từ xa",
    why: "Tin tuyển dụng mới từ các nhà tuyển dụng Việt Nam và công ty cho phép làm từ xa, cập nhật hằng ngày.",
    cta: "Xem việc làm",
  },
  jobs_vn: {
    title: "Xem việc làm tại Việt Nam",
    why: "Tin tuyển dụng mới từ các nhà tuyển dụng Việt Nam, cập nhật hằng ngày.",
    cta: "Xem việc làm",
  },
  jobs_remote: {
    title: "Xem việc làm từ xa",
    why: "Tin tuyển dụng mới từ các công ty cho phép làm từ xa, cập nhật hằng ngày.",
    cta: "Xem việc làm",
  },
  jobs: {
    title: "Chọn ra 10 vị trí để nhắm tới",
    why: "Một danh sách tập trung giúp mỗi CV và lời nhờ giới thiệu cụ thể hơn.",
    cta: "Xem việc làm",
  },
};

function companyStepVi(company: string): StepCopy {
  return {
    title: `Tìm hiểu quy trình phỏng vấn của ${company}`,
    why: "Các vòng phỏng vấn, câu hỏi thường gặp và điều người phỏng vấn tìm kiếm, tổng hợp từ chia sẻ của cộng đồng.",
    cta: `Mở hướng dẫn về ${company}`,
  };
}

/** Display copy for a step; English is the source of truth in the step definitions above. */
export function localizePlanStep(step: PlanStep, locale: Locale): PlanStep {
  if (locale === "en") return step;
  const copy = step.id === "company" ? companyStepVi(step.company ?? "") : PLAN_STEP_VI[step.id];
  return { ...step, ...copy };
}
