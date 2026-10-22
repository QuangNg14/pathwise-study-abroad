export const queryKeys = {
  resumes: {
    all: ["resumes"] as const,
    detail: (id: string) => ["resumes", id] as const,
    snapshots: (id: string) => ["resumes", id, "snapshots"] as const,
  },
  examples: {
    all: ["examples"] as const,
    filtered: (track?: string, company?: string, seniority?: string) =>
      ["examples", { track, company, seniority }] as const,
  },
  interviews: {
    companies: ["interviews", "companies"] as const,
    company: (name: string) => ["interviews", "companies", name] as const,
    question: (id: string) => ["interviews", "questions", id] as const,
    search: (query: string, track?: string) =>
      ["interviews", "search", { query, track }] as const,
    trending: (track?: string) =>
      ["interviews", "trending", { track }] as const,
    feed: (filters: Record<string, string | undefined>) =>
      ["interviews", "feed", filters] as const,
    structured: {
      all: (page: number, filters?: Record<string, string>) =>
        ["interviews", "structured", { page, ...filters }] as const,
      detail: (id: string) => ["interviews", "structured", id] as const,
      search: (query: string, filters?: Record<string, string>) =>
        ["interviews", "structured", "search", { query, ...filters }] as const,
      similar: (id: string) => ["interviews", "structured", id, "similar"] as const,
      stats: ["interviews", "structured", "stats"] as const,
    },
  },
  profile: {
    current: ["profile"] as const,
  },
  me: {
    consents: ["me", "consents"] as const,
    discord: ["me", "discord"] as const,
  },
  billing: {
    balance: ["billing", "balance"] as const,
  },
  ai: {
    score: ["ai", "score"] as const,
    suggestions: (resumeId: string) => ["ai", "suggestions", resumeId] as const,
  },
  learning: {
    tracks: ["learning", "tracks"] as const,
    track: (slug: string) => ["learning", "tracks", slug] as const,
    module: (slug: string) => ["learning", "modules", slug] as const,
    lesson: (slug: string, moduleSlug?: string) => ["learning", "lessons", { slug, moduleSlug }] as const,
    progress: ["learning", "progress"] as const,
  },
  practice: {
    problems: (track?: string, difficulty?: string, order?: string, seed?: string) =>
      ["practice", "problems", { track, difficulty, order, seed }] as const,
    problem: (id: string) => ["practice", "problems", id] as const,
    submissions: ["practice", "submissions"] as const,
  },
  guides: {
    all: (company?: string) => ["guides", { company }] as const,
    detail: (company: string) => ["guides", company] as const,
  },
  kb: {
    insights: (company: string, track?: string) =>
      ["kb", "insights", { company, track }] as const,
  },
  jobs: {
    all: (filters: Record<string, unknown>) => ["job-board", filters] as const,
    detail: (id: string) => ["job-board", id] as const,
  },
  resumeProfiles: {
    list: (q: Record<string, unknown>) => ["resume-profiles", q] as const,
    filters: ["resume-profiles", "filters"] as const,
    detail: (id: string) => ["resume-profiles", id] as const,
  },
  mockInterview: {
    tracks: ["mock-interview", "tracks"] as const,
    problems: (trackSlug: string, order?: string, seed?: string) =>
      ["mock-interview", "tracks", trackSlug, "problems", order, seed] as const,
    phases: (trackSlug: string) =>
      ["mock-interview", "tracks", trackSlug, "phases"] as const,
    session: (id: string) => ["mock-interview", "sessions", id] as const,
    sessions: ["mock-interview", "sessions"] as const,
  },
  jobSearch: {
    applications: ["jobsearch", "applications"] as const,
    application: (id: string) => ["jobsearch", "applications", id] as const,
    funnel: ["jobsearch", "applications", "_stats", "funnel"] as const,
    projects: ["jobsearch", "projects"] as const,
    project: (slug: string) => ["jobsearch", "projects", slug] as const,
  },
} as const;
