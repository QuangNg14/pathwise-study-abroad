import { apiClient } from "@/lib/api";

export type StudyAbroadPillar = "journey" | "ai_work" | "research" | "applications" | "undergrad";

export type StudyAbroadFeatures = { pillars: Record<StudyAbroadPillar, boolean> };

export const studyAbroadFeaturesApi = {
  get: (): Promise<StudyAbroadFeatures> => apiClient.get("/journey/features").then((r) => r.data),
};
