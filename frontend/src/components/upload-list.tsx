"use client";

import { formatSize } from "@/lib/media-kinds";
import { useProject, type Upload } from "./project-provider";

function statusText({ status, progress, file, error }: Upload) {
  if (status === "failed") return error;
  if (status === "waiting") return `Waiting, ${formatSize(file.size)}`;
  return progress >= 1 ? "Checking the file…" : `${Math.floor(progress * 100)}% of ${formatSize(file.size)}`;
}

export function UploadList({ uploads }: { uploads: Upload[] }) {
  const { retryUpload, dropUpload } = useProject();
  return (
    <ul aria-label="Uploads" className="divide-y divide-line rounded-lg border border-line bg-panel">
      {uploads.map((upload) => {
        const failed = upload.status === "failed";
        return (
          <li key={upload.key} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-4">
            <div className="min-w-0 flex-1 basis-56">
              <p className="truncate text-sm font-medium">{upload.file.name}</p>
              <p role={failed ? "alert" : undefined} className={`text-sm ${failed ? "text-danger" : "text-muted"}`}>
                {statusText(upload)}
              </p>
              {upload.status === "uploading" && (
                <progress
                  aria-label={`Uploading ${upload.file.name}`}
                  className="mt-2 block h-1 w-full appearance-none overflow-hidden rounded-full bg-line [&::-moz-progress-bar]:bg-playhead [&::-webkit-progress-bar]:bg-line [&::-webkit-progress-value]:bg-playhead"
                  value={upload.progress}
                />
              )}
            </div>
            {failed && upload.canRetry && (
              <button type="button" className="btn btn-quiet" onClick={() => retryUpload(upload.key)}>
                Try again
              </button>
            )}
            {/* At 100% the backend already has the file, so cancelling would no longer stop it. */}
            {upload.progress < 1 && (
              <button type="button" className="btn btn-quiet" onClick={() => dropUpload(upload.key)}>
                {failed ? "Dismiss" : "Cancel"}
              </button>
            )}
          </li>
        );
      })}
    </ul>
  );
}
