export type AspectRatio = "16:9" | "9:16" | "1:1";
export type Resolution = "1080p" | "4k";

export type ProjectInput = {
  name: string;
  aspect_ratio: AspectRatio;
  resolution: Resolution;
  fps: number;
  target_duration: number | null;
  instructions: string;
};

export type Project = ProjectInput & { id: string; created_at: string; updated_at: string };

export type SystemCheck = {
  key: string;
  label: string;
  status: "ok" | "warning" | "missing";
  detail: string;
};

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

async function request<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + path, {
      method,
      cache: "no-store",
      headers: body === undefined ? undefined : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new ApiError("The editing backend is not running. Run start.cmd, then try again.", 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    // FastAPI sends a string for app errors and a list for validation errors.
    const message = Array.isArray(detail)
      ? detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". ")
      : (detail ?? `The backend returned error ${response.status}.`);
    throw new ApiError(message, response.status);
  }
  return data as T;
}

const projectPath = (id: string) => `/api/projects/${encodeURIComponent(id)}`;

export const api = {
  listProjects: () => request<Project[]>("/api/projects"),
  getProject: (id: string) => request<Project>(projectPath(id)),
  createProject: (input: ProjectInput) => request<Project>("/api/projects", "POST", input),
  updateProject: (id: string, input: ProjectInput) => request<Project>(projectPath(id), "PATCH", input),
  deleteProject: (id: string) => request<void>(projectPath(id), "DELETE"),
  system: () => request<SystemCheck[]>("/api/system"),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
