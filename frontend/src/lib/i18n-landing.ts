import type { Locale } from "./i18n-config";

export type StatKey =
  | "questions"
  | "companies"
  | "solutions"
  | "oa_problems"
  | "practice_problems"
  | "lessons"
  | "jobs"
  | "resumes";

export type DemoTabId = "company-guide" | "oa" | "mock-interview" | "resume" | "job-tracker";
export type FeatureRowId = "intelligence" | "practice" | "resume";

interface Heading {
  eyebrow: string;
  title: string;
  subtitle: string;
}

export interface DemoTabCopy {
  id: DemoTabId;
  tab: string;
  title: string;
  body: string;
  bullets: [string, string, string];
  cta: string;
}

export interface FeatureRowCopy {
  id: FeatureRowId;
  eyebrow: string;
  title: string;
  body: string;
  cta: string;
  points: [{ title: string; body: string }, { title: string; body: string }, { title: string; body: string }];
}

export interface StoryCopy {
  id: "new-grad" | "switcher" | "vietnam-global";
  persona: string;
  title: string;
  body: string;
  cta: string;
}

export interface PlanCopy {
  id: "google" | "amazon-oa" | "resume-reset";
  title: string;
  /** Receives the formatted live count, or null when it is unavailable. */
  stat: (count: string | null) => string;
  steps: [string, string, string];
  cta: string;
}

export interface LandingCopy {
  meta: { title: string; description: string };
  cta: { start: string; dashboard: string; pricing: string };
  hero: {
    eyebrow: string;
    betaEyebrow: string;
    titleLead: string;
    titleAccent: string;
    subtitle: (companies: string | null) => string;
    watchDemo: string;
    freeNote: string;
    betaNote: string;
    videoLabel: string;
  };
  search: {
    label: string;
    placeholder: string;
    popular: string;
    noResults: string;
    questions: (n: string) => string;
    browseAll: string;
  };
  stats: Record<StatKey, string>;
  demo: Heading & { tabsLabel: string; tabs: [DemoTabCopy, DemoTabCopy, DemoTabCopy, DemoTabCopy, DemoTabCopy] };
  features: [FeatureRowCopy, FeatureRowCopy, FeatureRowCopy];
  proof: Heading & {
    statsLabel: string;
    wallLabel: string;
    storiesTitle: string;
    exampleBadge: string;
    storiesNote: string;
    stories: [StoryCopy, StoryCopy, StoryCopy];
  };
  plans: Heading & { exampleBadge: string; plans: [PlanCopy, PlanCopy, PlanCopy] };
  trust: Heading & { items: [{ title: string; body: string }, { title: string; body: string }, { title: string; body: string }, { title: string; body: string }]; cta: string };
  closing: { title: string; body: string };
  odds: Heading & {
    cards: [OddsCardCopy, OddsCardCopy, OddsCardCopy];
    estimateBadge: string;
    source: string;
    tagline: string;
  };
  today: Heading & {
    qotdLabel: string;
    newestLabel: string;
    reported: string;
    communityTitle: string;
    communityBody: string;
    shareCta: string;
    facebookCta: string;
    newsletterLabel: string;
    talentTitle: string;
    talentBody: string;
    talentCta: string;
    hiringCta: string;
  };
  video: { play: string; pause: string; unavailable: string };
}

export interface OddsCardCopy {
  firm: string;
  applicants: string;
  detail: string;
}

