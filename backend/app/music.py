"""Finds the beat of a soundtrack with signal processing."""

import numpy as np

RATE = 11025  # samples per second the sound is read at
HOP, WINDOW = 110, 512
STEPS = RATE / HOP  # measurements per second, about 100


def decibels(samples: np.ndarray) -> float | None:
    if not len(samples):
        return None
    return round(float(20 * np.log10(max(np.sqrt(np.mean((samples / 32768.0) ** 2)), 1e-5))), 1)


def _attacks(samples: np.ndarray) -> np.ndarray:
    """How strongly new sounds start at each step."""
    windows = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    shape = np.hanning(WINDOW).astype(np.float32) / 32768
    previous, parts = None, []
    for start in range(0, len(windows), 4096):  # in blocks, so long tracks fit in memory
        level = np.log1p(10 * np.abs(np.fft.rfft(windows[start:start + 4096] * shape, axis=1)))
        before = np.vstack([level[:1] if previous is None else previous, level[:-1]])
        parts.append(np.maximum(level - before, 0).sum(axis=1))
        previous = level[-1:]
    strength = np.concatenate(parts)
    around = np.ones(int(STEPS))
    strength = np.maximum(
        strength - np.convolve(strength, around, "same") / np.convolve(np.ones(len(strength)), around, "same"), 0
    )
    return strength / (strength.std() or 1)


def find_beats(samples: np.ndarray) -> tuple[float | None, list[float]]:
    """Return (beats per minute, beat times), or (None, []) when there is no steady beat."""
    if len(samples) < 4 * RATE:
        return None, []
    attacks = _attacks(samples)
    centred = attacks - attacks.mean()
    spectrum = np.fft.rfft(centred, 2 * len(centred))
    repeat = np.fft.irfft(np.abs(spectrum) ** 2)[:len(centred)]
    if repeat[0] <= 0:
        return None, []
    repeat /= repeat[0]
    gaps = np.arange(int(STEPS * 60 / 200), int(STEPS * 60 / 50))
    # People tap along at around 120, which settles whether to count half or double time.
    taste = np.exp(-0.5 * (np.log2(60 * STEPS / gaps / 120) / 0.9) ** 2)
    period = int(gaps[np.argmax(repeat[gaps] * taste)])
    if repeat[period - 1:period + 2].max() < 0.2:
        return None, []

    # Best chain of strong attacks spaced close to `period` (Ellis, 2007).
    score, link = attacks.copy(), np.full(len(attacks), -1)
    back = np.arange(period // 2, 2 * period)
    penalty = 100 * np.log(back / period) ** 2
    for i in range(period // 2, len(attacks)):
        reach = back[back <= i]
        options = score[i - reach] - penalty[:len(reach)]
        best = int(np.argmax(options))
        if options[best] > 0:
            score[i] += options[best]
            link[i] = i - reach[best]
    beats = [len(score) - period + int(np.argmax(score[-period:]))]
    while link[beats[-1]] >= 0:
        beats.append(int(link[beats[-1]]))
    beats.reverse()

    # Drop beats that were carried on into silence at either end.
    heard = [attacks[max(0, b - 3):b + 4].max() > 0.5 for b in beats]
    if sum(heard) < 4:
        return None, []
    beats = beats[heard.index(True):len(beats) - heard[::-1].index(True)]
    times = (np.array(beats) * HOP + WINDOW / 2) / RATE
    return round(60 / float(np.median(np.diff(times))), 1), [round(float(t), 2) for t in times]


def measure(samples: np.ndarray) -> dict:
    tempo, beats = find_beats(samples)
    return {
        "tempo": tempo,
        "beats": beats,
        # Loudness of each second, to show where the track builds, drops and ends.
        "energy_db": [decibels(samples[i:i + RATE]) for i in range(0, len(samples), RATE)],
    }
