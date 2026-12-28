"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useRef, useState } from "react";
import { ChangeRequests } from "@/components/change-requests";
import { useEdit } from "@/components/edit-provider";
import { ErrorNote } from "@/components/error-note";
import { useProject } from "@/components/project-provider";
import { RenderStatus } from "@/components/render-status";
import { api, errorMessage, renderUrl, thumbnailUrl, type Render, type SavedTimeline } from "@/lib/api";
import { formatTime } from "@/lib/media-kinds";
import { useLoad } from "@/lib/use-load";

function Strip({ saved, time, onSeek }: { saved: SavedTimeline; time: number; onSeek: (time: number) => void }) {
  const { project, media } = useProject();
  const total = saved.duration ?? 0;
  const clips = saved.clips ?? [];
  if (!total) return null;
  const place = (start: number, end: number) => ({
    left: `${(start / total) * 100}%`,
    width: `${((Math.min(end, total) - start) / total) * 100}%`,
  });
  const words = [
    ...(saved.timeline.texts ?? []).map((t) => ({ ...t, label: t.content })),
    ...(saved.timeline.subtitles ?? []).map((t) => ({ ...t, label: t.text })),
  ];
  const music = saved.timeline.music && media.find((m) => m.id === saved.timeline.music?.media_id);
  const timed = clips.filter((c) => c.beat_offset !== null);
  const onBeat = timed.filter((c) => Math.abs(c.beat_offset ?? 1) <= 0.1).length;

  return (
    <section aria-label="Timeline" className="rounded-lg border border-line bg-panel p-4">
      <div className="relative space-y-1.5">
        <ol className="relative h-14">
          {clips.map((clip, index) => (
            <li key={index} className="absolute inset-y-0" style={place(clip.start, clips[index + 1]?.start ?? clip.end)}>
              <button
                type="button"
                title={`${index + 1}. ${clip.name}, ${clip.start.toFixed(1)} to ${clip.end.toFixed(1)} s`}
                aria-label={`Go to shot ${index + 1}, ${clip.name}, at ${clip.start.toFixed(1)} seconds`}
                className={`h-full w-full cursor-pointer overflow-hidden rounded-xs border bg-cover bg-center ${
                  time >= clip.start && time < (clips[index + 1]?.start ?? Infinity) ? "border-playhead" : "border-ground"
                }`}
                style={{ backgroundImage: `url("${thumbnailUrl(project.id, clip.media_id)}")` }}
                onClick={() => onSeek(clip.start)}
              />
            </li>
          ))}
        </ol>
        {words.length > 0 && (
          <div className="relative h-6">
            {words.map((word, index) => (
              <span
                key={index}
                title={word.label}
                className="absolute inset-y-0 truncate rounded-xs border border-control bg-raised px-1.5 text-xs leading-6"
                style={place(word.start, word.end)}
              >
                {word.label}
              </span>
            ))}
          </div>
        )}
        {music && (
          <p className="h-6 truncate rounded-xs border border-ok/50 bg-ok/10 px-1.5 text-xs leading-6">{music.name}</p>
        )}
        <span
          aria-hidden
          className="pointer-events-none absolute inset-y-0 w-0.5 bg-playhead"
          style={{ left: `${Math.min(100, (time / total) * 100)}%` }}
        />
      </div>
      <p className="mt-3 text-sm text-muted">
        {formatTime(total)} long, {clips.length} {clips.length === 1 ? "shot" : "shots"}
        {timed.length > 0 && `, ${onBeat} of ${timed.length} changes on a beat`}
      </p>
    </section>
  );
}