const en: LandingCopy = {
  meta: {
    title: "Pathwise Prep: Know what they'll ask. Practice before you walk in.",
    description:
      "Real interview questions, online assessments and worked solutions by company and round, plus AI mock interviews and an AI resume check. In English or Vietnamese, priced in VND.",
  },
  cta: { start: "Sign up free", dashboard: "Go to dashboard", pricing: "See pricing" },
  hero: {
    eyebrow: "Interview prep built on real interview data",
    betaEyebrow: "Free beta",
    titleLead: "Know what they'll ask.",
    titleAccent: "Practice before you walk in.",
    subtitle: (companies) =>
      `Real interview questions, online assessments and worked solutions from candidates at ${companies ?? "hundreds of"} companies, plus an AI interviewer to rehearse with. In English or Vietnamese.`,
    watchDemo: "Watch the demo",
    freeNote: "Free plan. No credit card.",
    betaNote: "Free during beta. No credit card.",
    videoLabel: "Product demo: a company interview guide",
  },
  search: {
    label: "Which company are you interviewing with?",
    placeholder: "Search a company, for example Google",
    popular: "Popular",
    noResults: "No company found. Try another name.",
    questions: (n) => `${n} questions`,
    browseAll: "Browse all companies",
  },
  stats: {
    questions: "Interview questions",
    companies: "Companies",
    solutions: "Worked solutions",
    oa_problems: "OA problems",
    practice_problems: "Practice problems",
    lessons: "Lessons",
    jobs: "Job postings",
    resumes: "Example resumes",
  },
  demo: {
    eyebrow: "Product tour",
    title: "See it in action",
    subtitle: "Real product, real interview data. Pick what you need help with.",
    tabsLabel: "Product demos",
    tabs: [
      {
        id: "company-guide",
        tab: "Company guides",
        title: "Every round, what they value, the questions they ask",
        body: "Open a company and see its interview process round by round, built from reports by real candidates.",
        bullets: ["Rounds and format, from OA to onsite", "What the team values and how to show it", "The most-reported questions for your role"],
        cta: "Explore company guides",
      },
      {
        id: "oa",
        tab: "OAs and solutions",
        title: "Real online assessments, solved step by step",
        body: "Practice the problems candidates reported from real hiring tests, then compare with a worked solution.",
        bullets: ["Problems grouped by company", "Approach, code and complexity", "Edge cases and common mistakes"],
        cta: "Browse the OA library",
      },
      {
        id: "mock-interview",
        tab: "AI mock interviews",
        title: "Rehearse with an AI interviewer",
        body: "Answer real questions, get follow-ups like a real interviewer, then a score with clear next steps.",
        bullets: ["Coding, system design and behavioral", "Tailored to a job description", "Scored feedback on every phase"],
        cta: "Try a mock interview",
      },
      {
        id: "resume",
        tab: "Resume and ATS",
        title: "Import your resume, then make every bullet count",
        body: "Upload your resume and get an ATS score with concrete fixes, then rewrite weak bullets into results with one click.",
        bullets: ["ATS score with concrete fixes", "One-click bullet rewrites", "Tailor it to each job"],
        cta: "Check my resume",
      },
      {
        id: "job-tracker",
        tab: "Job tracker",
        title: "Every application on one board",
        body: "Save jobs, track each application by stage and never lose a follow-up.",
        bullets: ["Board from saved to offer", "Notes and next steps per job", "Free on every plan"],
        cta: "Open the tracker",
      },
    ],
  },
  features: [
    {
      id: "intelligence",
      eyebrow: "Interview intelligence",
      title: "Know the interview before you're in it",
      body: "Reports from real candidates, organized by company, role and round. See how many rounds to expect, what each team values and the questions people were actually asked.",
      cta: "Explore companies",
      points: [
        { title: "By round", body: "Online assessment, phone screen and onsite questions, each in its own place." },
        { title: "Worked solutions", body: "Step-by-step answers with code, complexity and common pitfalls." },
        { title: "OA library", body: "Problems from real hiring tests, grouped by company." },
      ],
    },
    {
      id: "practice",
      eyebrow: "AI practice",
      title: "Rehearse until it feels easy",
      body: "An AI interviewer asks questions for your target company and role, follows up like a real interviewer, then scores your answer so you know exactly what to fix.",
      cta: "Start a mock interview",
      points: [
        { title: "Tailored to the job", body: "Paste a job description and get questions that match it." },
        { title: "Scored feedback", body: "Clarity, structure and technical depth, with specific fixes." },
        { title: "Learning tracks", body: "DSA, system design and behavioral tracks with progress." },
      ],
    },
    {
      id: "resume",
      eyebrow: "Resume and job search",
      title: "Get past the resume screen, then stay organized",
      body: "Get an ATS score with concrete fixes, rewrite weak bullets with AI, tailor your resume to each job and track every application on one board.",
      cta: "Check my resume",
      points: [
        { title: "ATS score", body: "Scored against the job description, with missing keywords." },
        { title: "AI rewrites", body: "Turn duties into results in one click." },
        { title: "Application tracker", body: "Every application and next step in one place." },
      ],
    },
  ],
  proof: {
    eyebrow: "Built on real data",
    title: "The interview library candidates wish they had",
    subtitle: "Live counts from our library, refreshed every hour.",
    statsLabel: "Library size",
    wallLabel: "Interview reports from candidates at",
    storiesTitle: "Who Pathwise is for",
    exampleBadge: "Example",
    storiesNote: "Illustrative stories based on common situations, not reviews from named users.",
    stories: [
      {
        id: "new-grad",
        persona: "CS student, final year",
        title: "First onsite at a big tech company",
        body: "Opens the company guide to learn the rounds, practices the most-reported questions round by round, reads the worked solutions, then runs a mock interview every evening.",
        cta: "For students and new grads",
      },
      {
        id: "switcher",
        persona: "QA engineer moving into software engineering",
        title: "A resume that speaks the new field's language",
        body: "Runs the ATS check against real job posts, rewrites bullets around code they shipped and tracks each tailored application on one board.",
        cta: "For career switchers",
      },
      {
        id: "vietnam-global",
        persona: "Backend engineer in Vietnam, applying abroad",
        title: "Ready for US-style interviews",
        body: "Reads how US and Vietnamese interviews differ, practices behavioral answers in English with the AI interviewer and studies new concepts in Vietnamese.",
        cta: "For Vietnam and global roles",
      },
    ],
  },
  plans: {
    eyebrow: "Prep plans",
    title: "What a focused week of prep looks like",
    subtitle: "Example plans built from the real library. Open one and start today.",
    exampleBadge: "Example plan",
    plans: [
      {
        id: "google",
        title: "Google software engineer: a 10-day plan",
        stat: (n) => (n ? `${n} reported Google questions` : "Real Google interview questions"),
        steps: [
          "Days 1-2: learn the rounds and read the top questions",
          "Days 3-7: practice by round, check the worked solutions",
          "Days 8-10: one AI mock a day, fix what it flags",
        ],
        cta: "Open the Google guide",
      },
      {
        id: "amazon-oa",
        title: "Online assessment next week: a 5-day plan",
        stat: (n) => (n ? `${n} OA problems in the library` : "Real OA problems"),
        steps: [
          "Day 1: filter the OA library to your company",
          "Days 2-4: solve each problem on a timer",
          "Day 5: compare with the solutions, redo the misses",
        ],
        cta: "Browse the OA library",
      },
      {
        id: "resume-reset",
        title: "Resume reset: one afternoon",
        stat: (n) => (n ? `${n} example resumes to learn from` : "Real example resumes"),
        steps: [
          "Upload your resume and get an ATS score",
          "Rewrite the weakest bullets with AI",
          "Tailor it to 3 jobs and track them",
        ],
        cta: "See how resume fixes work",
      },
    ],
  },
  trust: {
    eyebrow: "Trust Center",
    title: "AI you can trust with your career data",
    subtitle: "Resumes and interview answers are personal. Here is exactly how AI is used at Pathwise.",
    items: [
      { title: "You decide when AI runs", body: "AI features run only after you agree to AI processing. Withdraw that consent any time in Settings." },
      { title: "No training on your content", body: "We do not use your resumes or answers to train our own models." },
      { title: "Clear about who sees what", body: "Only the text you send to an AI feature goes to our AI providers, never your payment details or passwords." },
      { title: "Delete any time", body: "Delete your account and your stored files whenever you want." },
    ],
    cta: "Visit the Trust Center",
  },
  closing: {
    title: "Your next interview is closer than you think.",
    body: "Start free and see real questions for your target company in minutes.",
  },
  odds: {
    eyebrow: "The real odds",
    title: "Fewer than 1 in 100 applicants get in.",
    subtitle: "Top banks and funds accept under 1% of internship applicants. Citadel took about 0.4% in 2025. Prepared candidates are the ones who make that cut.",
    cards: [
      { firm: "Goldman Sachs, 2025 internship", applicants: "applicants", detail: "2,600 accepted: 0.7%" },
      { firm: "JPMorgan, 2024 internship", applicants: "applicants", detail: "About 4,000 accepted: under 1%" },
      { firm: "Goldman Sachs, 2026", applicants: "applicants, estimated", detail: "If applications keep growing 15% a year" },
    ],
    estimateBadge: "Our estimate",
    source: "Source: Fox Business, June 2025",
    tagline: "Pathwise helps you prepare to be in that 1%.",
  },
  today: {
    eyebrow: "Today on Pathwise",
    title: "New questions added every day.",
    subtitle: "Come back for a new question of the day, and share the questions from your own interviews to unlock more.",
    qotdLabel: "Question of the day",
    newestLabel: "Recently added",
    reported: "Added",
    communityTitle: "Prep with the community",
    communityBody: "Share a question from your interview to earn points and unlock more content, or join our Facebook group for weekly tips.",
    shareCta: "Share your interview",
    facebookCta: "Join the Facebook group",
    newsletterLabel: "Weekly tips by email",
    talentTitle: "Get introduced to employers",
    talentBody: "Opt in to the Pathwise talent pool from your settings. Our team may suggest you to hiring partners, and asks you before sharing anything.",
    talentCta: "Join the talent pool",
    hiringCta: "Hiring? Talk to us",
  },
  video: {
    play: "Play video",
    pause: "Pause video",
    unavailable: "Demo video coming soon",
  },
};

