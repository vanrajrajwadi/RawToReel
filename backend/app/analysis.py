"""Measures uploaded videos and music, one at a time, on a background thread.

The numbers are signal processing, not AI. Claude judges the footage itself
from the contact sheets written here.
"""

import json
import logging
import queue
import sqlite3
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import cv2
import numpy as np

from . import config, db, ffmpeg, music, style

KINDS = ("video", "reference", "music")
VERSION = 2  # raise this when results change, so that saved ones are measured again
FPS = 15  # frames measured per second of video, so cuts are timed to about 0.07 s
SIZE = 384  # longest side of a measured frame, and of a contact sheet cell
MIN_SCENE = 0.4
BLURRY = 25
PIECE = 4  # seconds of camera movement judged together
SHEET_COLUMNS, SHEET_ROWS, MAX_FRAMES = 4, 3, 48
MAX_CELL_HEIGHT, LABEL_HEIGHT = 288, 26


class Stopped(Exception):
    pass


_jobs: queue.SimpleQueue = queue.SimpleQueue()
_gate = threading.Lock()  # held while a video is open
_current: tuple[str, str] | None = None  # (project_id, media_id)
_progress: dict[str, float] = {}
_stop: str | None = None  # media id to abandon
unsaved: dict[str, str] = {}  # errors for results that could not be written to the database
_shutdown = threading.Event()
_thread: threading.Thread | None = None


def start() -> None:
    """Start the worker and queue every file that has no result yet."""
    global _jobs, _thread
    _jobs = queue.SimpleQueue()
    _shutdown.clear()
    unsaved.clear()
    with db.connect() as conn:
        conn.execute(
            "DELETE FROM analysis WHERE result IS NOT NULL AND json_extract(result, '$.version') IS NOT ?", (VERSION,)
        )
        rows = conn.execute(
            "SELECT id FROM media WHERE kind != 'photo'"
            " AND id NOT IN (SELECT media_id FROM analysis) ORDER BY created_at"
        ).fetchall()
    for row in rows:
        enqueue(row["id"])
    _thread = threading.Thread(target=_work, name="analysis", daemon=True)
    _thread.start()


def stop() -> None:
    _shutdown.set()
    _jobs.put(None)
    if _thread:
        _thread.join()


def enqueue(media_id: str) -> None:
    _jobs.put(media_id)


def progress(media_id: str) -> float | None:
    """0 to 1 while running, None while waiting."""
    return _progress.get(media_id)


def sheet_folder(project_id: str, media_id: str) -> Path:
    return config.STORAGE / "projects" / project_id / "analysis" / "sheets" / media_id


@contextmanager
def released(project_id: str, media_id: str | None = None) -> Iterator[None]:
    """Make the worker let go of these files, since Windows cannot move an open file."""
    global _stop
    while not (held := _gate.acquire(timeout=0.05)):
        job = _current
        if job and (job[0] != project_id or media_id not in (None, job[1])):
            break
        if job:
            _stop = job[1]
    try:
        yield
    finally:
        if held:
            _gate.release()


def _work() -> None:
    while (media_id := _jobs.get()) is not None and not _shutdown.is_set():
        with _gate:
            try:
                _run_job(media_id)
            except sqlite3.IntegrityError:
                pass  # removed while finishing
            except Exception:  # one bad job must not stop the ones after it
                logging.exception("The analysis of %s could not be saved", media_id)
                unsaved[media_id] = "The result could not be saved. Check your free disk space, then try again."


def _run_job(media_id: str) -> None:
    global _current, _stop
    with db.connect() as conn:
        media = conn.execute("SELECT * FROM media WHERE id = ?", (media_id,)).fetchone()
    if media is None:  # removed while waiting
        return
    _current, _progress[media_id] = (media["project_id"], media_id), 0.0
    result = error = None
    try:
        result = json.dumps({"version": VERSION, **analyse(media)})
    except Stopped:
        _jobs.put(media_id)  # dropped next time round, unless the removal failed
        return
    except ffmpeg.UnreadableMedia as exc:
        error = str(exc)
    except Exception:
        logging.exception("Analysis of %s failed", media_id)
        error = "The analysis failed. The backend window shows the details."
    finally:
        _current = _stop = None
        _progress.pop(media_id, None)
    with db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO analysis VALUES (?, ?, ?)", (media_id, result, error))


