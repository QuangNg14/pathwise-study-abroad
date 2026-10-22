/**
 * Who receives user text for AI features, and which text. Shown in the AI consent dialog,
 * the privacy policy, the settings page and the Trust Center (Vietnamese copies of these lists
 * live in lib/marketing/trust.ts). Keep in step with backend settings.ai_provider
 * and anthropic_base_url (app/config.py) and the OpenAI embedding calls in ai_service.py.
 */
export const AI_PROCESSORS = [
  {
    name: "DeepSeek",
    location: "People's Republic of China",
    use: "generates AI feedback, rewrites, scores and chat replies",
  },
  {
    name: "OpenAI",
    location: "United States",
    use: "computes text embeddings to match your resume to suggestions",
  },
] as const;

export const AI_DATA_SENT = [
  "resume text and uploaded resume files you ask us to parse",
  "job descriptions and job posting links",
  "your answers in mock interviews and practice problems",
  "messages you send to the AI interviewer",
  "LinkedIn profile text, offer details and outreach details you enter",
] as const;
