"use client";

import { Plus, Trash2 } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { AspectFrame } from "@/components/aspect-frame";
import { DeleteDialog } from "@/components/delete-dialog";
import { ErrorNote } from "@/components/error-note";
import { SystemPanel } from "@/components/system-panel";
import { api, errorMessage, type Project } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

const dateFormat = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function ProjectRow({ project, onDelete }: { project: Project; onDelete: () => void }) {
  const length = project.target_duration ? `${project.target_duration} s` : "Length open";
  return (
    <li className="relative flex items-center gap-4 p-4 hover:bg-raised">
      <AspectFrame ratio={project.aspect_ratio} />
      <div className="min-w-0 flex-1">
        <Link href={`/projects/${project.id}`} className="block truncate font-medium after:absolute after:inset-0">
          {project.name}
        </Link>
        <p className="mt-1 text-sm text-muted">
          {project.aspect_ratio}, {project.resolution === "4k" ? "4K" : "1080p"}, {project.fps} fps, {length}
        </p>
        <p className="text-sm text-muted">Edited {dateFormat.format(new Date(project.updated_at))}</p>
      </div>
      <button
        type="button"
        aria-label={`Delete ${project.name}`}
        className="relative grid size-10 shrink-0 cursor-pointer place-items-center rounded-md text-muted hover:text-danger"
        onClick={onDelete}
      >
        <Trash2 aria-hidden className="size-4" />
      </button>
    </li>
  );
}

export default function Dashboard() {
  const { data: projects, error, reload } = useLoad(api.listProjects);
  const [deleting, setDeleting] = useState<Project>();

  return (
    <>
      <div className="mb-8 flex flex-wrap items-center justify-between gap-4">
        <h1 className="text-3xl font-semibold tracking-tight">Projects</h1>
        <Link href="/projects/new" className="btn btn-primary">
          <Plus aria-hidden className="size-4" /> New project
        </Link>
      </div>
      <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_19rem]">
        <section aria-label="Your projects">
          {error ? (
            <ErrorNote message={errorMessage(error)} onRetry={reload} />
          ) : !projects ? (
            <p className="text-muted">Loading projects…</p>
          ) : projects.length === 0 ? (
            <div className="rounded-lg border border-dashed border-control px-6 py-16 text-center">
              <h2 className="text-lg font-semibold">No projects yet</h2>
              <p className="mx-auto mt-2 max-w-sm text-muted">
                Create one to set the frame shape, length and editing instructions.
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-line overflow-hidden rounded-lg border border-line bg-panel">
              {projects.map((p) => (
                <ProjectRow key={p.id} project={p} onDelete={() => setDeleting(p)} />
              ))}
            </ul>
          )}
        </section>
        <SystemPanel />
      </div>
      {deleting && (
        <DeleteDialog
          project={deleting}
          onClose={() => setDeleting(undefined)}
          onDeleted={() => {
            setDeleting(undefined);
            reload();
          }}
        />
      )}
    </>
  );
}
