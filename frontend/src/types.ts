export type Status =
  "queued" | "running" | "succeeded" | "failed" | "discarded" | "interrupted";
export type Session = { username: string; csrf_token: string };
export type Job = {
  job_id: string;
  project_id: string;
  project_dir: string;
  source: string;
  status: Status;
  queued_at: string;
  started_at: string | null;
  finished_at: string | null;
  duration_seconds: number | null;
  pulled_images: string[];
  error: string | null;
};
export type Project = {
  id: string;
  name: string;
  directory: string;
  configured: boolean;
  configuration_error: string | null;
  key_count: number;
  latest_update: Job | null;
  queued: number;
  running: number;
};
export type ProjectDetail = Project & {
  services: { name: string; image: string }[];
  services_error: string | null;
};
export type ProjectsResponse = {
  items: Project[];
  overview: {
    projects: number;
    queued: number;
    running: number;
    failures_24h: number;
  };
  accepting_updates: boolean;
};
export type JobsResponse = { items: Job[]; has_more: boolean; offset: number };
export type Credentials = { items: { api_key: string; curl: string }[] };
export type Accepted = {
  status: "queued";
  job_id: string;
  project_dir: string;
};
