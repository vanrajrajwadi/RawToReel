"use client";

import Link from "next/link";
import { use, useCallback, useState } from "react";
import { ErrorNote } from "@/components/error-note";
import { ProjectForm } from "@/components/project-form";
import { Workflow } from "@/components/workflow";
import { api, ApiError, errorMessage, type Project, type ProjectInput } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

function toInput({ name, aspect_ratio, resolution, fps, target_duration, instructions }: Project): ProjectInput {
  return { name, aspect_ratio, resolution, fps, target_duration, instructions };
}

function Editor({ loaded }: { loaded: Project }) {
  const [project, setProject] = useState(loaded);
  return (
    <>
      <h1 className="mb-8 text-3xl font-semibold tracking-tight wrap-anywhere">{project.name}</h1>
      <div className="grid items-start gap-10 lg:grid-cols-[17rem_minmax(0,1fr)]">
        <Workflow />
        <ProjectForm
          initial={toInput(loaded)}
          submitLabel="Save changes"
          busyLabel="Saving…"
          onSubmit={async (input) => setProject(await api.updateProject(project.id, input))}
        />
      </div>
    </>
  );
}

export default function ProjectPage({ params }: PageProps<"/projects/[id]">) {
  const { id } = use(params);
  const load = useCallback(() => api.getProject(id), [id]);
  const { data, error, reload } = useLoad(load);

  if (error instanceof ApiError && error.status === 404) {
    return (
      <>
        <h1 className="text-3xl font-semibold tracking-tight">Project not found</h1>
        <p className="mt-2 mb-6 text-muted">It may have been deleted.</p>
        <Link href="/" className="btn btn-quiet">Back to projects</Link>
      </>
    );
  }
  if (error) return <ErrorNote message={errorMessage(error)} onRetry={reload} />;
  if (!data) return <p className="text-muted">Loading project…</p>;
  return <Editor key={data.id} loaded={data} />;
}
