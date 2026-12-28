"""Mixes clip sound and music into one WAV file."""

from pathlib import Path

import numpy as np

from . import ffmpeg
from .timeline import Clip, Timeline, layout

RATE = 48000
BLOCK = RATE * 10


def _read(path: Path, start: float, length: float, extra: str = "") -> np.ndarray:
    """Stereo samples, one row per moment."""
    data = ffmpeg.run_bytes(
        [*ffmpeg.INPUT_SAFETY, "-ss", f"{start:.4f}", "-t", f"{length:.4f}", "-i", str(path), "-map", "0:a:0",
         "-af", f"{extra}aresample={RATE}", "-ac", "2", "-f", "f32le", "-"], 600,
    )
    return np.frombuffer(data[:len(data) // 8 * 8], np.float32).reshape(-1, 2)


def _clip_sound(path: Path, clip: Clip, samples: int) -> np.ndarray:
    length, a, b = clip.source_end - clip.source_start, clip.speed, clip.speed_to or clip.speed
    if abs(a - b) < 1e-3:
        # atempo keeps the pitch, but one step can only halve the speed.
        steps = [a] if a >= 0.5 else [0.5, a / 0.5]
        tempo = "".join(f"atempo={s:.5f}," for s in steps) if a != 1 else ""
        return _read(path, clip.source_start, length, tempo)[:samples]
    sound = _read(path, clip.source_start, length)
    if not len(sound):
        return sound
    # A ramp bends the pitch, like a tape machine speeding up.
    t = np.arange(samples) / RATE
    position = a * length / (b - a) * np.expm1(t * (b - a) / length) * RATE
    return np.stack([np.interp(position, np.arange(len(sound)), sound[:, c], right=0) for c in (0, 1)], 1).astype(np.float32)


def _ramp(sound: np.ndarray, fade_in: int, fade_out: int) -> None:
    fade_in, fade_out = min(fade_in, len(sound)), min(fade_out, len(sound))
    if fade_in:
        sound[:fade_in] *= np.linspace(0, 1, fade_in, dtype=np.float32)[:, None]
    if fade_out:
        sound[-fade_out:] *= np.linspace(1, 0, fade_out, dtype=np.float32)[:, None]


def mix(timeline: Timeline, sources: dict[str, Path], has_audio: set[str], fps: int, folder: Path, check) -> Path | None:
    """Write folder/sound.f32 and return it, or None for a silent video. `check` raises to cancel."""
    placed = layout(timeline, fps)
    total = round((placed[-1][0] + placed[-1][1]) / fps * RATE)
    voices = [i for i, c in enumerate(timeline.clips) if c.volume and c.media_id in has_audio]
    if not voices and not timeline.music:
        return None
    path = folder / "sound.f32"
    # On disk, because an hour of sound does not belong in memory.
    out = np.memmap(path, np.float32, "w+", shape=(total, 2))
    click = RATE // 100
    for i in voices:
        check()
        clip, (first, frames, overlap) = timeline.clips[i], placed[i]
        sound = _clip_sound(sources[clip.media_id], clip, round(frames / fps * RATE)).copy()
        after = placed[i + 1][2] if i + 1 < len(placed) else 0
        _ramp(sound, max(click, overlap * RATE // fps), max(click, after * RATE // fps))
        at = round(first / fps * RATE)
        sound = sound[:total - at]
        out[at:at + len(sound)] += sound * clip.volume

    if music := timeline.music:
        level = np.ones(total // 2400 + 2, np.float32)  # one value per 50 ms
        if voices and music.duck:
            loud = np.zeros_like(level)
            for n in range(len(level)):
                part = out[n * 2400:(n + 1) * 2400]
                loud[n] = len(part) > 0 and float(np.sqrt(np.mean(np.square(part)))) > 0.01
            # Start lowering a little early and return slowly, so the music does not pump.
            spread = np.array([loud[max(0, n - 12):n + 6].max() for n in range(len(loud))])
            level = 1 - music.duck * np.convolve(np.pad(spread, 5, "edge"), np.ones(11) / 11, "valid")
        done = 0
        fade_in, fade_out = music.fade_in * RATE, music.fade_out * RATE
        while done < total:
            check()
            sound = _read(sources[music.media_id], music.start + done / RATE, min(60, (total - done) / RATE)).copy()
            sound = sound[:total - done]
            if not len(sound):
                break
            at = np.arange(done, done + len(sound))
            gain = music.volume * np.interp(at / 2400, np.arange(len(level)), level)
            if fade_in:
                gain *= np.clip(at / fade_in, 0, 1)
            if fade_out:
                gain *= np.clip((total - at) / fade_out, 0, 1)
            out[done:done + len(sound)] += sound * gain[:, None].astype(np.float32)
            done += len(sound)
            if len(sound) < 59 * RATE:  # the track ended
                break
    _ramp(out, round(timeline.fade_in * RATE), round(timeline.fade_out * RATE))
    peak = max(float(np.abs(out[i:i + BLOCK]).max()) for i in range(0, total, BLOCK))
    if peak > 0.97:
        for i in range(0, total, BLOCK):
            out[i:i + BLOCK] *= 0.97 / peak
    out.flush()
    return path
