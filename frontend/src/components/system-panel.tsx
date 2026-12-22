"use client";

import { CircleAlert, CircleCheck, CircleDashed } from "lucide-react";
import { api, errorMessage } from "@/lib/api";
import { useLoad } from "@/lib/use-load";

const ICONS = {
  ok: { Icon: CircleCheck, color: "text-ok", word: "Ready" },
  warning: { Icon: CircleAlert, color: "text-playhead", word: "Needs attention" },
  missing: { Icon: CircleDashed, color: "text-muted", word: "Missing" },
};

export function SystemPanel() {
  const { data, error, reload } = useLoad(api.system);

  return (
    <section aria-labelledby="system-title" className="rounded-lg border border-line bg-panel p-5">
      <div className="mb-3 flex items-center justify-between">
        <h2 id="system-title" className="font-semibold">This computer</h2>
        <button type="button" className="btn -mr-3 px-3 text-muted hover:text-ink" onClick={reload}>
          Check again
        </button>
      </div>
      {error ? (
        <p className="text-sm text-muted">{errorMessage(error)}</p>
      ) : !data ? (
        <p className="text-sm text-muted">Checking…</p>
      ) : (
        <ul className="divide-y divide-line">
          {data.map(({ key, label, status, detail }) => {
            const { Icon, color, word } = ICONS[status];
            return (
              <li key={key} className="flex gap-3 py-3 last:pb-0">
                <Icon aria-label={word} role="img" className={`mt-0.5 size-4 shrink-0 ${color}`} />
                <div className="min-w-0 text-sm">
                  <p className="font-medium">{label}</p>
                  <p className="text-muted">{detail}</p>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
