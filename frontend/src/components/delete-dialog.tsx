"use client";

import { useEffect, useRef, useState } from "react";
import { api, errorMessage, type Project } from "@/lib/api";

type Props = { project: Project; onClose: () => void; onDeleted: () => void };

export function DeleteDialog({ project, onClose, onDeleted }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  useEffect(() => ref.current?.showModal(), []);

  async function confirm() {
    setBusy(true);
    setError(undefined);
    try {
      await api.deleteProject(project.id);
      onDeleted();
    } catch (e) {
      setError(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby="delete-title"
      className="m-auto w-[min(28rem,calc(100%-2rem))] rounded-lg border border-line bg-panel p-6 text-ink backdrop:bg-black/70"
    >
      <h2 id="delete-title" className="text-lg font-semibold wrap-anywhere">Delete “{project.name}”?</h2>
      <p className="mt-2 text-sm text-muted">
        It leaves your project list. Its files move to the storage/trash folder and are not erased.
      </p>
      {error && <p role="alert" className="mt-3 text-sm text-danger">{error}</p>}
      <div className="mt-6 flex justify-end gap-3">
        <button type="button" className="btn btn-quiet" onClick={() => ref.current?.close()}>
          Keep project
        </button>
        <button
          type="button"
          className="btn bg-danger text-ground enabled:hover:bg-[#ffa395]"
          disabled={busy}
          onClick={confirm}
        >
          {busy ? "Deleting…" : "Delete project"}
        </button>
      </div>
    </dialog>
  );
}
