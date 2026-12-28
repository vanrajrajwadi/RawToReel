"""Renders previews and exports, one at a time, on a background thread."""

import json
import logging
import queue
import shutil
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from . import config, db, engine, ffmpeg
from .timeline import Timeline, check

_jobs: queue.SimpleQueue = queue.SimpleQueue()
_gate = threading.Lock()  # held while files are open
_guard = threading.Lock()  # protects _current
_current: tuple[str, str] | None = None  # (project_id, render_id)
_cancel = threading.Event()
_shutdown = threading.Event()
_progress: dict[str, float] = {}
_thread: threading.Thread | None = None


def folder(project_id: str) -> Path:
    return config.STORAGE / "projects" / project_id / "renders"


def start() -> None:
    """Start the worker and continue what was interrupted when the app last closed."""
    global _jobs, _thread
    _jobs = queue.SimpleQueue()
    _shutdown.clear()
    for leftover in (config.STORAGE / "projects").glob("*/renders/work-*"):
        shutil.rmtree(leftover, ignore_errors=True)
    with db.connect() as conn:
        rows = conn.execute("SELECT id FROM renders WHERE status = 'waiting' ORDER BY created_at").fetchall()
    for row in rows:
        _jobs.put(row["id"])
    _thread = threading.Thread(target=_work, name="renders", daemon=True)
    _thread.start()


def stop() -> None:
    _shutdown.set()
    _cancel.set()
    _jobs.put(None)
    if _thread:
        _thread.join()


def progress(render_id: str) -> float | None:
    """0 to 1 while running, None otherwise."""
    return _progress.get(render_id)


def add(conn, project_id: str, version: int, kind: str) -> str:
    """Record a render. Call begin() with the id after the transaction is saved.

    A new preview replaces older ones that are still waiting or running.
    """
    if kind == "preview":
        old = conn.execute(
            "SELECT id FROM renders WHERE project_id = ? AND kind = 'preview' AND status = 'waiting'", (project_id,)
        ).fetchall()
        for row in old:
            conn.execute("UPDATE renders SET status = 'cancelled' WHERE id = ?", (row["id"],))
            _interrupt(row["id"])
    render_id = uuid.uuid4().hex[:12]
    conn.execute(
        "INSERT INTO renders (id, project_id, version, kind, status, created_at) VALUES (?, ?, ?, ?, 'waiting', ?)",
        (render_id, project_id, version, kind, datetime.now(UTC).isoformat()),
    )
    return render_id


def begin(render_id: str) -> None:
    _jobs.put(render_id)


def _interrupt(render_id: str) -> None:
    with _guard:
        if _current and _current[1] == render_id:
            _cancel.set()


def cancel(project_id: str, render_id: str) -> None:
    with db.connect() as conn:
        conn.execute(
            "UPDATE renders SET status = 'cancelled' WHERE id = ? AND project_id = ? AND status = 'waiting'",
            (render_id, project_id),
        )
    _interrupt(render_id)


@contextmanager
def released(project_id: str) -> Iterator[None]:
    """Stop this project's render, since Windows cannot move an open file."""
    while not (held := _gate.acquire(timeout=0.05)):
        with _guard:
            if _current and _current[0] != project_id:
                break
            if _current:
                _cancel.set()
    try:
        yield
    finally:
        if held:
            _gate.release()


def _work() -> None:
    while (render_id := _jobs.get()) is not None and not _shutdown.is_set():
        with _gate:
            try:
                _run_job(render_id)
            except Exception:  # one bad job must not stop the ones after it
                logging.exception("Render %s could not be recorded", render_id)


def load(conn, project_id: str, version: int) -> tuple[Timeline, dict[str, dict], dict, list[float]]:
    """The timeline with everything needed to check it."""
    row = conn.execute("SELECT timeline FROM timelines WHERE project_id = ? AND version = ?", (project_id, version)).fetchone()
    return Timeline.model_validate_json(row["timeline"]), *context(conn, project_id)


def context(conn, project_id: str) -> tuple[dict[str, dict], dict, dict[str, list[float]]]:
    """(media rows by id, project row, beat times by music id)."""
    media = {row["id"]: dict(row) for row in conn.execute("SELECT * FROM media WHERE project_id = ?", (project_id,))}
    project = dict(conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone())
    beats = {
        row["id"]: json.loads(row["result"])["beats"] for row in conn.execute(
            "SELECT media.id, result FROM media JOIN analysis ON media_id = media.id"
            " WHERE project_id = ? AND kind = 'music' AND result IS NOT NULL", (project_id,)
        )
    }
    return media, project, beats


def review(timeline: Timeline, media: dict, project: dict, beats: dict) -> dict:
    return check(timeline, media, project, beats.get(timeline.music.media_id, []) if timeline.music else [])


def _run_job(render_id: str) -> None:
    global _current
    with db.connect() as conn:
        render = conn.execute("SELECT * FROM renders WHERE id = ? AND status = 'waiting'", (render_id,)).fetchone()
        if render is None:  # cancelled, or its project was deleted
            return
        project_id = render["project_id"]
        with _guard:
            _current = (project_id, render_id)
            _cancel.clear()
        loaded = load(conn, project_id, render["version"])
    if _shutdown.is_set():
        _cancel.set()
    _progress[render_id] = 0.0
    timeline, media, project, _ = loaded
    quality = "preview" if render["kind"] == "preview" else render["kind"]
    work, output = folder(project_id) / f"work-{render_id}", folder(project_id) / f"{render_id}.mp4"
    cache = folder(project_id) / "cache" if quality == "preview" else None
    width, height = engine.canvas(project["aspect_ratio"], quality)
    done = {"status": "done", "error": None, "width": width, "height": height, "fps": project["fps"], "size": None, "duration": None}
    try:
        report = review(*loaded)
        if report["errors"]:
            raise engine.RenderFailed("The files or settings changed since this version was made. " + " ".join(report["errors"][:3]))
        engine.Job(
            timeline, media, config.STORAGE / "projects" / project_id / "originals", work, cache,
            project["aspect_ratio"], quality, project["fps"], output,
            lambda share: _progress.__setitem__(render_id, share), _cancel,
        ).render()
        done |= {"size": output.stat().st_size, "duration": report["duration"]}
        if cache:
            engine.prune(cache)
    except engine.Cancelled:
        if _shutdown.is_set():
            return  # stays waiting, so it starts again next time
        done |= {"status": "cancelled"}
    except (engine.RenderFailed, ffmpeg.UnreadableMedia) as exc:
        done |= {"status": "failed", "error": str(exc)}
    except Exception:
        logging.exception("Render %s failed", render_id)
        done |= {"status": "failed", "error": "The render failed. The backend window shows the details."}
    finally:
        with _guard:
            _current = None
        _progress.pop(render_id, None)
        shutil.rmtree(work, ignore_errors=True)
    with db.connect() as conn:
        saved = conn.execute(
            f"UPDATE renders SET {', '.join(f'{key} = :{key}' for key in done)} WHERE id = :id AND status = 'waiting'",
            {**done, "id": render_id},
        ).rowcount
    if not saved:  # cancelled at the last moment
        output.unlink(missing_ok=True)
