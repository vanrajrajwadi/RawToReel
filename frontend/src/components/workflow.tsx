"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { MediaKind } from "@/lib/api";
import { MEDIA_KINDS } from "@/lib/media-kinds";
import { useProject } from "./project-provider";

const COMING = [
  { name: "Editing progress", phase: 6 },
  { name: "Preview", phase: 7 },
  { name: "Export", phase: 7 },
];

const ITEM = "flex shrink-0 items-baseline justify-between gap-3 whitespace-nowrap text-sm";
const RAIL = "border-b-2 px-3 py-2.5 lg:-ml-px lg:border-b-0 lg:border-l-2 lg:pl-4";

/** Steps with a link work today. The rest say when they are built. */
export function Workflow() {
  const { project, media, uploads } = useProject();
  const pathname = usePathname();
  const base = `/projects/${project.id}`;
  const steps = [
    { name: "Brief and settings", href: base, count: "" },
    ...(Object.keys(MEDIA_KINDS) as MediaKind[]).map((kind) => {
      const uploading = uploads.some((u) => u.kind === kind && u.status !== "failed");
      const total = media.filter((m) => m.kind === kind).length;
      return {
        name: MEDIA_KINDS[kind].title,
        href: `${base}/${MEDIA_KINDS[kind].slug}`,
        count: uploading ? "Uploading" : total ? String(total) : "",
      };
    }),
  ];

  return (
    <nav aria-label="Project steps" className="min-w-0">
      <ol className="flex overflow-x-auto border-b border-line lg:block lg:overflow-visible lg:border-b-0 lg:border-l">
        {steps.map(({ name, href, count }) => {
          const current = pathname === href;
          return (
            <li key={href} className="shrink-0">
              <Link
                href={href}
                aria-current={current ? "page" : undefined}
                className={`${ITEM} ${RAIL} ${
                  current ? "border-playhead font-medium" : "border-transparent hover:bg-raised"
                }`}
              >
                {name}
                {count && <span className="text-xs text-muted">{count}</span>}
              </Link>
            </li>
          );
        })}
        {COMING.map(({ name, phase }) => (
          <li key={name} className={`${ITEM} ${RAIL} border-transparent text-muted max-lg:hidden`}>
            {name}
            <span className="text-xs">Coming in phase {phase}</span>
          </li>
        ))}
      </ol>
    </nav>
  );
}
