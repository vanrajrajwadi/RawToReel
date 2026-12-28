"use client";

import { X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { fileUrl, type Media } from "@/lib/api";
import { MusicReport } from "./music-report";
import { SceneReport } from "./scene-report";

export function MediaDialog({ projectId, media, onClose }: { projectId: string; media: Media; onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [failed, setFailed] = useState(false);
  const src = fileUrl(projectId, media.id);
  const fit = "mx-auto max-h-[75dvh] max-w-full";

  useEffect(() => ref.current?.showModal(), []);

  return (
    <dialog
      ref={ref}
      onClose={onClose}
      aria-labelledby="media-title"
      className="m-auto w-[min(60rem,calc(100%-2rem))] rounded-lg border border-line bg-panel text-ink backdrop:bg-black/80"
    >
      <div className="flex items-center gap-3 py-2 pr-2 pl-4">
        <h2 id="media-title" className="min-w-0 flex-1 truncate font-medium">{media.name}</h2>
        <button
          type="button"
          aria-label="Close"
          className="grid size-10 cursor-pointer place-items-center rounded-md text-muted hover:text-ink"
          onClick={() => ref.current?.close()}
        >
          <X aria-hidden className="size-5" />
        </button>
      </div>
      <div className="bg-black">
        {failed ? (
          <p className="p-10 text-center text-muted">
            Your browser cannot play this format. The file is saved and can still be edited.
          </p>
        ) : media.kind === "photo" ? (
          // The original is served by the local backend, so there is nothing to optimise.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={src} alt={media.name} className={fit} onError={() => setFailed(true)} />
        ) : media.kind === "music" ? (
          <audio src={src} controls autoPlay className="w-full p-6" onError={() => setFailed(true)} />
        ) : (
          <video src={src} controls autoPlay playsInline className={fit} onError={() => setFailed(true)} />
        )}
      </div>
      {media.analysis === "done" &&
        (media.kind === "music" ? (
          <MusicReport projectId={projectId} media={media} />
        ) : (
          <SceneReport projectId={projectId} media={media} />
        ))}
    </dialog>
  );
}
