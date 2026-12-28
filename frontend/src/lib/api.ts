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

export type MediaKind = "video" | "photo" | "music" | "reference";

export type Media = {
  id: string;
  kind: MediaKind;
  name: string;
  size: number;
  duration: number | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  codec: string | null;
  has_audio: boolean;
  created_at: string;
  /** null for photos, which are not analysed. */
  analysis: "waiting" | "running" | "done" | "failed" | null;
  analysis_progress: number;
  analysis_error: string | null;
};

export type Analysis = {
  warning: string | null;
  scenes: {
    number: number;
    start: number;
    end: number;
    camera: { start: number; end: number; motion: string; shaky: boolean }[];
    loudness_db: number | null;
    issues: string[];
  }[];
  moments: number[];
  sheets: number;
  /** Reference videos only. */
  style?: {
    rhythm: { shots: number; typical: number; shortest: number; longest: number; opening: number; ending: number };
    transitions: { kind: string; time: number; duration: number }[];
    colour: { summary: string; shadows?: string | null; midtones?: string | null; highlights?: string | null; black_bars?: boolean };
    camera: Record<string, number>;
    tempo: number | null;
    sync: { on_beat: number; by_chance: number } | null;
    transition_sheets: number;
  };
};

export type MusicAnalysis = { tempo: number | null; beats: number[]; energy_db: number[] };

export type RenderKind = "preview" | "1080p" | "4k";

export type Render = {
  id: string;
  version: number;
  kind: RenderKind;
  status: "waiting" | "running" | "done" | "failed" | "cancelled";
  progress: number;
  error: string | null;
  width: number | null;
  height: number | null;
  fps: number | null;
  size: number | null;
  duration: number | null;
  created_at: string;
};

export type Edit = {
  /** Newest first. */
  versions: { version: number; summary: string; created_at: string }[];
  /** version is the edit that answered the request, or null while it is open. */
  requests: { id: number; text: string; version: number | null }[];
  /** Newest first. */
  renders: Render[];
  activity: { text: string; seconds_ago: number } | null;
};

export type SavedTimeline = {
  version: number;
  summary: string;
  timeline: {
    texts?: { content: string; start: number; end: number }[];
    subtitles?: { text: string; start: number; end: number }[];
    music?: { media_id: string } | null;
  };
  errors: string[];
  warnings: string[];
  duration?: number;
  clips?: { name: string; kind: string; media_id: string; start: number; end: number; beat_offset: number | null }[];
};

export type SystemCheck = {
  key: string;
  label: string;
  status: "ok" | "warning" | "missing";
  detail: string;
};

const OFFLINE = "The editing backend is not running. Run start.cmd, then try again.";
const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://127.0.0.1:8000";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

function toError(data: { detail?: string | { loc: string[]; msg: string }[] } | null, status: number) {
  const detail = data?.detail;
  // FastAPI sends a string for app errors and a list for validation errors.
  const message = Array.isArray(detail)
    ? detail.map((d) => `${d.loc.at(-1)}: ${d.msg}`).join(". ")
    : (detail ?? `The backend returned error ${status}.`);
  return new ApiError(message, status);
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
    throw new ApiError(OFFLINE, 0);
  }
  if (response.status === 204) return undefined as T;
  const data = await response.json().catch(() => null);
  if (!response.ok) throw toError(data, response.status);
  return data as T;
}

const projectPath = (id: string) => `/api/projects/${encodeURIComponent(id)}`;
const mediaPath = (projectId: string, id: string) => `${projectPath(projectId)}/media/${encodeURIComponent(id)}`;

export const thumbnailUrl = (projectId: string, id: string) => `${BASE}${mediaPath(projectId, id)}/thumbnail`;
export const fileUrl = (projectId: string, id: string) => `${BASE}${mediaPath(projectId, id)}/file`;

export const sheetUrl = (projectId: string, id: string, number: number) =>
  `${BASE}${mediaPath(projectId, id)}/sheets/${number}`;

export const renderUrl = (projectId: string, id: string, download = false) =>
  `${BASE}${projectPath(projectId)}/renders/${id}/file${download ? "?download=true" : ""}`;

/** Uses XMLHttpRequest because fetch cannot report upload progress. */
export function uploadMedia(
  projectId: string,
  kind: MediaKind,
  file: File,
  onProgress: (fraction: number) => void,
  signal: AbortSignal,
): Promise<Media> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${BASE}${projectPath(projectId)}/media?kind=${kind}`);
    xhr.setRequestHeader("Content-Type", "application/octet-stream");
    xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));
    xhr.responseType = "json";
    xhr.upload.onprogress = (e) => e.lengthComputable && onProgress(e.loaded / e.total);
    xhr.onload = () =>
      xhr.status === 201 ? resolve(xhr.response) : reject(toError(xhr.response, xhr.status));
    xhr.onerror = () => reject(new ApiError("The upload was interrupted. Check that the backend is running.", 0));
    xhr.onabort = () => reject(new ApiError("Cancelled", 0));
    signal.addEventListener("abort", () => xhr.abort());
    xhr.send(file);
  });
}

export const api = {
  listProjects: () => request<Project[]>("/api/projects"),
  getProject: (id: string) => request<Project>(projectPath(id)),
  createProject: (input: ProjectInput) => request<Project>("/api/projects", "POST", input),
  updateProject: (id: string, input: ProjectInput) => request<Project>(projectPath(id), "PATCH", input),
  deleteProject: (id: string) => request<void>(projectPath(id), "DELETE"),
  listMedia: (projectId: string) => request<Media[]>(`${projectPath(projectId)}/media`),
  deleteMedia: (projectId: string, id: string) => request<void>(mediaPath(projectId, id), "DELETE"),
  getAnalysis: <T extends Analysis | MusicAnalysis>(projectId: string, id: string) =>
    request<T>(`${mediaPath(projectId, id)}/analysis`),
  retryAnalysis: (projectId: string, id: string) => request<void>(`${mediaPath(projectId, id)}/analysis`, "POST"),
  getEdit: (projectId: string) => request<Edit>(`${projectPath(projectId)}/edit`),
  getTimeline: (projectId: string, version: number) =>
    request<SavedTimeline>(`${projectPath(projectId)}/timelines/${version}`),
  restoreVersion: (projectId: string, version: number) =>
    request<{ version: number }>(`${projectPath(projectId)}/timelines/${version}/restore`, "POST"),
  addRequest: (projectId: string, text: string) => request<void>(`${projectPath(projectId)}/requests`, "POST", { text }),
  removeRequest: (projectId: string, id: number) => request<void>(`${projectPath(projectId)}/requests/${id}`, "DELETE"),
  startRender: (projectId: string, version: number, kind: RenderKind) =>
    request<Render>(`${projectPath(projectId)}/renders`, "POST", { version, kind }),
  cancelRender: (projectId: string, id: string) => request<void>(`${projectPath(projectId)}/renders/${id}/cancel`, "POST"),
  removeRender: (projectId: string, id: string) => request<void>(`${projectPath(projectId)}/renders/${id}`, "DELETE"),
  system: () => request<SystemCheck[]>("/api/system"),
};

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
