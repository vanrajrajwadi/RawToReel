"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { MediaKind } from "@/lib/api";
import { MEDIA_KINDS } from "@/lib/media-kinds";
import { useEdit } from "./edit-provider";
import { useProject } from "./project-provider";

const ITEM = "flex shrink-0 items-baseline justify-between gap-3 whitespace-nowrap text-sm";
const RAIL = "border-b-2 px-3 py-2.5 lg:-ml-px lg:border-b-0 lg:border-l-2 lg:pl-4";

export function Workflow() {
  const { project, media, uploads } = useProject();
  const { edit } = useEdit();
  const pathname = usePathname();
  const base = `/projects/${project.id}`;
  const running = edit?.renders.filter((r) => r.status === "running" || r.status === "waiting") ?? [];
  const percent = (preview: boolean) => {
    const render = running.find((r) => (r.kind === "preview") === preview);
    return render ? `${Math.floor(render.progress * 100)}%` : "";
  };
  const open = edit?.requests.filter((r) => r.version === null).length;
  const latest = edit?.versions[0]?.version;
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
    { name: "Edit with Claude", href: `${base}/edit`, count: open ? `${open} open` : "" },
    { name: "Preview", href: `${base}/preview`, count: percent(true) || (latest ? `v${latest}` : "") },
    { name: "Export", href: `${base}/export`, count: percent(false) },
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
      </ol>
    </nav>
  );
}
