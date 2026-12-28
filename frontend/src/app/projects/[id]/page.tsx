"use client";

import { ProjectForm } from "@/components/project-form";
import { useProject } from "@/components/project-provider";
import { api } from "@/lib/api";

export default function BriefStep() {
  const { project, setProject, draft, setDraft } = useProject();
  const { name, aspect_ratio, resolution, fps, target_duration, instructions } = project;
  return (
    <ProjectForm
      initial={draft ?? { name, aspect_ratio, resolution, fps, target_duration, instructions }}
      submitLabel="Save changes"
      busyLabel="Saving…"
      onChange={setDraft}
      onSubmit={async (input) => {
        setProject(await api.updateProject(project.id, input));
        // Keep anything typed while the save was running.
        setDraft((current) => (current === input ? null : current));
      }}
    />
  );
}
