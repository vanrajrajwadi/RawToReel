import type { AspectRatio } from "@/lib/api";

const SIZES: Record<AspectRatio, string> = {
  "16:9": "h-[27px] w-12",
  "9:16": "h-12 w-[27px]",
  "1:1": "h-9 w-9",
};

/** The project's output frame, drawn to its real proportions. */
export function AspectFrame({ ratio }: { ratio: AspectRatio }) {
  return (
    <span aria-hidden className="grid h-12 w-12 shrink-0 place-items-center">
      <span className={`${SIZES[ratio]} rounded-xs border-2 border-control bg-ground`} />
    </span>
  );
}