function Version({ version, render }: { version: number; render?: Render }) {
  const { project } = useProject();
  const { refresh } = useEdit();
  const player = useRef<HTMLVideoElement>(null);
  const [time, setTime] = useState(0);
  const [problem, setProblem] = useState<string>();
  const load = useCallback(() => api.getTimeline(project.id, version), [project.id, version]);
  const { data: saved, error, reload } = useLoad(load);
  const [w, h] = project.aspect_ratio.split(":").map(Number);
  const done = render?.status === "done";
  const outdated = done && render.width && render.height
    && (Math.abs(render.width / render.height - w / h) > 0.01 || render.fps !== project.fps);

  async function again() {
    try {
      await api.startRender(project.id, version, "preview");
      await refresh();
    } catch (e) {
      setProblem(errorMessage(e));
    }
  }

  return (
    <div className="space-y-4">
      {outdated && (
        <ErrorNote message="The frame shape or rate changed after this preview was made." onRetry={again} />
      )}
      {problem && <ErrorNote message={problem} />}
      {done ? (
        <video
          ref={player}
          key={render.id}
          src={renderUrl(project.id, render.id)}
          controls
          playsInline
          className="mx-auto max-h-[65vh] w-full rounded-lg bg-black"
          style={{ aspectRatio: `${render.width} / ${render.height}` }}
          onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
          onError={() => setProblem("The preview could not be played. Check that the backend is running.")}
        />
      ) : render ? (
        <RenderStatus render={render} />
      ) : (
        <button type="button" className="btn btn-primary" onClick={again}>Render this version</button>
      )}
      {error ? <ErrorNote message={errorMessage(error)} onRetry={reload} /> : null}
      {saved && (
        <>
          {done && (
            <Strip
              saved={saved}
              time={time}
              onSeek={(to) => {
                if (player.current) player.current.currentTime = to + 0.01;
              }}
            />
          )}
          <p className="max-w-prose wrap-anywhere">{saved.summary}</p>
          {[...saved.errors, ...saved.warnings].length > 0 && (
            <details className="text-sm text-muted">
              <summary className="cursor-pointer">Notes from the timeline check ({saved.errors.length + saved.warnings.length})</summary>
              <ul className="mt-2 list-disc space-y-1 pl-5">
                {[...saved.errors, ...saved.warnings].map((note) => <li key={note}>{note}</li>)}
              </ul>
            </details>
          )}
        </>
      )}
    </div>
  );
}

export default function PreviewStep() {
  const { project } = useProject();
  const { edit, error, refresh } = useEdit();
  const router = useRouter();
  const wanted = Number(useSearchParams().get("v"));
  const versions = edit?.versions ?? [];
  const version = versions.find((v) => v.version === wanted)?.version ?? versions[0]?.version;
  const own = edit?.renders.filter((r) => r.kind === "preview" && r.version === version) ?? [];
  // A finished preview stays watchable when a newer attempt was cancelled or failed.
  const render = own.find((r) => r.status === "waiting" || r.status === "running") ?? own.find((r) => r.status === "done") ?? own[0];

  return (
    <section aria-labelledby="step-title" className="min-w-0 space-y-6">
      <div className="flex flex-wrap items-center gap-4">
        <h2 id="step-title" className="flex-1 text-xl font-semibold">Preview</h2>
        {versions.length > 0 && (
          <>
            <label htmlFor="version" className="sr-only">Version</label>
            <select
              id="version"
              className="field w-auto"
              value={version}
              onChange={(e) => router.replace(`/projects/${project.id}/preview?v=${e.target.value}`)}
            >
              {versions.map((v, index) => (
                <option key={v.version} value={v.version}>Version {v.version}{index === 0 ? " (latest)" : ""}</option>
              ))}
            </select>
            <Link className="btn btn-primary" href={`/projects/${project.id}/export?v=${version}`}>Export</Link>
          </>
        )}
      </div>
      {error && <ErrorNote message={error} onRetry={refresh} />}
      {edit && version === undefined && (
        <div className="rounded-lg border border-dashed border-control px-6 py-12 text-center">
          <p className="text-muted">There is no edit yet. Claude makes the first one.</p>
          <Link className="btn btn-primary mt-4" href={`/projects/${project.id}/edit`}>Edit with Claude</Link>
        </div>
      )}
      {version !== undefined && (
        <>
          <Version key={version} version={version} render={render} />
          <ChangeRequests />
        </>
      )}
    </section>
  );
}
