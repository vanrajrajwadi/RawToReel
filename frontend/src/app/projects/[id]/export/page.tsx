"use client";

import { Download, Trash2 } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useEdit } from "@/components/edit-provider";
import { ErrorNote } from "@/components/error-note";
import { useProject } from "@/components/project-provider";
import { RenderStatus } from "@/components/render-status";
import { api, errorMessage, renderUrl, type RenderKind } from "@/lib/api";
import { formatSize, formatTime } from "@/lib/media-kinds";

const SIZES = {
  "16:9": { "1080p": "1920 × 1080", "4k": "3840 × 2160" },
  "9:16": { "1080p": "1080 × 1920", "4k": "2160 × 3840" },
  "1:1": { "1080p": "1080 × 1080", "4k": "2160 × 2160" },
};

export default function ExportStep() {
  const { project } = useProject();
  const { edit, error, refresh } = useEdit();
  const wanted = Number(useSearchParams().get("v"));
  const [chosen, setChosen] = useState<number>();
  const [quality, setQuality] = useState<"1080p" | "4k">(project.resolution);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState<string>();
  const versions = edit?.versions ?? [];
  const version = versions.find((v) => v.version === (chosen ?? wanted))?.version ?? versions[0]?.version;
  const exports = edit?.renders.filter((r) => r.kind !== "preview") ?? [];
  const finished = exports.filter((r) => r.status === "done");
  const active = exports.filter((r) => r.status === "waiting" || r.status === "running");
  // Only the latest attempt matters once nothing is running.
  const failed = !active.length && exports[0]?.status === "failed" ? [exports[0]] : [];

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setProblem(undefined);
    try {
      await action();
      await refresh();
    } catch (e) {
      setProblem(errorMessage(e));
    }
    setBusy(false);
  }

  return (
    <section aria-labelledby="step-title" className="min-w-0 space-y-6">
      <div>
        <h2 id="step-title" className="text-xl font-semibold">Export</h2>
        <p className="mt-1 max-w-prose text-muted">
          Makes the finished MP4 on this computer. The preview is smaller so it renders quickly; exports are full quality.
        </p>
      </div>
      {error && <ErrorNote message={error} onRetry={refresh} />}
      {problem && <ErrorNote message={problem} />}
      {edit && version === undefined && (
        <div className="rounded-lg border border-dashed border-control px-6 py-12 text-center">
          <p className="text-muted">There is nothing to export yet. Claude makes the first edit.</p>
          <Link className="btn btn-primary mt-4" href={`/projects/${project.id}/edit`}>Edit with Claude</Link>
        </div>
      )}
      {version !== undefined && (
        <form
          className="flex flex-wrap items-end gap-6 rounded-lg border border-line bg-panel p-5"
          onSubmit={(event) => {
            event.preventDefault();
            void run(() => api.startRender(project.id, version, quality as RenderKind));
          }}
        >
          <div>
            <label htmlFor="version" className="label">Version</label>
            <select id="version" className="field w-auto" value={version} onChange={(e) => setChosen(Number(e.target.value))}>
              {versions.map((v, index) => (
                <option key={v.version} value={v.version}>Version {v.version}{index === 0 ? " (latest)" : ""}</option>
              ))}
            </select>
          </div>
          <fieldset>
            <legend className="label">Size</legend>
            <div className="flex gap-2">
              {(["1080p", "4k"] as const).map((q) => (
                <label key={q} className="flex min-h-11 cursor-pointer items-center gap-2 rounded-md border border-control px-3 text-sm has-checked:border-playhead has-checked:bg-raised">
                  <input type="radio" name="quality" className="accent-playhead" checked={quality === q} onChange={() => setQuality(q)} />
                  <span>{q === "4k" ? "4K" : q} <span className="text-muted">{SIZES[project.aspect_ratio][q]}</span></span>
                </label>
              ))}
            </div>
          </fieldset>
          <button type="submit" className="btn btn-primary min-h-11" disabled={busy}>Export video</button>
          {quality === "4k" && (
            <p className="w-full text-sm text-muted">4K takes several times longer. It only looks sharper if your footage is larger than 1080p.</p>
          )}
        </form>
      )}
      {[...active, ...failed].map((render) => <RenderStatus key={render.id} render={render} />)}
      {finished.length > 0 && (
        <section aria-labelledby="files-title">
          <h3 id="files-title" className="font-semibold">Finished videos</h3>
          <ul className="mt-3 divide-y divide-line border-y border-line">
            {finished.map((r) => (
              <li key={r.id} className="flex flex-wrap items-center gap-3 py-3">
                <div className="min-w-48 flex-1">
                  <p className="text-sm font-medium">Version {r.version}, {r.kind === "4k" ? "4K" : r.kind}</p>
                  <p className="text-sm text-muted">
                    {formatTime(r.duration ?? 0)}, {r.width} × {r.height}, {r.fps} fps, {formatSize(r.size ?? 0)}
                  </p>
                </div>
                <a className="btn btn-primary" href={renderUrl(project.id, r.id, true)}>
                  <Download aria-hidden className="size-4" /> Download
                </a>
                <button
                  type="button"
                  aria-label={`Delete version ${r.version} ${r.kind}`}
                  title="Delete this file. You can export it again"
                  disabled={busy}
                  className="grid size-10 cursor-pointer place-items-center rounded-md text-muted hover:text-danger disabled:opacity-50"
                  onClick={() => run(() => api.removeRender(project.id, r.id))}
                >
                  <Trash2 aria-hidden className="size-4" />
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </section>
  );
}
