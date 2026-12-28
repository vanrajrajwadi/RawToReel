"use client";

import { useRouter } from "next/navigation";
import { ProjectForm } from "@/components/project-form";
import { api } from "@/lib/api";

export default function NewProject() {
  const router = useRouter();
  return (
    <div className="mx-auto max-w-2xl">
      <h1 className="mb-8 text-3xl font-semibold tracking-tight">New project</h1>
      <ProjectForm
        submitLabel="Create project"
        busyLabel="Creating…"
        leavesOnSubmit
        onSubmit={async (input) => {
          const project = await api.createProject(input);
          router.push(`/projects/${project.id}`);
        }}
      />
    </div>
  );
}
