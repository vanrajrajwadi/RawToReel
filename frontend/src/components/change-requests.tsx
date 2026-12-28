"use client";

import { Check, Copy, X } from "lucide-react";
import { useState } from "react";
import { api, errorMessage } from "@/lib/api";
import { useEdit } from "./edit-provider";
import { useProject } from "./project-provider";

const IDEAS = [
  "Make it more cinematic",
  "Change the opening",
  "Use more photos",
  "Make transitions smoother",
  "Use slower motion",
  "Match the reference more closely",
  "Make the ending emotional",
  "Make it shorter",
];

export function CopyCommand({ text }: { text: string }) {
  const [copied, setCopied] = useState<boolean>();
  return (
    <div>
      <div className="flex items-center gap-2 rounded-md border border-control bg-ground py-1 pr-1 pl-3">
        <code className="min-w-0 flex-1 font-mono text-sm wrap-anywhere">{text}</code>
        <button
          type="button"
          className="btn btn-primary"
          onClick={async () => {
            setCopied(await navigator.clipboard.writeText(text).then(() => true, () => false));
            setTimeout(() => setCopied(undefined), 2000);
          }}
        >
          {copied ? <Check aria-hidden className="size-4" /> : <Copy aria-hidden className="size-4" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <p role="status" className="text-sm text-muted">{copied === false && "Copying was blocked. Select the text instead."}</p>
    </div>
  );
}

/** Asks for changes to the latest edit. Claude picks them up when the command is sent. */
export function ChangeRequests() {
  const { project } = useProject();
  const { edit, refresh } = useEdit();
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const open = edit?.requests.filter((r) => r.version === null) ?? [];
  const answered = edit?.requests.filter((r) => r.version !== null).slice(-5).reverse() ?? [];

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(undefined);
    try {
      await action();
      await refresh();
    } catch (e) {
      setError(errorMessage(e));
    }
    setBusy(false);
  }

  return (
    <section aria-labelledby="changes-title" className="rounded-lg border border-line bg-panel p-5">
      <h3 id="changes-title" className="font-semibold">Ask for changes</h3>
      <form
        className="mt-3"
        onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            await api.addRequest(project.id, text);
            setText("");
          });
        }}
      >
        <label htmlFor="change" className="sr-only">What should change?</label>
        <textarea
          id="change"
          rows={2}
          maxLength={2000}
          className="field"
          placeholder="What should change?"
          value={text}
          onChange={(e) => setText(e.target.value)}
        />
        <div className="mt-2 flex flex-wrap gap-2">
          {IDEAS.map((idea) => (
            <button
              key={idea}
              type="button"
              className="min-h-8 cursor-pointer rounded-full border border-line px-3 text-sm text-muted hover:bg-raised hover:text-ink"
              onClick={() => setText((now) => (now.trim() ? `${now.trim()} ${idea}.` : `${idea}.`))}
            >
              {idea}
            </button>
          ))}
        </div>
        <button type="submit" className="btn btn-primary mt-4" disabled={busy || !text.trim()}>
          Add request
        </button>
      </form>
      {error && <p role="alert" className="mt-3 text-sm text-danger">{error}</p>}

      {open.length > 0 && (
        <>
          <ul className="mt-5 divide-y divide-line border-y border-line">
            {open.map((r) => (
              <li key={r.id} className="flex items-center gap-2">
                <p className="min-w-0 flex-1 py-2 text-sm wrap-anywhere whitespace-pre-line">{r.text}</p>
                <button
                  type="button"
                  aria-label={`Remove request: ${r.text}`}
                  disabled={busy}
                  className="grid size-10 shrink-0 cursor-pointer place-items-center rounded-md text-muted hover:text-danger"
                  onClick={() => run(() => api.removeRequest(project.id, r.id))}
                >
                  <X aria-hidden className="size-4" />
                </button>
              </li>
            ))}
          </ul>
          <p className="mt-4 mb-2 text-sm">Now send this in Claude Code, and Claude makes a new version:</p>
          <CopyCommand text={`/edit-video ${project.id}`} />
        </>
      )}
      {answered.length > 0 && (
        <ul className="mt-5 space-y-1 text-sm text-muted">
          {answered.map((r) => (
            <li key={r.id} className="wrap-anywhere">
              <Check aria-hidden className="mr-1.5 inline size-4 text-ok" />
              {r.text} <span className="whitespace-nowrap">Done in version {r.version}.</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
