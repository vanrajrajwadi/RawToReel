"use client";

import { useCallback } from "react";
import { api, errorMessage, sheetUrl, type Analysis, type Media } from "@/lib/api";
import { formatTime } from "@/lib/media-kinds";
import { useLoad } from "@/lib/use-load";
import { StyleReport } from "./style-report";

const CELL = "py-2 pr-4 align-top";

/** The same measurements and frames Claude will work from. */
export function SceneReport({ projectId, media }: { projectId: string; media: Media }) {
  const load = useCallback(() => api.getAnalysis<Analysis>(projectId, media.id), [projectId, media.id]);
  const { data, error } = useLoad(load);

  if (error) return <p className="p-4 text-sm text-danger">{errorMessage(error)}</p>;
  if (!data) return <p className="p-4 text-sm text-muted">Loading scenes…</p>;

  return (
    <div className="space-y-6 p-4">
      {data.warning && <p className="text-sm text-playhead">{data.warning}</p>}
      {data.style && <StyleReport style={data.style} />}
      <section aria-labelledby="scenes-title">
        <h3 id="scenes-title" className="font-semibold">
          {data.scenes.length === 1 ? "1 scene" : `${data.scenes.length} scenes`}
        </h3>
        {data.moments.length > 0 && (
          <p className="mt-1 text-sm text-muted">Most movement at {data.moments.map(formatTime).join(", ")}</p>
        )}
        <div className="mt-3 max-h-72 overflow-auto" tabIndex={0} role="region" aria-labelledby="scenes-title">
          <table className="w-full text-left text-sm tabular-nums">
            <thead className="sticky top-0 bg-panel text-muted">
              <tr>
                {["Scene", "Time", "Camera", "Sound", "Check"].map((name) => (
                  <th key={name} scope="col" className={`${CELL} font-medium`}>{name}</th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-line border-t border-line">
              {data.scenes.map((s) => (
                <tr key={s.number}>
                  <td className={CELL}>{s.number}</td>
                  <td className={`${CELL} whitespace-nowrap`}>{s.start.toFixed(1)}–{s.end.toFixed(1)} s</td>
                  <td className={CELL}>
                    {s.camera.length === 1
                      ? s.camera[0].motion
                      : s.camera.map((c) => (
                          <span key={c.start} className="block">
                            {c.motion} from {c.start.toFixed(1)} s
                          </span>
                        ))}
                  </td>
                  <td className={`${CELL} whitespace-nowrap`}>
                    {s.loudness_db === null ? "none" : s.loudness_db < -60 ? "silent" : `${s.loudness_db} dB`}
                  </td>
                  <td className={`${CELL} text-playhead`}>{s.issues.join(", ")}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section aria-labelledby="frames-title">
        <h3 id="frames-title" className="mb-3 font-semibold">Frames for Claude</h3>
        <div className="space-y-3">
          {Array.from({ length: data.sheets + (data.style?.transition_sheets ?? 0) }, (_, i) => (
            // eslint-disable-next-line @next/next/no-img-element -- served by the local backend
            <img
              key={i}
              src={sheetUrl(projectId, media.id, i + 1)}
              alt={`Frames from ${media.name}, sheet ${i + 1}`}
              loading="lazy"
              className="w-full rounded-md"
            />
          ))}
        </div>
      </section>
    </div>
  );
}
