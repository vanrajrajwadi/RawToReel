"""Edit versions, change requests and renders. Used by the web app and by Claude's MCP server."""

import json
import re
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import quote

import cv2
import numpy as np
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from . import analysis, config, db, engine, media, projects, renders
from .timeline import Timeline

router = APIRouter(prefix="/api/projects/{project_id}", tags=["edits"])

Words = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
SHEET = 12  # pictures on one contact sheet
_activity: dict[str, tuple[str, float]] = {}  # what Claude is doing, per project


class Submission(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: Words
    timeline: Timeline
    answered_requests: list[int] = []


class Change(BaseModel):
    text: Words


class RenderOrder(BaseModel):
    version: int
    kind: Literal["preview", "1080p", "4k"]


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _version(conn, project_id: str, version: int):
    projects._get(conn, project_id)
    row = conn.execute("SELECT * FROM timelines WHERE project_id = ? AND version = ?", (project_id, version)).fetchone()
    if row is None:
        raise HTTPException(404, "That version does not exist")
    return row


def _render(row) -> dict:
    progress = renders.progress(row["id"])
    running = row["status"] == "waiting" and progress is not None
    return {**dict(row), "status": "running" if running else row["status"], "progress": progress or 0}


@router.get("/edit")
def overview(project_id: str) -> dict:
    """Everything the Edit, Preview and Export pages show."""
    with db.connect() as conn:
        projects._get(conn, project_id)
        versions = conn.execute(
            "SELECT version, summary, created_at FROM timelines WHERE project_id = ? ORDER BY version DESC", (project_id,)
        ).fetchall()
        requests = conn.execute("SELECT * FROM requests WHERE project_id = ? ORDER BY id", (project_id,)).fetchall()
        rows = conn.execute("SELECT * FROM renders WHERE project_id = ? ORDER BY created_at DESC", (project_id,)).fetchall()
    text, when = _activity.get(project_id, (None, 0))
    return {
        "versions": [dict(v) for v in versions],
        "requests": [dict(r) for r in requests],
        "renders": [_render(r) for r in rows],
        "activity": {"text": text, "seconds_ago": round(time.time() - when)} if text else None,
    }


@router.post("/activity", status_code=204)
def set_activity(project_id: str, body: Change) -> None:
    with db.connect() as conn:
        projects._get(conn, project_id)
    _activity[project_id] = (body.text, time.time())


def _add_version(conn, project_id: str, summary: str, timeline: Timeline) -> tuple[int, str]:
    version = conn.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 FROM timelines WHERE project_id = ?", (project_id,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO timelines VALUES (?, ?, ?, ?, ?)",
        (project_id, version, timeline.model_dump_json(exclude_defaults=True), summary, _now()),
    )
    projects.touch(conn, project_id)
    return version, renders.add(conn, project_id, version, "preview")


@router.post("/timelines", status_code=201)
def submit(project_id: str, body: Submission) -> dict:
    """Check a timeline, save it as a new version and start its preview."""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # so two submissions cannot take the same number
        projects._get(conn, project_id)
        report = renders.review(body.timeline, *renders.context(conn, project_id))
        if report["errors"]:
            raise HTTPException(422, "Nothing was saved. Fix these and submit again:\n- " + "\n- ".join(report["errors"]))
        version, render_id = _add_version(conn, project_id, body.summary, body.timeline)
        for number in body.answered_requests:
            conn.execute(
                "UPDATE requests SET version = ? WHERE id = ? AND project_id = ? AND version IS NULL",
                (version, number, project_id),
            )
    renders.begin(render_id)
    return {"version": version, "render_id": render_id, **report}


@router.get("/timelines/{version}")
def get_timeline(project_id: str, version: int) -> dict:
    with db.connect() as conn:
        row = _version(conn, project_id, version)
        report = renders.review(*renders.load(conn, project_id, version))
    return {"version": version, "summary": row["summary"], "timeline": json.loads(row["timeline"]), **report}


@router.post("/timelines/{version}/restore", status_code=201)
def restore(project_id: str, version: int) -> dict:
    """Copy an older version to the top. Nothing is ever overwritten."""
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        row = _version(conn, project_id, version)
        timeline = Timeline.model_validate_json(row["timeline"])
        summary = re.sub(r"^(Restored version \d+: )+", "", row["summary"])
        added, render_id = _add_version(conn, project_id, f"Restored version {version}: {summary}", timeline)
    renders.begin(render_id)
    return {"version": added}


@router.post("/requests", status_code=201)
def add_request(project_id: str, body: Change) -> dict:
    with db.connect() as conn:
        projects._get(conn, project_id)
        cursor = conn.execute(
            "INSERT INTO requests (project_id, text, created_at) VALUES (?, ?, ?)", (project_id, body.text, _now())
        )
        return dict(conn.execute("SELECT * FROM requests WHERE id = ?", (cursor.lastrowid,)).fetchone())


@router.delete("/requests/{number}", status_code=204)
def remove_request(project_id: str, number: int) -> None:
    with db.connect() as conn:
        conn.execute("DELETE FROM requests WHERE id = ? AND project_id = ? AND version IS NULL", (number, project_id))