def _frames(path: Path, width: int, height: int, media_id: str) -> Iterator[np.ndarray]:
    executable = ffmpeg.find("ffmpeg")
    if executable is None:
        raise ffmpeg.UnreadableMedia("FFmpeg is not installed. Follow the README, then try again.")
    process = subprocess.Popen(
        [executable, "-v", "error", *ffmpeg.INPUT_SAFETY, "-i", str(path), "-map", "0:V:0",
         "-vf", f"fps={FPS},scale={width}:{height},{ffmpeg.tone_filter(path)}format=bgr24", "-f", "rawvideo", "-pix_fmt", "bgr24", "-"],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        creationflags=ffmpeg.NO_WINDOW,
    )
    size = width * height * 3
    try:
        while len(data := process.stdout.read(size)) == size:
            if _stop == media_id or _shutdown.is_set():
                raise Stopped
            yield np.frombuffer(data, np.uint8).reshape(height, width, 3)
    finally:
        process.kill()
        process.stdout.close()
        process.wait()


def _camera_step(before: np.ndarray, after: np.ndarray) -> tuple[float, float, float]:
    """How the picture moved between two frames: x and y in frame widths, and log zoom."""
    unknown = (np.nan,) * 3
    points = cv2.goodFeaturesToTrack(before, 150, 0.01, 8)
    if points is None or len(points) < 10:
        return unknown
    moved, found, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None)
    good = found.ravel() == 1
    if good.sum() < 10:
        return unknown
    height, width = before.shape
    centre = np.array([width / 2, height / 2], np.float32)  # so that zooming does not look like panning
    matrix, _ = cv2.estimateAffinePartial2D(points[good] - centre, moved[good] - centre)
    if matrix is None:
        return unknown
    return matrix[0, 2] / width, matrix[1, 2] / width, float(np.log(max(np.hypot(matrix[0, 0], matrix[1, 0]), 1e-6)))


def _find_cuts(change: np.ndarray) -> list[int]:
    """Frames that differ from the previous one far more than their neighbours do."""
    cuts = [0]
    for i in range(1, len(change)):
        # A camera flash changes the picture twice in a row, so neither change stands out.
        near = np.r_[change[max(1, i - 2):i], change[i + 1:i + 3]].max(initial=1)
        if change[i] > max(15, 2 * near) and i - cuts[-1] >= MIN_SCENE * FPS:
            cuts.append(i)
    return cuts


def _motion(steps: np.ndarray) -> tuple[str, bool]:
    """Name the main camera movement of a scene, and say whether it shakes."""
    steps = steps[~np.isnan(steps).any(axis=1)]
    if len(steps) < 3:
        return "unknown", False
    x, y, zoom = np.median(steps, axis=0) * FPS
    # Speed per second relative to the slowest movement worth naming.
    strength = {
        "pan left" if x > 0 else "pan right": abs(x) / 0.04,  # the picture moves against the camera
        "tilt up" if y > 0 else "tilt down": abs(y) / 0.04,
        "zoom in" if zoom > 0 else "zoom out": abs(zoom) / 0.03,
    }
    name = max(strength, key=strength.get)
    kernel = np.ones(min(7, len(steps)))
    weight = np.convolve(np.ones(len(steps)), kernel, "same")
    jitter = [steps[:, i] - np.convolve(steps[:, i], kernel, "same") / weight for i in (0, 1)]
    return name if strength[name] >= 1 else "static", bool(np.hypot(*np.std(jitter, axis=1)) > 0.006)


def _camera(steps: np.ndarray, sharpness: list[float], start: int, end: int) -> list[dict]:
    """Label a scene's camera movement piece by piece, since one take often holds several."""
    edges = np.linspace(start, end, max(1, round((end - start) / FPS / PIECE)) + 1).astype(int).tolist()
    camera: list[dict] = []
    for a, b in zip(edges, edges[1:]):
        # Without detail, such as clear sky or fog, tracked movement is only noise.
        clear = np.median(sharpness[a:b]) >= BLURRY
        # The first step of a scene crosses the cut.
        motion, shaky = _motion(steps[max(a, start + 1):b]) if clear else ("unknown", False)
        if camera and (camera[-1]["motion"], camera[-1]["shaky"]) == (motion, shaky):
            camera[-1]["end"] = round(b / FPS, 2)
        else:
            camera.append({"start": round(a / FPS, 2), "end": round(b / FPS, 2), "motion": motion, "shaky": shaky})
    return camera


def _pick_frames(scenes: list[tuple[float, float]]) -> list[tuple[int, float]]:
    """Choose (scene, time) pairs: one per scene, then more for the longest ones."""
    chosen = np.unique(np.linspace(0, len(scenes) - 1, min(len(scenes), MAX_FRAMES)).astype(int)).tolist()
    count = dict.fromkeys(chosen, 1)

    def spacing(i: int) -> float:
        return (scenes[i][1] - scenes[i][0]) / count[i]

    while sum(count.values()) < MAX_FRAMES and spacing(longest := max(chosen, key=spacing)) > 3:
        count[longest] += 1
    return [
        (i, scenes[i][0] + (scenes[i][1] - scenes[i][0]) * (n + 0.5) / count[i])
        for i in chosen for n in range(count[i])
    ]


