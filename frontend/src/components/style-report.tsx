import type { ReactNode } from "react";
import type { Analysis } from "@/lib/api";

const percent = (share: number) => `${Math.round(share * 100)}%`;
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 py-3 sm:grid-cols-[9rem_1fr]">
      <dt className="text-sm text-muted">{name}</dt>
      <dd className="text-sm">{children}</dd>
    </div>
  );
}

function describePace({ opening, ending }: { opening: number; ending: number }) {
  if (ending < opening * 0.75) return "It speeds up towards the end.";
  if (ending > opening * 1.33) return "It slows down towards the end.";
  return "The pace stays even.";
}

export function StyleReport({ style }: { style: NonNullable<Analysis["style"]> }) {
  const { rhythm, transitions, colour, camera, tempo, sync } = style;
  const counts = new Map<string, number>();
  for (const { kind } of transitions) counts.set(kind, (counts.get(kind) ?? 0) + 1);
  const swatches = (["shadows", "midtones", "highlights"] as const).filter((name) => colour[name]);

  return (
    <section aria-labelledby="style-title">
      <h3 id="style-title" className="font-semibold">Editing style</h3>
      <dl className="mt-2 divide-y divide-line border-y border-line">
        <Row name="Rhythm">
          {rhythm.shots} {rhythm.shots === 1 ? "shot" : "shots"}, typically {rhythm.typical} s each (shortest{" "}
          {rhythm.shortest} s, longest {rhythm.longest} s). {rhythm.shots > 5 && describePace(rhythm)}
        </Row>
        <Row name="Transitions">
          {counts.size ? [...counts].map(([kind, n]) => `${capital(kind)} × ${n}`).join(", ") : "None found"}
        </Row>
        <Row name="Colour">
          {capital(colour.summary)}
          {colour.black_bars && ", with black bars"}
          <span className="mt-2 flex flex-wrap gap-4">
            {swatches.map((name) => (
              <span key={name} className="flex items-center gap-2 text-muted">
                <span aria-hidden className="size-5 rounded-xs border border-line" style={{ background: colour[name]! }} />
                {capital(name)}
              </span>
            ))}
          </span>
        </Row>
        <Row name="Camera">
          {Object.entries(camera).map(([name, share]) => `${capital(name)} ${percent(share)}`).join(", ")}
        </Row>
        <Row name="Music">
          {tempo ? `${Math.round(tempo)} beats per minute. ` : "No steady beat found."}
          {sync && `${percent(sync.on_beat)} of transitions land on a beat. Chance alone would give ${percent(sync.by_chance)}.`}
        </Row>
      </dl>
    </section>
  );
}
