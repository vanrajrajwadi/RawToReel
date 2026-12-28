"""Measures the editing style of the reference video.

shortcut: slow motion, wipes and animated text are not measured. Claude judges them from the sheets.
"""

import cv2
import numpy as np

THUMB = (64, 36)  # grey frames used to recognise blends
ON_BEAT = 0.1  # seconds between a cut and a beat that still feel together


def _plain(picture: np.ndarray) -> str | None:
    if picture.std() > 8:
        return None
    return "black" if picture.mean() < 16 else "white" if picture.mean() > 239 else None


def _same_view(a: np.ndarray, b: np.ndarray) -> bool:
    """Whether b is a, only lighter, darker or slightly moved. A very slow pan mixes pixels like a blend does."""
    return float(cv2.matchTemplate(a, b[4:-4, 4:-4], cv2.TM_CCOEFF_NORMED).max()) > 0.7


def find_blends(thumbs: np.ndarray) -> list[tuple[int, int, str]]:
    """Find dissolves and fades as (first frame, last frame, kind).

    During a blend every frame is a mix of its two ends, in step with time.
    Ordinary movement does not behave like that.
    """
    frames = thumbs.reshape(len(thumbs), -1).astype(np.int16)
    hits = []
    for length in (4, 8, 12, 16, 20, 24, 32, 40):
        if len(frames) <= length:
            break
        starts = np.arange(len(frames) - length)
        for block in np.array_split(starts, len(starts) // 2000 + 1):
            a, b = frames[block], frames[block + length]
            change = np.abs(a - b).mean(axis=1)
            keep = change > 12
            block, a, b, change = block[keep], a[keep], b[keep], change[keep]
            if not len(block):
                continue
            error = np.max([
                np.abs(frames[block + length * q // 4] - (a * (4 - q) + b * q) / 4).mean(axis=1) for q in (1, 2, 3)
            ], axis=0)
            for i in np.flatnonzero(error < 0.15 * change):
                hits.append((change[i] - 4 * error[i], int(block[i]), int(block[i]) + length))
    blends: list[tuple[int, int, str]] = []
    for _, start, end in sorted(hits, reverse=True):  # the fullest, cleanest blend first
        if any(start < other_end and end > other_start for other_start, other_end, _ in blends):
            continue
        a, b = frames[start], frames[end]
        if colour := _plain(a):
            kind = f"fade in from {colour}"
        elif colour := _plain(b):
            kind = f"fade out to {colour}"
        elif _same_view(thumbs[start], thumbs[end]):
            continue
        else:
            kind = "dissolve"
        blends.append((start, end, kind))
    return sorted(blends)


def find_transitions(cuts: list[int], blends: list[tuple[int, int, str]]) -> tuple[list[int], list[dict]]:
    """Combine cuts and blends into scene starts and a list of transitions, in frames."""
    transitions = []
    blends = list(blends)
    while blends:
        start, end, kind = blends.pop(0)
        if kind.startswith("fade out") and blends:
            next_start, next_end, next_kind = blends[0]
            colour = kind.split()[-1]
            if next_kind == f"fade in from {colour}" and next_start - end < 30:
                blends.pop(0)
                end, kind = next_end, f"dip to {colour}"
        transitions.append({"start": start, "end": end, "kind": kind})
    inside = [(t["start"] - 1, t["end"] + 1) for t in transitions]
    transitions += [
        {"start": c - 1, "end": c, "kind": "cut"} for c in cuts[1:] if not any(a <= c <= b for a, b in inside)
    ]
    transitions.sort(key=lambda t: t["start"])
    # A lone fade opens or closes the video. It does not join two scenes.
    edges = [(t["start"] + t["end"] + 1) // 2 for t in transitions if not t["kind"].startswith("fade")]
    return [0, *edges], transitions


def _hex(pixels: np.ndarray) -> str | None:
    if not len(pixels):
        return None
    blue, green, red = pixels.mean(axis=0).round().astype(int)
    return f"#{red:02x}{green:02x}{blue:02x}"


def measure_colour(samples: list[np.ndarray]) -> dict:
    """Describe the look from small colour frames taken through the video."""
    stack = np.stack(samples)
    bright = stack.max(axis=(0, 3))  # the brightest each spot ever gets
    rows, columns = np.flatnonzero(bright.max(axis=1) > 24), np.flatnonzero(bright.max(axis=0) > 24)
    if not len(rows):
        return {"summary": "black"}
    # Leave out black bars, which would make every video look dark.
    picture = stack[:, rows[0]:rows[-1] + 1, columns[0]:columns[-1] + 1]
    pixels = picture.reshape(-1, 3)
    lab = cv2.cvtColor((pixels[None] / 255).astype(np.float32), cv2.COLOR_BGR2LAB)[0]
    light = lab[:, 0]
    low, middle, high = np.percentile(light, [5, 50, 95])
    contrast, warmth = float(high - low), float(lab[:, 2].mean())
    saturation = float(np.hypot(lab[:, 1], lab[:, 2]).mean())
    words = [
        "dark" if middle < 35 else "bright" if middle > 65 else "medium brightness",
        "soft contrast" if contrast < 50 else "strong contrast" if contrast > 75 else "medium contrast",
        "muted colour" if saturation < 12 else "vivid colour" if saturation > 32 else "natural colour",
        "warm" if warmth > 6 else "cool" if warmth < -6 else "neutral",
    ]
    return {
        "summary": ", ".join(words),
        "brightness": round(float(middle)), "contrast": round(contrast), "saturation": round(saturation),
        "warmth": round(warmth), "tint": round(float(lab[:, 1].mean())), "black_level": round(float(low)),
        "shadows": _hex(pixels[light < 33]), "midtones": _hex(pixels[(light >= 33) & (light <= 66)]),
        "highlights": _hex(pixels[light > 66]),
        "black_bars": bool(picture.shape[1] < 0.95 * stack.shape[1] or picture.shape[2] < 0.95 * stack.shape[2]),
    }


def measure_rhythm(spans: list[tuple[float, float]]) -> dict:
    lengths = np.array([end - start for start, end in spans])
    third = max(1, len(lengths) // 3)
    return {
        "shots": len(lengths),
        "typical": round(float(np.median(lengths)), 2),
        "shortest": round(float(lengths.min()), 2), "longest": round(float(lengths.max()), 2),
        "opening": round(float(lengths[:third].mean()), 2), "ending": round(float(lengths[-third:].mean()), 2),
    }


def measure_sync(times: list[float], beats: list[float], tempo: float | None) -> dict | None:
    """Share of transitions on a beat, next to the share that luck alone would give."""
    if not tempo or not times:
        return None
    gaps = [min(abs(t - b) for b in beats) for t in times]
    return {
        "on_beat": round(sum(g <= ON_BEAT for g in gaps) / len(gaps), 2),
        "by_chance": round(min(1, 2 * ON_BEAT * tempo / 60), 2),
    }


def share_of_time(pieces: list[dict]) -> dict[str, float]:
    totals: dict[str, float] = {}
    for piece in pieces:
        totals[piece["motion"]] = totals.get(piece["motion"], 0) + piece["end"] - piece["start"]
    whole = sum(totals.values()) or 1
    return {name: round(t / whole, 2) for name, t in sorted(totals.items(), key=lambda item: -item[1])}
