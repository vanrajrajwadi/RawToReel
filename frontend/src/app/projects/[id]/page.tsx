"use client";

import { ProjectForm } from "@/components/project-form";
import { useProject } from "@/components/project-provider";
import { api } from "@/lib/api";

export default function BriefStep() {
  const { project, setProject } = useProject();
  const { name, aspect_ratio, resolution, fps, target_duration, instructions } = project;
  return (
    <ProjectForm
      initial={{ name, aspect_ratio, resolution, fps, target_duration, instructions }}
      submitLabel="Save changes"
      busyLabel="Saving…"
      onSubmit={async (input) => setProject(await api.updateProject(project.id, input))}
    />
  );
}
