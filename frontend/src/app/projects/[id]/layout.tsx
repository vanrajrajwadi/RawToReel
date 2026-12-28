"use client";

import Link from "next/link";
import { use, useCallback, type ReactNode } from "react";
import { ErrorNote } from "@/components/error-note";
import { EditProvider } from "@/components/edit-provider";
import { ProjectProvider, useProject } from "@/components/project-provider";
import { Workflow } from "@/components/workflow";
import { api, ApiError, errorMessage } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

function Shell({ children }: { children: ReactNode }) {
  const { project } = useProject();
  return (
    <>
      <h1 className="mb-8 text-3xl font-semibold tracking-tight wrap-anywhere">{project.name}</h1>
      <div className="grid items-start gap-8 lg:grid-cols-[17rem_minmax(0,1fr)] lg:gap-10">
        <Workflow />
        {children}
      </div>
    </>
  );
}

export default function ProjectLayout({ params, children }: LayoutProps<"/projects/[id]">) {
  const { id } = use(params);
  const load = useCallback(() => Promise.all([api.getProject(id), api.listMedia(id)]), [id]);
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
  return (
    <ProjectProvider key={data[0].id} project={data[0]} media={data[1]}>
      <EditProvider projectId={data[0].id}>
        <Shell>{children}</Shell>
      </EditProvider>
    </ProjectProvider>
  );
}