@router.post("/renders", status_code=201)
def start_render(project_id: str, body: RenderOrder) -> dict:
    with db.connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        _version(conn, project_id, body.version)
        same = conn.execute(
            "SELECT * FROM renders WHERE project_id = ? AND version = ? AND kind = ? AND status = 'waiting'",
            (project_id, body.version, body.kind),
        ).fetchone()
        if same:  # already on its way
            return _render(same)
        render_id = renders.add(conn, project_id, body.version, body.kind)
        row = conn.execute("SELECT * FROM renders WHERE id = ?", (render_id,)).fetchone()
    renders.begin(render_id)
    return _render(row)


def _find_render(project_id: str, render_id: str) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM renders WHERE id = ? AND project_id = ?", (render_id, project_id)).fetchone()
        if row is None:
            raise HTTPException(404, "Render not found")
        return {**_render(row), "project": projects._get(conn, project_id).name}


@router.get("/renders/{render_id}")
def get_render(project_id: str, render_id: str) -> dict:
    return _find_render(project_id, render_id)


@router.post("/renders/{render_id}/cancel", status_code=202)
def cancel_render(project_id: str, render_id: str) -> None:
    _find_render(project_id, render_id)
    renders.cancel(project_id, render_id)


@router.delete("/renders/{render_id}", status_code=204)
def remove_render(project_id: str, render_id: str) -> None:
    """Delete a finished file. It can always be rendered again from its version."""
    if _find_render(project_id, render_id)["status"] in ("waiting", "running"):
        raise HTTPException(409, "Cancel this render first.")
    try:
        (renders.folder(project_id) / f"{render_id}.mp4").unlink(missing_ok=True)
    except OSError as exc:
        raise HTTPException(409, "This file is in use. Close it and try again.") from exc
    with db.connect() as conn:
        conn.execute("DELETE FROM renders WHERE id = ?", (render_id,))


def _finished(project_id: str, render_id: str) -> tuple[dict, Path]:
    render = _find_render(project_id, render_id)
    path = renders.folder(project_id) / f"{render_id}.mp4"
    if render["status"] != "done" or not path.is_file():
        raise HTTPException(404, "This video is not ready")
    return render, path


@router.get("/renders/{render_id}/file")
def render_file(project_id: str, render_id: str, download: bool = False) -> FileResponse:
    render, path = _finished(project_id, render_id)
    if not download:
        return FileResponse(path, media_type="video/mp4")
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", render["project"]).strip(". ") or "video"
    name = f"{name} v{render['version']} {render['kind']}.mp4"
    return FileResponse(path, media_type="video/mp4", headers={"Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}"})


def _sheet(labels: list[str], pictures: list[bytes]) -> Response:
    """One contact sheet as a JPEG."""
    with tempfile.TemporaryDirectory() as temporary:
        tallest = max(cv2.imdecode(np.frombuffer(p, np.uint8), cv2.IMREAD_COLOR).shape[0] for p in pictures)
        analysis._write_sheets(Path(temporary), labels, pictures, tallest)
        return Response((Path(temporary) / "1.jpg").read_bytes(), media_type="image/jpeg")


Moment = Annotated[float, Query(ge=0, le=36000)]


def _spread(start: float, end: float | None, length: float) -> list[float]:
    end = min(end or length, length)
    if end <= start:
        raise HTTPException(422, f"end must be after start, and start before {length:.2f} s.")
    return [start + (end - start) * (n + 0.5) / SHEET for n in range(SHEET)]


@router.get("/renders/{render_id}/sheet")
def render_sheet(project_id: str, render_id: str, start: Moment = 0, end: Moment | None = None) -> Response:
    """Twelve pictures from a finished render, so Claude can check its own work."""
    render, path = _finished(project_id, render_id)
    times = _spread(start, end, render["duration"])
    return _sheet([f"{t:.2f}s" for t in times], engine.still_frames(path, times))


@router.get("/media/{media_id}/frames")
def source_frames(project_id: str, media_id: str, start: Moment = 0, end: Moment | None = None) -> Response:
    """Twelve pictures from part of an uploaded video, for choosing exact cut points."""
    row = media._row(project_id, media_id)
    if row["kind"] not in ("video", "reference"):
        raise HTTPException(422, "Only videos have frames.")
    times = _spread(start, end, row["duration"])
    path = config.STORAGE / "projects" / project_id / "originals" / (media_id + row["ext"])
    return _sheet([f"{t:.2f}s" for t in times], engine.still_frames(path, times))


@router.get("/photo-sheets/{number}")
def photo_sheet(project_id: str, number: Annotated[int, Field(ge=1)]) -> Response:
    """Photos in upload order, twelve to a sheet, labelled with their ids."""
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT id FROM media WHERE project_id = ? AND kind = 'photo' ORDER BY created_at LIMIT ? OFFSET ?",
            (project_id, SHEET, (number - 1) * SHEET),
        ).fetchall()
    if not rows:
        raise HTTPException(404, "There are no photos on this sheet")
    pictures = []
    for row in rows:
        path = media._thumbnail(project_id, row["id"])
        image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR) if path.is_file() else np.zeros((288, 384, 3), np.uint8)
        scale = min(analysis.SIZE / image.shape[1], analysis.MAX_CELL_HEIGHT / image.shape[0])
        image = cv2.resize(image, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
        pictures.append(cv2.imencode(".jpg", image)[1].tobytes())
    return _sheet([row["id"] for row in rows], pictures)
