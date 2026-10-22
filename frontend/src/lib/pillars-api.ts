import { apiClient } from "@/lib/api";
import type {
  PillarDetail,
  PillarEditorEntry,
  PillarEntryInput,
  PillarEntryStatus,
  PillarIndex,
} from "@/types/pillar";

const entryPath = (slug: string, id?: string) =>
  `/pillars/${encodeURIComponent(slug)}/entries${id ? `/${id}` : ""}`;

export const pillarsApi = {
  list: (): Promise<PillarIndex> => apiClient.get("/pillars").then((r) => r.data),
  get: (slug: string): Promise<PillarDetail> =>
    apiClient.get(`/pillars/${encodeURIComponent(slug)}`).then((r) => r.data),

  // Pillar expert workflow (editors of the pillar).
  entries: (slug: string, status?: PillarEntryStatus): Promise<{ items: PillarEditorEntry[] }> =>
    apiClient.get(entryPath(slug), { params: status ? { status } : undefined }).then((r) => r.data),
  create: (slug: string, body: PillarEntryInput): Promise<PillarEditorEntry> =>
    apiClient.post(entryPath(slug), body).then((r) => r.data),
  update: (
    slug: string,
    id: string,
    body: Partial<PillarEntryInput> & { expected_updated_at?: string | null }
  ): Promise<PillarEditorEntry> => apiClient.patch(entryPath(slug, id), body).then((r) => r.data),
  submit: (slug: string, id: string): Promise<PillarEditorEntry> =>
    apiClient.post(`${entryPath(slug, id)}/submit`).then((r) => r.data),
  verify: (slug: string, id: string): Promise<PillarEditorEntry> =>
    apiClient.post(`${entryPath(slug, id)}/verify`).then((r) => r.data),
  reject: (slug: string, id: string, note: string): Promise<PillarEditorEntry> =>
    apiClient.post(`${entryPath(slug, id)}/reject`, { note }).then((r) => r.data),
};
