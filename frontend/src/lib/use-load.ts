"use client";

import { useCallback, useEffect, useState } from "react";

type State<T> = { data?: T; error?: unknown };

/** Runs `load` on mount and whenever it changes. `load` must be a stable function. */
export function useLoad<T>(load: () => Promise<T>) {
  const [state, setState] = useState<State<T>>({});
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let current = true;
    load().then(
      (data) => current && setState({ data }),
      (error) => current && setState({ error }),
    );
    return () => {
      current = false;
    };
  }, [load, attempt]);

  const reload = useCallback(() => setAttempt((n) => n + 1), []);
  return { ...state, reload };
}
