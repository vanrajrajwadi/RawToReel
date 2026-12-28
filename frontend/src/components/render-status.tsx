"use client";

import { useState } from "react";
import { api, errorMessage, type Render } from "@/lib/api";
import { useEdit } from "./edit-provider";
import { useProject } from "./project-provider";

const LABEL = { preview: "Preview", "1080p": "1080p export", "4k": "4K export" };

/** Progress of a render that has not finished, or the reason it failed. */
export function RenderStatus({ render }: { render: Render }) {
  const { project } = useProject();
  const { refresh } = useEdit();
  const [error, setError] = useState<string>();
  const name = `${LABEL[render.kind]} of version ${render.version}`;

  async function run(action: () => Promise<unknown>) {
    setError(undefined);
    try {
      await action();
      await refresh();
    } catch (e) {
      setError(errorMessage(e));
    }
  }

  const active = render.status === "waiting" || render.status === "running";
  const percent = Math.floor(render.progress * 100);
  return (
    <div className="rounded-lg border border-line bg-panel p-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 text-sm font-medium">
          {render.status === "waiting" && `${name} is waiting for another render`}
          {render.status === "running" && `Rendering ${name.charAt(0).toLowerCase()}${name.slice(1)}`}
          {render.status === "failed" && `${name} failed`}
          {render.status === "cancelled" && `${name} was cancelled`}
        </p>
        {render.status === "running" && <span className="font-mono text-sm text-muted">{percent}%</span>}
        <button
          type="button"
          className="btn btn-quiet"
          onClick={() =>
            run(() =>
              active ? api.cancelRender(project.id, render.id) : api.startRender(project.id, render.version, render.kind),
            )
          }
        >
          {active ? "Cancel" : "Render again"}
        </button>
      </div>
      {active && (
        <div
          role="progressbar"
          aria-label={name}
          aria-valuenow={percent}
          className="mt-3 h-1.5 overflow-hidden rounded-full bg-raised"
        >
          <div className="h-full bg-playhead transition-[width] duration-500" style={{ width: `${percent}%` }} />
        </div>
      )}
      {(error || render.error) && <p role="alert" className="mt-2 text-sm text-danger">{error ?? render.error}</p>}
    </div>
  );
}
