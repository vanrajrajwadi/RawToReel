const STEPS = [
  { name: "Brief and settings" },
  { name: "Raw videos", phase: 2 },
  { name: "Photos and music", phase: 2 },
  { name: "Reference video", phase: 2 },
  { name: "Editing progress", phase: 6 },
  { name: "Preview", phase: 7 },
  { name: "Export", phase: 7 },
];

/** Steps without a phase work today. The rest say when they are built. */
export function Workflow() {
  return (
    <nav aria-label="Project steps">
      <ol className="border-l border-line">
        {STEPS.map(({ name, phase }) => (
          <li
            key={name}
            aria-current={phase ? undefined : "step"}
            className={`-ml-px flex items-baseline justify-between gap-3 border-l-2 py-2.5 pl-4 text-sm ${
              phase ? "border-transparent text-muted" : "border-playhead font-medium"
            }`}
          >
            {name}
            {phase && <span className="text-xs">Coming in phase {phase}</span>}
          </li>
        ))}
      </ol>
    </nav>
  );
}
