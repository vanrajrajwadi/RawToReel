"use client";

import { createContext, useCallback, useContext, useEffect, useRef, useState, type Dispatch, type ReactNode, type SetStateAction } from "react";
import { api, ApiError, errorMessage, uploadMedia, type Media, type MediaKind, type Project, type ProjectInput } from "@/lib/api";
import { MEDIA_KINDS } from "@/lib/media-kinds";

export type Upload = {
  key: number;
  kind: MediaKind;
  file: File;
  status: "waiting" | "uploading" | "failed";
  progress: number;
  error?: string;
  canRetry?: boolean;
};

type ProjectContext = {
  project: Project;
  setProject: (project: Project) => void;
  /** Brief edits that are not saved yet. */
  draft: ProjectInput | null;
  setDraft: Dispatch<SetStateAction<ProjectInput | null>>;
  media: Media[];
  removeMedia: (id: string) => Promise<void>;
  retryAnalysis: (id: string) => Promise<void>;
  uploads: Upload[];
  addFiles: (kind: MediaKind, files: File[]) => void;
  retryUpload: (key: number) => void;
  dropUpload: (key: number) => void;
};

const Context = createContext<ProjectContext | null>(null);

export function useProject() {
  const value = useContext(Context);
  if (!value) throw new Error("useProject must be used inside ProjectProvider");
  return value;
}

let nextKey = 0;

/** Lives in the project layout, so uploads continue while you move between steps. */
export function ProjectProvider(props: { project: Project; media: Media[]; children: ReactNode }) {
  const [project, setProject] = useState(props.project);
  const [draft, setDraft] = useState<ProjectInput | null>(null);
  const [media, setMedia] = useState(props.media);
  const [uploads, setUploads] = useState<Upload[]>([]);
  const running = useRef<{ key: number; controller: AbortController }>(null);
  const projectId = project.id;

  const patch = useCallback((key: number, change: Partial<Upload>) => {
    setUploads((list) => list.map((u) => (u.key === key ? { ...u, ...change } : u)));
  }, []);

  // One upload at a time: they all share the same disk.
  const next = uploads.find((u) => u.status === "waiting");
  const busy = uploads.some((u) => u.status === "uploading");
  useEffect(() => {
    if (!next || busy || running.current) return;
    const { key, kind, file } = next;
    const controller = new AbortController();
    running.current = { key, controller };

    const finish = () => {
      if (running.current?.controller === controller) running.current = null;
    };
    async function run() {
      patch(key, { status: "uploading", progress: 0, error: undefined });
      try {
        const added = await uploadMedia(projectId, kind, file, (progress) => patch(key, { progress }), controller.signal);
        finish();
        setMedia((list) => [...list, added]);
        setUploads((list) => list.filter((u) => u.key !== key));
      } catch (error) {
        finish();
        // 415 and 422 mean the file itself is the problem, so sending it again cannot help.
        const canRetry = !(error instanceof ApiError && [415, 422].includes(error.status));
        patch(key, { status: "failed", progress: 0, error: errorMessage(error), canRetry });
      }
    }
    void run();
  }, [next, busy, projectId, patch]);

  useEffect(() => () => running.current?.controller.abort(), []);

  const analysing = media.some((m) => m.analysis === "waiting" || m.analysis === "running");
  useEffect(() => {
    if (!analysing) return;
    const timer = setInterval(async () => {
      const latest = await api.listMedia(projectId).catch(() => []); // try again on the next tick
      // Only update known files, so a slow reply cannot bring back a removed one.
      setMedia((list) => list.map((m) => latest.find((l) => l.id === m.id) ?? m));
    }, 1500);
    return () => clearInterval(timer);
  }, [analysing, projectId]);

  const risk =
    busy || next ? "Leaving cancels the uploads that are still running." : draft ? "Your changes are not saved yet." : "";
  useEffect(() => {
    if (!risk) return;
    const base = `/projects/${projectId}`;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    // Links inside the app do not trigger beforeunload, so ask before they leave this project.
    const confirmLink = (event: MouseEvent) => {
      const link = event.target instanceof Element ? event.target.closest("a") : null;
      if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
      if (link.pathname === base || link.pathname.startsWith(`${base}/`)) return;
      if (!window.confirm(`${risk} Leave this project?`)) {
        event.preventDefault();
        event.stopPropagation();
      }
    };
    window.addEventListener("beforeunload", warn);
    document.addEventListener("click", confirmLink, true);
    return () => {
      window.removeEventListener("beforeunload", warn);
      document.removeEventListener("click", confirmLink, true);
    };
  }, [risk, projectId]);

  function addFiles(kind: MediaKind, files: File[]) {
    const { extensions, formats, single } = MEDIA_KINDS[kind];
    const added = files.map((file, index): Upload => {
      const supported = extensions.some((ext) => file.name.toLowerCase().endsWith(ext));
      const error = !supported
        ? `This file type is not supported. Use ${formats}.`
        : single && index > 0
          ? "Only one reference video is used, so this one was skipped."
          : undefined;
      return { key: nextKey++, kind, file, progress: 0, status: error ? "failed" : "waiting", error };
    });
    setUploads((list) => [...list, ...added]);
  }

  function dropUpload(key: number) {
    if (running.current?.key === key) {
      running.current.controller.abort();
      running.current = null; // lets the next file start
    }
    setUploads((list) => list.filter((u) => u.key !== key));
  }

  async function removeMedia(id: string) {
    try {
      await api.deleteMedia(projectId, id);
    } catch (error) {
      // Already gone is the result we wanted.
      if (!(error instanceof ApiError && error.status === 404)) throw error;
    }
    setMedia((list) => list.filter((m) => m.id !== id));
  }

  async function retryAnalysis(id: string) {
    await api.retryAnalysis(projectId, id);
    setMedia((list) => list.map((m) => (m.id === id ? { ...m, analysis: "waiting" } : m)));
  }

  const value = {
    project,
    setProject,
    draft,
    setDraft,
    media,
    removeMedia,
    retryAnalysis,
    uploads,
    addFiles,
    retryUpload: (key: number) => patch(key, { status: "waiting", error: undefined }),
    dropUpload,
  };
  return <Context value={value}>{props.children}</Context>;
}
