"use client";

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, errorMessage, type Edit } from "@/lib/api";

type EditContext = {
  edit?: Edit;
  error?: string;
  refresh: () => Promise<void>;
};

const Context = createContext<EditContext | null>(null);

export function useEdit() {
  const value = useContext(Context);
  if (!value) throw new Error("useEdit must be used inside EditProvider");
  return value;
}

/** Keeps versions, requests and renders fresh, because Claude changes them from outside the browser. */
export function EditProvider({ projectId, children }: { projectId: string; children: ReactNode }) {
  const [edit, setEdit] = useState<Edit>();
  const [error, setError] = useState<string>();

  const refresh = useCallback(async () => {
    try {
      setEdit(await api.getEdit(projectId));
      setError(undefined);
    } catch (e) {
      setError(errorMessage(e));
    }
  }, [projectId]);

  useEffect(() => {
    let timer: ReturnType<typeof setTimeout>;
    let stopped = false;
    async function poll() {
      if (!document.hidden) await refresh();
      if (!stopped) timer = setTimeout(poll, 2000);
    }
    void poll();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [refresh]);

  return <Context value={{ edit, error, refresh }}>{children}</Context>;
}
