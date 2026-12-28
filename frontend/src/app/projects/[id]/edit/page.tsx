"use client";

import { Check, Circle, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { ChangeRequests, CopyCommand } from "@/components/change-requests";
import { useEdit } from "@/components/edit-provider";
import { ErrorNote } from "@/components/error-note";
import { useProject } from "@/components/project-provider";
import { RenderStatus } from "@/components/render-status";
import { api, errorMessage } from "@/lib/api";

const ago = (seconds: number) =>
  seconds < 60 ? "just now" : seconds < 3600 ? `${Math.floor(seconds / 60)} min ago` : "over an hour ago";

function Readiness() {
  const { media, uploads } = useProject();
  const count = (kind: string) => media.filter((m) => m.kind === kind).length;
  const busy = uploads.some((u) => u.status !== "failed")
    || media.some((m) => m.analysis === "waiting" || m.analysis === "running");
  const failed = media.filter((m) => m.analysis === "failed").length;
  const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
  const footage = count("video") + count("photo") > 0;
  const rows = [
    { state: footage ? "ok" : "todo", text: footage ? `${plural(count("video"), "video")} and ${plural(count("photo"), "photo")}` : "Add videos or photos" },
    { state: count("music") ? "ok" : "optional", text: count("music") ? plural(count("music"), "music track") : "No music. The edit will not follow a beat" },
    { state: count("reference") ? "ok" : "optional", text: count("reference") ? "Reference video" : "No reference. Claude chooses the style from your brief" },
    failed
      ? { state: "warning", text: `${plural(failed, "file")} could not be analysed` }
      : { state: busy ? "todo" : "ok", text: busy ? "Still uploading or analysing. Wait until this is finished" : "Everything is analysed" },
  ];
  const icons = {
    ok: <Check aria-label="Ready" className="size-4 text-ok" />,
    todo: <Circle aria-label="Not ready" className="size-4 text-playhead" />,
    optional: <Circle aria-label="Optional" className="size-4 text-muted" />,
    warning: <TriangleAlert aria-label="Problem" className="size-4 text-danger" />,
  };
  return (
    <ul className="space-y-2 text-sm">
      {rows.map(({ state, text }) => (
        <li key={text} className={`flex items-center gap-2.5 ${state === "optional" ? "text-muted" : ""}`}>
          {icons[state as keyof typeof icons]}
          {text}
        </li>
      ))}
    </ul>
  );
}

function Versions() {
  const { project } = useProject();
  const { edit, refresh } = useEdit();
  const [error, setError] = useState<string>();
  const [busy, setBusy] = useState(false);
  const versions = edit?.versions ?? [];
  if (!versions.length) return null;

  async function restore(version: number) {
    setBusy(true);
    setError(undefined);
    try {
      await api.restoreVersion(project.id, version);
      await refresh();
    } catch (e) {
      setError(errorMessage(e));
    }
    setBusy(false);
  }

  return (
    <section aria-labelledby="versions-title">
      <h3 id="versions-title" className="font-semibold">Versions</h3>
      {error && <p role="alert" className="mt-2 text-sm text-danger">{error}</p>}
      <ol className="mt-3 divide-y divide-line border-y border-line">
        {versions.map((v, index) => (
          <li key={v.version} className="flex flex-wrap items-center gap-x-4 gap-y-2 py-3">
            <span className="w-10 font-mono text-sm text-playhead">v{v.version}</span>
            <div className="min-w-48 flex-1">
              <p className="text-sm wrap-anywhere">{v.summary}</p>
              <p className="text-sm text-muted">
                {new Date(v.created_at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })}
              </p>
            </div>
            <Link className="btn btn-quiet" href={`/projects/${project.id}/preview?v=${v.version}`}>Watch</Link>
            {index > 0 && (
              <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => restore(v.version)}>
                Restore
              </button>
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}

export default function EditStep() {
  const { project, media, draft } = useProject();
  const { edit, error, refresh } = useEdit();
  const started = Boolean(edit?.versions.length);
  const ready = media.some((m) => m.kind === "video" || m.kind === "photo");
  const preview = edit?.renders.find((r) => r.kind === "preview");
  const activity = edit?.activity;

  return (
    <section aria-labelledby="step-title" className="min-w-0 space-y-6">
      <div>
        <h2 id="step-title" className="text-xl font-semibold">Edit with Claude</h2>
        <p className="mt-1 max-w-prose text-muted">
          Claude Code looks at your footage, plans the edit and checks the result. It uses your Claude plan, with no API costs.
        </p>
      </div>
      {error && <ErrorNote message={error} onRetry={refresh} />}
      {activity && activity.seconds_ago < 3600 && (
        <p role="status" className="flex items-center gap-3 rounded-lg border border-line bg-panel p-4 text-sm">
          <span aria-hidden className={`size-2 shrink-0 rounded-full ${activity.seconds_ago < 90 ? "bg-playhead motion-safe:animate-pulse" : "bg-control"}`} />
          <span className="min-w-0 flex-1 wrap-anywhere">Claude: {activity.text}</span>
          <span className="text-muted">{ago(activity.seconds_ago)}</span>
        </p>
      )}
      {preview && preview.status !== "done" && <RenderStatus render={preview} />}
      {!started && (
        <div className="space-y-5 rounded-lg border border-line bg-panel p-5">
          <Readiness />
          {draft && <p className="text-sm text-playhead">Your brief has unsaved changes, which Claude cannot see yet.</p>}
          {ready && (
            <div>
              <p className="mb-2 text-sm">Open Claude Code in the RawToReel folder and send:</p>
              <CopyCommand text={`/edit-video ${project.id}`} />
              <p className="mt-1 max-w-prose text-sm text-muted">
                The first time, Claude Code asks whether to use the project&apos;s “rawtoreel” tools. Allow it.
              </p>
            </div>
          )}
        </div>
      )}
      {started && <ChangeRequests />}
      <Versions />
    </section>
  );
}
