"use client";

import { useState, type SubmitEvent } from "react";
import { errorMessage, type AspectRatio, type ProjectInput, type Resolution } from "@/lib/api";
import { AspectFrame } from "./aspect-frame";

const SHAPES: { value: AspectRatio; label: string }[] = [
  { value: "16:9", label: "Landscape" },
  { value: "9:16", label: "Portrait" },
  { value: "1:1", label: "Square" },
];

const DEFAULTS: ProjectInput = {
  name: "",
  aspect_ratio: "16:9",
  resolution: "1080p",
  fps: 30,
  target_duration: null,
  instructions: "",
};

type Props = {
  initial?: ProjectInput;
  submitLabel: string;
  busyLabel: string;
  onChange?: (input: ProjectInput) => void;
  onSubmit: (input: ProjectInput) => Promise<void>;
  /** Keeps the button off after success, while the next page opens. */
  leavesOnSubmit?: boolean;
};

export function ProjectForm({ initial = DEFAULTS, submitLabel, busyLabel, onChange, onSubmit, leavesOnSubmit }: Props) {
  const [values, setValues] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string>();

  function set<K extends keyof ProjectInput>(key: K, value: ProjectInput[K]) {
    const next = { ...values, [key]: value };
    setValues(next);
    onChange?.(next);
    setSaved(false);
  }

  async function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      await onSubmit(values);
      if (leavesOnSubmit) return;
      setSaved(true);
    } catch (e) {
      setError(errorMessage(e));
    }
    setBusy(false);
  }

  return (
    <form onSubmit={submit} className="space-y-8">
      <div>
        <label className="label" htmlFor="name">Project name</label>
        <input
          id="name"
          className="field"
          required
          maxLength={100}
          pattern=".*\S.*"
          title="Enter a name"
          autoComplete="off"
          value={values.name}
          onChange={(e) => set("name", e.target.value)}
        />
      </div>

      <fieldset>
        <legend className="label">Frame shape</legend>
        <div className="grid grid-cols-3 gap-3">
          {SHAPES.map(({ value, label }) => (
            <label
              key={value}
              className="flex cursor-pointer flex-col items-center gap-2 rounded-md border border-line p-4 text-center text-sm hover:bg-raised has-checked:border-playhead has-checked:bg-raised has-focus-visible:outline-2 has-focus-visible:outline-offset-2 has-focus-visible:outline-playhead"
            >
              <input
                type="radio"
                name="aspect"
                className="sr-only"
                checked={values.aspect_ratio === value}
                onChange={() => set("aspect_ratio", value)}
              />
              <AspectFrame ratio={value} />
              <span>
                {label} <span className="block font-mono text-xs text-muted">{value}</span>
              </span>
            </label>
          ))}
        </div>
      </fieldset>

      <div className="grid gap-6 sm:grid-cols-3">
        <div>
          <label className="label" htmlFor="resolution">Export size</label>
          <select
            id="resolution"
            className="field"
            value={values.resolution}
            onChange={(e) => set("resolution", e.target.value as Resolution)}
          >
            <option value="1080p">1080p</option>
            <option value="4k">4K (slow to render)</option>
          </select>
        </div>
        <div>
          <label className="label" htmlFor="fps">Frames per second</label>
          <select
            id="fps"
            className="field"
            value={values.fps}
            onChange={(e) => set("fps", Number(e.target.value))}
          >
            {[24, 25, 30, 60].map((fps) => (
              <option key={fps}>{fps}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="label" htmlFor="duration">Length in seconds</label>
          <input
            id="duration"
            type="number"
            className="field"
            min={5}
            max={3600}
            step={1}
            placeholder="Claude decides"
            value={values.target_duration ?? ""}
            onChange={(e) => set("target_duration", e.target.value === "" ? null : Number(e.target.value))}
          />
        </div>
      </div>

      <div>
        <label className="label" htmlFor="instructions">Editing instructions (optional)</label>
        <textarea
          id="instructions"
          className="field min-h-36 resize-y"
          maxLength={5000}
          aria-describedby="instructions-hint"
          placeholder="Open on the sunrise. Keep it calm, then build with the music."
          value={values.instructions}
          onChange={(e) => set("instructions", e.target.value)}
        />
        <p id="instructions-hint" className="mt-2 text-sm text-muted">
          Describe the mood, pacing, must-have moments and ending. Claude reads this before it edits.
        </p>
      </div>

      {error && <p role="alert" className="text-sm text-danger">{error}</p>}
      <div className="flex items-center gap-4">
        <button className="btn btn-primary" disabled={busy}>{busy ? busyLabel : submitLabel}</button>
        <p role="status" className="text-sm text-ok">{saved ? "Saved" : ""}</p>
      </div>
    </form>
  );
}
