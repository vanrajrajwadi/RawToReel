import type { MediaKind } from "./api";

const VIDEO = [".mp4", ".mov", ".m4v", ".mkv", ".webm", ".avi", ".mts", ".m2ts"];

type KindInfo = {
  slug: string;
  title: string;
  intro: string;
  /** Must match TYPES in backend/app/media.py */
  extensions: string[];
  formats: string;
  pick: string;
  empty: string;
  single?: boolean;
};

export const MEDIA_KINDS: Record<MediaKind, KindInfo> = {
  video: {
    slug: "videos",
    title: "Raw videos",
    intro: "Add the footage to edit. Your originals are copied into the project and never changed.",
    extensions: VIDEO,
    formats: "MP4, MOV, M4V, MKV, WebM, AVI or MTS",
    pick: "Choose videos",
    empty: "No videos yet",
  },
  photo: {
    slug: "photos",
    title: "Photos",
    intro: "Add still images to mix in with the footage.",
    extensions: [".jpg", ".jpeg", ".png", ".webp"],
    formats: "JPG, PNG or WebP. Convert iPhone HEIC photos to JPG first",
    pick: "Choose photos",
    empty: "No photos yet",
  },
  music: {
    slug: "music",
    title: "Music",
    intro: "Add the track the edit should follow.",
    extensions: [".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg"],
    formats: "MP3, WAV, M4A, AAC, FLAC or OGG",
    pick: "Choose music",
    empty: "No music yet",
  },
  reference: {
    slug: "reference",
    title: "Reference video",
    intro: "Add one finished video whose editing style you want to match. Its footage is not used in your edit.",
    extensions: VIDEO,
    formats: "MP4, MOV, M4V, MKV, WebM, AVI or MTS",
    pick: "Choose a video",
    empty: "No reference yet",
    single: true,
  },
};

export const kindFromSlug = (slug: string) =>
  (Object.keys(MEDIA_KINDS) as MediaKind[]).find((kind) => MEDIA_KINDS[kind].slug === slug);

export function describeMedia(m: { duration: number | null; width: number | null; height: number | null; fps: number | null; size: number }) {
  const parts = [];
  if (m.duration !== null) {
    parts.push(formatTime(Math.max(1, Math.round(m.duration))));
  }
  if (m.width) parts.push(`${m.width}\u00a0×\u00a0${m.height}`);
  if (m.fps) parts.push(`${Number(m.fps.toFixed(2))}\u00a0fps`);
  parts.push(formatSize(m.size));
  return parts.join(", ");
}

export function formatTime(seconds: number) {
  const total = Math.floor(seconds);
  const [h, min, s] = [Math.floor(total / 3600), Math.floor((total % 3600) / 60), total % 60];
  return (h ? `${h}:${String(min).padStart(2, "0")}` : min) + ":" + String(s).padStart(2, "0");
}

export function formatSize(bytes: number) {
  if (bytes < 1024 ** 2) return `${Math.max(1, Math.round(bytes / 1024))}\u00a0KB`;
  if (bytes < 1024 ** 3) return `${(bytes / 1024 ** 2).toFixed(1)}\u00a0MB`;
  return `${(bytes / 1024 ** 3).toFixed(2)}\u00a0GB`;
}
