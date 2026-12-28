"use client";

import { useCallback } from "react";
import { api, errorMessage, type Media, type MusicAnalysis } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

export function MusicReport({ projectId, media }: { projectId: string; media: Media }) {
  const load = useCallback(() => api.getAnalysis<MusicAnalysis>(projectId, media.id), [projectId, media.id]);
  const { data, error } = useLoad(load);
  if (error) return <p className="p-4 text-sm text-danger">{errorMessage(error)}</p>;
  if (!data) return <p className="p-4 text-sm text-muted">Loading the beat…</p>;
  return (
    <p className="p-4 text-sm">
      {data.tempo
        ? `${Math.round(data.tempo)} beats per minute, ${data.beats.length} beats found. Cuts can follow them.`
        : "No steady beat found. Cuts will follow the picture instead."}
    </p>
  );
}