def _write_sheets(folder: Path, labels: list[str], pictures: list[bytes], frame_height: int, first: int = 1) -> int:
    """Write numbered contact sheets and return how many."""
    cell_height = min(MAX_CELL_HEIGHT, frame_height)
    folder.mkdir(parents=True, exist_ok=True)
    per_sheet = SHEET_COLUMNS * SHEET_ROWS
    for start in range(0, len(labels), per_sheet):
        group = labels[start:start + per_sheet]
        rows = -(-len(group) // SHEET_COLUMNS)
        sheet = np.zeros((rows * (cell_height + LABEL_HEIGHT), SHEET_COLUMNS * SIZE, 3), np.uint8)
        for n, label in enumerate(group):
            image = cv2.imdecode(np.frombuffer(pictures[start + n], np.uint8), cv2.IMREAD_COLOR)
            scale = min(1, cell_height / image.shape[0])
            image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
            top, left = n // SHEET_COLUMNS * (cell_height + LABEL_HEIGHT), n % SHEET_COLUMNS * SIZE
            cv2.putText(sheet, label, (left + 6, top + 19),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1, cv2.LINE_AA)
            height, width = image.shape[:2]
            x = left + (SIZE - width) // 2
            sheet[top + LABEL_HEIGHT:top + LABEL_HEIGHT + height, x:x + width] = image
        # imwrite cannot open Windows paths with non-English letters, so write the bytes ourselves.
        cv2.imencode(".jpg", sheet, [cv2.IMWRITE_JPEG_QUALITY, 85])[1].tofile(folder / f"{first + start // per_sheet}.jpg")
    return -(-len(labels) // per_sheet)


def _transition_pictures(
    path: Path, width: int, height: int, media_id: str, transitions: list[dict]
) -> tuple[list[str], list[bytes]]:
    """Four frames across each of up to 12 transitions, so Claude can recognise wipes and other effects."""
    blends = [t for t in transitions if t["kind"] != "cut"][:6]
    cuts = [t for t in transitions if t["kind"] == "cut"]
    room = min(len(cuts), 12 - len(blends))
    chosen = blends + [cuts[i] for i in np.linspace(0, len(cuts) - 1, room).astype(int)] if room else blends
    chosen.sort(key=lambda t: t["start"])
    moments = []
    for t in chosen:
        steps = np.linspace(t["start"], t["end"], 4) if t["kind"] != "cut" else range(t["start"] - 1, t["end"] + 2)
        moments += [(t, max(0, round(step))) for step in steps]
    wanted, found = {index for _, index in moments}, {}
    for index, frame in enumerate(_frames(path, width, height, media_id)):
        if index in wanted:
            found[index] = cv2.imencode(".jpg", frame)[1].tobytes()
        if index >= max(wanted, default=0):
            break
    moments = [(t, index if index in found else max(found)) for t, index in moments]
    return [f"{t['kind']}  {index / FPS:.2f}s" for t, index in moments], [found[index] for _, index in moments]


def analyse(media: sqlite3.Row) -> dict:
    media_id, project_id = media["id"], media["project_id"]
    path = config.STORAGE / "projects" / project_id / "originals" / (media_id + media["ext"])
    # Sound first: reading it cannot be interrupted, so it must not hold up a removal later on.
    warnings, sound = [], None
    if media["has_audio"]:
        try:
            sound = _sound(path)
        except ffmpeg.UnreadableMedia:
            if media["kind"] == "music":
                raise
            warnings.append("The sound could not be read.")
    if media["kind"] == "music":
        return music.measure(sound)
    is_reference = media["kind"] == "reference"
    scale = SIZE / max(media["width"], media["height"])
    width, height = (max(2, round(side * scale / 2) * 2) for side in (media["width"], media["height"]))

    change, steps, sharpness, brightness, blown = [], [], [], [], []
    thumbs, colours = [], []  # reference only
    candidates: dict[int, tuple[float, float, bytes]] = {}  # sharpest frame of each short interval
    interval = max(0.25, media["duration"] / 2400)  # limits memory on very long videos
    old_hsv = old_gray = None
    for index, frame in enumerate(_frames(path, width, height, media_id)):
        time = index / FPS
        hsv, gray = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV), cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        sharp = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        sharpness.append(sharp)
        brightness.append(float(gray.mean()))
        blown.append(float((gray > 250).mean()))
        change.append(0.0 if old_hsv is None else float(np.mean(cv2.mean(cv2.absdiff(hsv, old_hsv))[:3])))
        steps.append((np.nan,) * 3 if old_gray is None else _camera_step(old_gray, gray))
        slot = int(time / interval)
        if slot not in candidates or sharp > candidates[slot][0]:
            candidates[slot] = (sharp, time, cv2.imencode(".jpg", frame)[1].tobytes())
        if is_reference:
            thumbs.append(cv2.resize(gray, style.THUMB, interpolation=cv2.INTER_AREA))
            if index % (FPS * max(1, int(media["duration"] / 300))) == 0:  # at most about 300 samples
                colours.append(cv2.resize(frame, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA))
        old_hsv, old_gray = hsv, gray
        _progress[media_id] = min(0.98, time / media["duration"])
    if not change:
        raise ffmpeg.UnreadableMedia("No pictures could be read from this video.")

    change, steps = np.array(change), np.array(steps)
    cuts = _find_cuts(change)
    transitions = []
    if is_reference:
        cuts, transitions = style.find_transitions(cuts, style.find_blends(np.stack(thumbs)))
    edges = [*cuts, len(change)]
    spans = [(a / FPS, b / FPS) for a, b in zip(edges, edges[1:])]

    scenes = []
    for number, (a, b) in enumerate(zip(edges, edges[1:]), 1):
        inside = slice(a + 1, b)
        light, sharp = float(np.median(brightness[a:b])), float(np.median(sharpness[a:b]))
        camera = _camera(steps, sharpness, a, b)
        # Starting points for real footage. They only add hints; nothing is discarded.
        issues = [
            name for name, bad in (
                ("shaky", any(piece["shaky"] for piece in camera)), ("blurry", sharp < BLURRY), ("dark", light < 40),
                ("overexposed", float(np.median(blown[a:b])) > 0.25),
            ) if bad
        ]
        scenes.append({
            "number": number, "start": round(a / FPS, 2), "end": round(b / FPS, 2), "camera": camera,
            "activity": round(float(change[inside].mean()), 1) if b - a > 1 else 0.0,
            "sharpness": round(sharp), "brightness": round(light),
            "loudness_db": None if sound is None else music.decibels(
                sound[int(a / FPS * music.RATE):int(b / FPS * music.RATE)]
            ),
            "issues": issues,
        })

    # Busiest moments, at least two seconds apart, ignoring the cuts themselves.
    busy = np.convolve(np.where(np.isin(np.arange(len(change)), cuts), 0, change), np.ones(5) / 5, "same")
    moments: list[float] = []
    for i in np.argsort(-busy):
        if len(moments) == 5 or busy[i] < 2:
            break
        if all(abs(i / FPS - m) >= 2 for m in moments):
            moments.append(round(float(i / FPS), 2))

    frames, pictures = [], []
    every = list(candidates.values())
    for scene, target in _pick_frames(spans):
        start, end = spans[scene]
        own = [c for c in every if start <= c[1] < end] or every
        _, time, picture = min(own, key=lambda c: abs(c[1] - target))
        frames.append({"scene": scene + 1, "time": round(time, 2)})
        pictures.append(picture)
    folder = sheet_folder(project_id, media_id)
    sheets = _write_sheets(folder, [f"Scene {f['scene']}  {f['time']:.1f}s" for f in frames], pictures, height)
    read, expected = len(change) / FPS, media["duration"]
    if read < expected - max(1, expected * 0.05):
        warnings.append(f"The picture stops at {read:.1f} of {expected:.1f} seconds. The file may be damaged.")
    result = {
        "warning": " ".join(warnings) or None,
        "scenes": scenes, "moments": sorted(moments), "frames": frames, "sheets": sheets,
    }
    if is_reference:
        tempo, beats = music.find_beats(sound) if sound is not None else (None, [])
        joins = [(t["start"] + t["end"] + 1) / 2 / FPS for t in transitions if not t["kind"].startswith("fade")]
        labels, pictures = _transition_pictures(path, width, height, media_id, transitions)
        result["style"] = {
            "rhythm": style.measure_rhythm(spans),
            "transitions": [
                {"kind": t["kind"], "time": round((t["start"] + t["end"] + 1) / 2 / FPS, 2),
                 "duration": 0 if t["kind"] == "cut" else round((t["end"] - t["start"]) / FPS, 2)}
                for t in transitions
            ],
            "colour": style.measure_colour(colours),
            "camera": style.share_of_time([piece for scene in scenes for piece in scene["camera"]]),
            "tempo": tempo,
            "sync": style.measure_sync(joins, beats, tempo),
            # Numbered straight after the ordinary sheets.
            "transition_sheets": _write_sheets(folder, labels, pictures, height, sheets + 1),
        }
    return result


def _sound(path: Path) -> np.ndarray:
    data = ffmpeg.run_bytes(
        [*ffmpeg.INPUT_SAFETY, "-i", str(path), "-map", "0:a:0", "-ac", "1", "-ar", str(music.RATE), "-f", "s16le", "-"], 600
    )
    return np.frombuffer(data[:len(data) // 2 * 2], np.int16)
