import type { CareerTrack } from "./resume";

export interface ExampleResume {
  id: string;
  track: CareerTrack;
  role_label: string;
  seniority: string;
  company: string | null;
  storage_path: string;
  public_url: string;
  description: string | null;
  is_active: boolean;
  created_at: string;
}
