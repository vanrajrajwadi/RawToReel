"use client";

import { Play, Trash2, Upload as UploadIcon } from "lucide-react";
import { useState, type DragEvent } from "react";
import { errorMessage, thumbnailUrl, type Media, type MediaKind } from "@/lib/api";
import { describeMedia, MEDIA_KINDS } from "@/lib/media-kinds";
import { MediaDialog } from "./media-dialog";
import { useProject } from "./project-provider";
import { UploadList } from "./upload-list";

function DropZone({ kind }: { kind: MediaKind }) {
  const { addFiles } = useProject();
  const [over, setOver] = useState(false);
  const { pick, formats, extensions, single } = MEDIA_KINDS[kind];

  function drop(event: DragEvent) {
    event.preventDefault();
    setOver(false);
    const files = [...event.dataTransfer.files];
    if (files.length) addFiles(kind, files);
  }

  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setOver(false);
      }}
      onDrop={drop}
      className={`rounded-lg border border-dashed px-6 py-10 text-center ${
        over ? "border-playhead bg-raised" : "border-control"
      }`}
    >
      <label className="btn btn-primary hover:bg-[#ffc658] has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-playhead">
        <UploadIcon aria-hidden className="size-4" /> {pick}
        <input
          type="file"
          className="sr-only"
          multiple={!single}
          accept={extensions.join(",")}
          onChange={(e) => {
            addFiles(kind, [...(e.target.files ?? [])]);
            e.target.value = ""; // lets the same file be chosen again
          }}
        />
      </label>
      <p className="mt-3 text-sm text-muted">or drop {single ? "it" : "them"} here. {formats}.</p>
    </div>
  );
}

function MediaCard({ media, onOpen }: { media: Media; onOpen: () => void }) {
  const { project, removeMedia, retryAnalysis } = useProject();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function run(action: (id: string) => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await action(media.id);
    } catch (e) {
      setError(errorMessage(e));
    }
    setBusy(false);
  }

  return (
    <li className="overflow-hidden rounded-lg border border-line bg-panel">
      <button
        type="button"
        aria-label={`${media.kind === "photo" ? "View" : "Play"} ${media.name}`}
        className="group relative block aspect-video w-full cursor-pointer bg-black -outline-offset-2"
        onClick={onOpen}
      >
        {/* eslint-disable-next-line @next/next/no-img-element -- already a small local thumbnail */}
        <img
          src={thumbnailUrl(project.id, media.id)}
          alt=""
          loading="lazy"
          className="h-full w-full object-contain"
        />
        {media.kind !== "photo" && (
          <span className="absolute bottom-2 left-2 grid size-8 place-items-center rounded-full bg-black/70 group-hover:bg-playhead group-hover:text-ground">
            <Play aria-hidden className="size-4 fill-current" />
          </span>
        )}
      </button>
      <div className="flex items-start gap-2 py-3 pr-1 pl-4">
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-medium" title={media.name}>{media.name}</p>
          <p className="text-sm text-muted">{describeMedia(media)}</p>
          {(media.kind === "video" || media.kind === "reference") && !media.has_audio && (
            <p className="text-sm text-muted">No sound</p>
          )}
          {media.analysis && (
            <p className={`text-sm ${media.analysis === "failed" ? "text-danger" : "text-muted"}`}>
              {media.analysis === "waiting" && "Waiting to be analysed"}
              {media.analysis === "running" && `Analysing, ${Math.floor(media.analysis_progress * 100)}%`}
              {media.analysis === "done" && `Analysed. Open to see its ${{ video: "scenes", reference: "style", music: "beat", photo: "" }[media.kind]}`}
              {media.analysis === "failed" && media.analysis_error}
            </p>
          )}
          {media.analysis === "failed" && (
            <button type="button" className="btn btn-quiet mt-2" disabled={busy} onClick={() => run(retryAnalysis)}>
              Analyse again
            </button>
          )}
          {error && <p role="alert" className="mt-1 text-sm text-danger">{error}</p>}
        </div>
        <button
          type="button"
          aria-label={`Remove ${media.name}`}
          title="Remove (moves to storage/trash)"
          disabled={busy}
          className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-md text-muted hover:text-danger disabled:opacity-50"
          onClick={() => run(removeMedia)}
        >
          <Trash2 aria-hidden className="size-4" />
        </button>
      </div>
    </li>
  );
}

export function MediaStep({ kind }: { kind: MediaKind }) {
  const { project, media, uploads } = useProject();
  const [openId, setOpenId] = useState<string>();
  const { title, intro, empty, single } = MEDIA_KINDS[kind];
  const items = media.filter((m) => m.kind === kind);
  const open = items.find((m) => m.id === openId);
  const pending = uploads.filter((u) => u.kind === kind);
  const full = single && (items.length > 0 || pending.some((u) => u.status !== "failed"));

  return (
    <section aria-labelledby="step-title" className="min-w-0 space-y-6">
      <div>
        <h2 id="step-title" className="text-xl font-semibold">{title}</h2>
        <p className="mt-1 max-w-prose text-muted">{intro}</p>
      </div>
      {!full && <DropZone kind={kind} />}
      {pending.length > 0 && <UploadList uploads={pending} />}
      {items.length > 0 ? (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {items.map((m) => (
            <MediaCard key={m.id} media={m} onOpen={() => setOpenId(m.id)} />
          ))}
        </ul>
      ) : (
        pending.length === 0 && <p className="text-sm text-muted">{empty}</p>
      )}
      {full && items.length > 0 && (
        <p className="text-sm text-muted">To use a different reference, remove this one first.</p>
      )}
      {open && <MediaDialog projectId={project.id} media={open} onClose={() => setOpenId(undefined)} />}
    </section>
  );
}