const vi: LandingCopy = {
  meta: {
    title: "Pathwise Prep: Biết trước họ sẽ hỏi gì. Luyện tập trước khi bước vào.",
    description:
      "Câu hỏi phỏng vấn thực tế, đề OA và lời giải theo công ty và từng vòng, cùng phỏng vấn thử với AI và chấm CV bằng AI. Bằng tiếng Việt hoặc tiếng Anh, giá bằng VND.",
  },
  cta: { start: "Đăng ký miễn phí", dashboard: "Vào bảng điều khiển", pricing: "Xem bảng giá" },
  hero: {
    eyebrow: "Luyện phỏng vấn dựa trên dữ liệu phỏng vấn thật",
    betaEyebrow: "Beta miễn phí",
    titleLead: "Biết trước họ sẽ hỏi gì.",
    titleAccent: "Luyện tập trước khi bước vào.",
    subtitle: (companies) =>
      `Câu hỏi phỏng vấn thực tế, đề OA và lời giải từ ứng viên tại ${companies ?? "hàng trăm"} công ty, cùng người phỏng vấn AI để bạn luyện tập. Bằng tiếng Việt hoặc tiếng Anh.`,
    watchDemo: "Xem demo",
    freeNote: "Có gói miễn phí. Không cần thẻ.",
    betaNote: "Miễn phí trong giai đoạn beta. Không cần thẻ.",
    videoLabel: "Demo sản phẩm: hướng dẫn phỏng vấn theo công ty",
  },
  search: {
    label: "Bạn sắp phỏng vấn ở công ty nào?",
    placeholder: "Tìm công ty, ví dụ Google",
    popular: "Phổ biến",
    noResults: "Không tìm thấy công ty. Thử tên khác.",
    questions: (n) => `${n} câu hỏi`,
    browseAll: "Xem tất cả công ty",
  },
  stats: {
    questions: "Câu hỏi phỏng vấn",
    companies: "Công ty",
    solutions: "Lời giải chi tiết",
    oa_problems: "Bài OA",
    practice_problems: "Bài luyện tập",
    lessons: "Bài học",
    jobs: "Tin tuyển dụng",
    resumes: "CV mẫu",
  },
  demo: {
    eyebrow: "Xem sản phẩm",
    title: "Xem Pathwise hoạt động",
    subtitle: "Sản phẩm thật, dữ liệu phỏng vấn thật. Chọn điều bạn cần.",
    tabsLabel: "Video demo sản phẩm",
    tabs: [
      {
        id: "company-guide",
        tab: "Hướng dẫn công ty",
        title: "Từng vòng, điều họ coi trọng, câu hỏi họ hay hỏi",
        body: "Mở một công ty để xem quy trình phỏng vấn từng vòng, tổng hợp từ chia sẻ của ứng viên thật.",
        bullets: ["Các vòng và hình thức, từ OA đến onsite", "Điều đội ngũ coi trọng và cách thể hiện", "Câu hỏi được báo cáo nhiều nhất cho vị trí của bạn"],
        cta: "Xem hướng dẫn công ty",
      },
      {
        id: "oa",
        tab: "OA và lời giải",
        title: "Đề OA thật, giải từng bước",
        body: "Luyện các bài ứng viên gặp trong bài kiểm tra tuyển dụng thật, rồi so với lời giải chi tiết.",
        bullets: ["Đề được nhóm theo công ty", "Hướng giải, code và độ phức tạp", "Trường hợp biên và lỗi hay gặp"],
        cta: "Xem thư viện OA",
      },
      {
        id: "mock-interview",
        tab: "Phỏng vấn thử với AI",
        title: "Luyện với người phỏng vấn AI",
        body: "Trả lời câu hỏi thật, nhận câu hỏi tiếp theo như phỏng vấn thật, rồi nhận điểm và việc cần sửa.",
        bullets: ["Coding, system design và behavioral", "Theo đúng mô tả công việc", "Nhận xét có điểm cho từng phần"],
        cta: "Thử phỏng vấn thử",
      },
      {
        id: "resume",
        tab: "CV và ATS",
        title: "Tải CV lên, rồi làm mạnh từng gạch đầu dòng",
        body: "Tải CV lên để nhận điểm ATS kèm cách sửa cụ thể, rồi viết lại gạch đầu dòng yếu thành kết quả chỉ với một cú nhấp.",
        bullets: ["Điểm ATS kèm cách sửa cụ thể", "Viết lại gạch đầu dòng bằng một cú nhấp", "Điều chỉnh CV cho từng việc"],
        cta: "Chấm CV của tôi",
      },
      {
        id: "job-tracker",
        tab: "Theo dõi ứng tuyển",
        title: "Mọi đơn ứng tuyển trên một bảng",
        body: "Lưu việc làm, theo dõi từng đơn theo giai đoạn và không bỏ lỡ lần liên hệ nào.",
        bullets: ["Bảng từ lúc lưu đến khi có offer", "Ghi chú và bước tiếp theo cho từng việc", "Miễn phí ở mọi gói"],
        cta: "Mở bảng theo dõi",
      },
    ],
  },
  features: [
    {
      id: "intelligence",
      eyebrow: "Thông tin phỏng vấn",
      title: "Hiểu buổi phỏng vấn trước khi bước vào",
      body: "Chia sẻ từ ứng viên thật, sắp xếp theo công ty, vị trí và từng vòng. Biết trước có bao nhiêu vòng, đội ngũ coi trọng điều gì và họ đã thật sự hỏi gì.",
      cta: "Xem các công ty",
      points: [
        { title: "Theo từng vòng", body: "Câu hỏi OA, phone screen và onsite, mỗi loại một chỗ riêng." },
        { title: "Lời giải chi tiết", body: "Giải từng bước, có code, độ phức tạp và lỗi hay gặp." },
        { title: "Thư viện OA", body: "Đề từ bài kiểm tra tuyển dụng thật, nhóm theo công ty." },
      ],
    },
    {
      id: "practice",
      eyebrow: "Luyện tập với AI",
      title: "Luyện đến khi thấy dễ",
      body: "Người phỏng vấn AI hỏi đúng kiểu công ty và vị trí bạn nhắm tới, hỏi thêm như người thật, rồi chấm điểm để bạn biết chính xác cần sửa gì.",
      cta: "Bắt đầu phỏng vấn thử",
      points: [
        { title: "Theo đúng công việc", body: "Dán mô tả công việc để nhận câu hỏi phù hợp." },
        { title: "Nhận xét có điểm", body: "Độ rõ ràng, cấu trúc và chiều sâu kỹ thuật, kèm cách sửa." },
        { title: "Lộ trình học", body: "DSA, system design và behavioral, có theo dõi tiến độ." },
      ],
    },
    {
      id: "resume",
      eyebrow: "CV và tìm việc",
      title: "Vượt qua vòng lọc CV, rồi quản lý gọn gàng",
      body: "Nhận điểm ATS kèm cách sửa cụ thể, viết lại gạch đầu dòng yếu bằng AI, điều chỉnh CV cho từng việc và theo dõi mọi đơn ứng tuyển trên một bảng.",
      cta: "Chấm CV của tôi",
      points: [
        { title: "Điểm ATS", body: "Chấm theo mô tả công việc, chỉ ra từ khóa còn thiếu." },
        { title: "Viết lại bằng AI", body: "Biến mô tả công việc thành kết quả chỉ với một cú nhấp." },
        { title: "Theo dõi ứng tuyển", body: "Mọi đơn và bước tiếp theo ở cùng một nơi." },
      ],
    },
  ],
  proof: {
    eyebrow: "Dựa trên dữ liệu thật",
    title: "Thư viện phỏng vấn mà ứng viên ước mình có sớm hơn",
    subtitle: "Số liệu trực tiếp từ thư viện, cập nhật mỗi giờ.",
    statsLabel: "Quy mô thư viện",
    wallLabel: "Chia sẻ phỏng vấn từ ứng viên tại",
    storiesTitle: "Pathwise dành cho ai",
    exampleBadge: "Ví dụ",
    storiesNote: "Câu chuyện minh họa dựa trên các tình huống phổ biến, không phải đánh giá của người dùng cụ thể.",
    stories: [
      {
        id: "new-grad",
        persona: "Sinh viên CNTT năm cuối",
        title: "Vòng onsite đầu tiên ở công ty công nghệ lớn",
        body: "Mở hướng dẫn công ty để nắm các vòng, luyện câu hỏi được báo cáo nhiều nhất theo từng vòng, đọc lời giải chi tiết, rồi phỏng vấn thử mỗi tối.",
        cta: "Cho sinh viên và người mới tốt nghiệp",
      },
      {
        id: "switcher",
        persona: "Kỹ sư QA chuyển sang làm kỹ sư phần mềm",
        title: "CV nói đúng ngôn ngữ của ngành mới",
        body: "Chấm ATS theo tin tuyển dụng thật, viết lại gạch đầu dòng xoay quanh phần code đã làm và theo dõi từng đơn ứng tuyển trên một bảng.",
        cta: "Cho người chuyển ngành",
      },
      {
        id: "vietnam-global",
        persona: "Kỹ sư backend ở Việt Nam, ứng tuyển nước ngoài",
        title: "Sẵn sàng cho phỏng vấn kiểu Mỹ",
        body: "Đọc phỏng vấn ở Mỹ và Việt Nam khác nhau thế nào, luyện câu trả lời behavioral bằng tiếng Anh với AI và học khái niệm mới bằng tiếng Việt.",
        cta: "Cho việc làm trong nước và quốc tế",
      },
    ],
  },
  plans: {
    eyebrow: "Kế hoạch luyện tập",
    title: "Một tuần chuẩn bị tập trung trông như thế nào",
    subtitle: "Kế hoạch mẫu dựng từ thư viện thật. Mở một kế hoạch và bắt đầu ngay hôm nay.",
    exampleBadge: "Kế hoạch mẫu",
    plans: [
      {
        id: "google",
        title: "Kỹ sư phần mềm Google: kế hoạch 10 ngày",
        stat: (n) => (n ? `${n} câu hỏi Google đã được báo cáo` : "Câu hỏi phỏng vấn Google thực tế"),
        steps: [
          "Ngày 1-2: nắm các vòng và đọc các câu hỏi hàng đầu",
          "Ngày 3-7: luyện theo từng vòng, xem lời giải chi tiết",
          "Ngày 8-10: mỗi ngày một buổi phỏng vấn thử, sửa điểm yếu",
        ],
        cta: "Mở hướng dẫn Google",
      },
      {
        id: "amazon-oa",
        title: "Tuần sau làm OA: kế hoạch 5 ngày",
        stat: (n) => (n ? `${n} bài OA trong thư viện` : "Đề OA thực tế"),
        steps: [
          "Ngày 1: lọc thư viện OA theo công ty của bạn",
          "Ngày 2-4: giải từng bài có bấm giờ",
          "Ngày 5: so với lời giải, làm lại bài sai",
        ],
        cta: "Xem thư viện OA",
      },
      {
        id: "resume-reset",
        title: "Làm mới CV: một buổi chiều",
        stat: (n) => (n ? `${n} CV mẫu để tham khảo` : "CV mẫu thực tế"),
        steps: [
          "Tải CV lên và nhận điểm ATS",
          "Viết lại các gạch đầu dòng yếu nhất bằng AI",
          "Điều chỉnh cho 3 việc và theo dõi chúng",
        ],
        cta: "Xem cách sửa CV",
      },
    ],
  },
  trust: {
    eyebrow: "Trung tâm tin cậy",
    title: "AI đáng tin cậy với dữ liệu nghề nghiệp của bạn",
    subtitle: "CV và câu trả lời phỏng vấn là thông tin cá nhân. Đây là cách Pathwise dùng AI.",
    items: [
      { title: "Bạn quyết định khi nào AI chạy", body: "Tính năng AI chỉ chạy sau khi bạn đồng ý xử lý bằng AI. Bạn có thể rút lại đồng ý bất cứ lúc nào trong Cài đặt." },
      { title: "Không huấn luyện trên nội dung của bạn", body: "Chúng tôi không dùng CV hay câu trả lời của bạn để huấn luyện mô hình của mình." },
      { title: "Minh bạch ai nhận dữ liệu gì", body: "Chỉ phần nội dung bạn gửi cho tính năng AI được chuyển tới nhà cung cấp AI, không bao giờ có thông tin thanh toán hay mật khẩu." },
      { title: "Xóa bất cứ lúc nào", body: "Xóa tài khoản và các tệp đã lưu bất cứ khi nào bạn muốn." },
    ],
    cta: "Vào Trung tâm tin cậy",
  },
  closing: {
    title: "Buổi phỏng vấn tiếp theo gần hơn bạn nghĩ.",
    body: "Bắt đầu miễn phí và xem câu hỏi thật của công ty bạn nhắm tới chỉ trong vài phút.",
  },
  odds: {
    eyebrow: "Tỷ lệ thật",
    title: "Chưa đến 1 trên 100 ứng viên được nhận.",
    subtitle: "Các ngân hàng và quỹ hàng đầu nhận dưới 1% ứng viên thực tập. Citadel chỉ nhận khoảng 0,4% năm 2025. Người được chọn là người chuẩn bị kỹ.",
    cards: [
      { firm: "Goldman Sachs, thực tập 2025", applicants: "ứng viên", detail: "2.600 người được nhận: 0,7%" },
      { firm: "JPMorgan, thực tập 2024", applicants: "ứng viên", detail: "Khoảng 4.000 người được nhận: dưới 1%" },
      { firm: "Goldman Sachs, 2026", applicants: "ứng viên, ước tính", detail: "Nếu số đơn tiếp tục tăng 15% mỗi năm" },
    ],
    estimateBadge: "Ước tính của chúng tôi",
    source: "Nguồn: Fox Business, tháng 6/2025",
    tagline: "Pathwise giúp bạn chuẩn bị để nằm trong 1% đó.",
  },
  today: {
    eyebrow: "Hôm nay trên Pathwise",
    title: "Câu hỏi mới được thêm mỗi ngày.",
    subtitle: "Quay lại mỗi ngày để xem câu hỏi mới, và chia sẻ câu hỏi từ buổi phỏng vấn của bạn để mở khóa thêm nội dung.",
    qotdLabel: "Câu hỏi hôm nay",
    newestLabel: "Mới được thêm",
    reported: "Thêm ngày",
    communityTitle: "Cùng chuẩn bị với cộng đồng",
    communityBody: "Chia sẻ câu hỏi từ buổi phỏng vấn của bạn để nhận điểm và mở khóa thêm nội dung, hoặc tham gia nhóm Facebook để nhận mẹo hằng tuần.",
    shareCta: "Chia sẻ buổi phỏng vấn",
    facebookCta: "Tham gia nhóm Facebook",
    newsletterLabel: "Mẹo hằng tuần qua email",
    talentTitle: "Được giới thiệu tới nhà tuyển dụng",
    talentBody: "Đăng ký talent pool của Pathwise trong phần cài đặt. Đội ngũ của chúng tôi có thể giới thiệu bạn với các công ty đối tác, và luôn hỏi bạn trước khi chia sẻ thông tin.",
    talentCta: "Tham gia talent pool",
    hiringCta: "Doanh nghiệp cần tuyển? Liên hệ",
  },
  video: {
    play: "Phát video",
    pause: "Tạm dừng video",
    unavailable: "Video demo sắp ra mắt",
  },
};

export const LANDING_COPY: Record<Locale, LandingCopy> = { en, vi };
