import json
import shutil
import sqlite3
import uuid
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal
from urllib.parse import unquote

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from pydantic import BaseModel
from starlette.requests import ClientDisconnect

from . import analysis, config, db, ffmpeg, projects

router = APIRouter(prefix="/api/projects/{project_id}/media", tags=["media"])

Kind = Literal["video", "photo", "music", "reference"]

VIDEO_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
    ".webm": "video/webm", ".avi": "video/x-msvideo", ".mts": "video/mp2t", ".m2ts": "video/mp2t",
}
TYPES: dict[str, dict[str, str]] = {
    "video": VIDEO_TYPES,
    "reference": VIDEO_TYPES,
    "photo": {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"},
    "music": {
        ".mp3": "audio/mpeg", ".wav": "audio/wav", ".m4a": "audio/mp4",
        ".aac": "audio/aac", ".flac": "audio/flac", ".ogg": "audio/ogg",
    },
}
COLUMNS = ("id", "kind", "name", "size", "duration", "width", "height", "fps", "codec", "has_audio", "created_at")
WRITE_SIZE = 4 * 1024**2
DISK_RESERVE = 2 * 1024**3  # keep this much free so the computer stays usable


class Media(BaseModel):
    id: str
    kind: Kind
    name: str
    size: int
    duration: float | None
    width: int | None
    height: int | None
    fps: float | None
    codec: str | None
    has_audio: bool
    created_at: str
    # None for photos and music, which are not analysed.
    analysis: Literal["waiting", "running", "done", "failed"] | None = None
    analysis_progress: float = 0
    analysis_error: str | None = None


def _folder(project_id: str) -> Path:
    return config.STORAGE / "projects" / project_id


def _thumbnail(project_id: str, media_id: str) -> Path:
    return _folder(project_id) / "analysis" / "thumbnails" / f"{media_id}.jpg"


def _row(project_id: str, media_id: str) -> sqlite3.Row:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT * FROM media WHERE id = ? AND project_id = ?", (media_id, project_id)
        ).fetchone()
    if row is None:
        raise HTTPException(404, "File not found")
    return row


def _check_can_upload(project_id: str, kind: str, size: int) -> None:
    with db.connect() as conn:
        if conn.execute("SELECT 1 FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
            raise HTTPException(404, "Project not found")
        if kind == "reference" and conn.execute(
            "SELECT 1 FROM media WHERE project_id = ? AND kind = 'reference'", (project_id,)
        ).fetchone():
            raise HTTPException(409, "This project already has a reference video. Remove it first.")
    if not (ffmpeg.find("ffmpeg") and ffmpeg.find("ffprobe")):
        raise HTTPException(503, "FFmpeg is not installed. Follow the setup steps in the README, then try again.")
    if shutil.disk_usage(config.STORAGE).free - size < DISK_RESERVE:
        raise HTTPException(507, "There is not enough free disk space for this file. You can empty the storage/trash folder.")


def _save(project_id: str, kind: str, name: str, ext: str, media_id: str, partial: Path) -> Media:
    """Inspect a finished upload, then record it. The database row is written last."""
    thumbnail = _thumbnail(project_id, media_id)
    original = partial.with_name(media_id + ext)
    try:
        info = ffmpeg.inspect(partial, kind, thumbnail)
        media = Media(
            id=media_id, kind=kind, name=name, size=partial.stat().st_size,
            created_at=datetime.now(UTC).isoformat(), **vars(info),
        )
        partial.rename(original)
        values = {**media.model_dump(include=set(COLUMNS)), "project_id": project_id, "ext": ext}
        with db.connect() as conn:
            conn.execute(
                f"INSERT INTO media ({', '.join(values)}) VALUES ({', '.join(':' + k for k in values)})",
                values,
            )
            projects.touch(conn, project_id)
        if kind in analysis.KINDS:
            media.analysis = "waiting"
            analysis.enqueue(media_id)
        return media
    except BaseException as exc:
        original.unlink(missing_ok=True)
        thumbnail.unlink(missing_ok=True)
        if isinstance(exc, ffmpeg.UnreadableMedia):
            raise HTTPException(422, str(exc)) from exc
        if isinstance(exc, sqlite3.IntegrityError):
            raise HTTPException(409, "The project changed during the upload. Refresh and try again.") from exc
        raise


@router.get("")
def list_media(project_id: str) -> list[Media]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT media.*, result IS NOT NULL AS analysed, error FROM media"
            " LEFT JOIN analysis ON media_id = id WHERE project_id = ? ORDER BY created_at",
            (project_id,),
        ).fetchall()
    return [_with_analysis(row) for row in rows]


def _with_analysis(row: sqlite3.Row) -> Media:
    media = Media(**{key: row[key] for key in COLUMNS})
    if media.kind in analysis.KINDS:
        progress = analysis.progress(media.id)
        media.analysis_error = row["error"] or analysis.unsaved.get(media.id)
        media.analysis_progress = progress or 0
        media.analysis = (
            "done" if row["analysed"] else "failed" if media.analysis_error
            else "waiting" if progress is None else "running"
        )
    return media


@router.post("", status_code=201)
async def upload(
    project_id: str,
    kind: Kind,
    request: Request,
    x_filename: Annotated[str, Header(max_length=2000)],
    content_length: Annotated[int, Header(ge=0)] = 0,
) -> Media:
    """The request body is the file itself, streamed straight to its final folder.

    A form upload would first write a second copy to the system temp drive.
    """
    name = PurePosixPath(unquote(x_filename).replace("\\", "/")).name[:255]
    ext = PurePosixPath(name).suffix.lower()
    if ext not in TYPES[kind]:
        allowed = ", ".join(e[1:].upper() for e in TYPES[kind])
        raise HTTPException(415, f"This file type is not supported here. Use {allowed}.")
    await run_in_threadpool(_check_can_upload, project_id, kind, content_length)

    media_id = uuid.uuid4().hex[:12]
    partial = _folder(project_id) / "originals" / f"{media_id}.part{ext}"
    try:
        with partial.open("wb") as file:
            buffer = bytearray()
            async for chunk in request.stream():
                buffer += chunk
                if len(buffer) >= WRITE_SIZE:
                    await run_in_threadpool(file.write, buffer)
                    buffer = bytearray()
            await run_in_threadpool(file.write, buffer)
        return await run_in_threadpool(_save, project_id, kind, name, ext, media_id, partial)
    except ClientDisconnect as exc:
        raise HTTPException(400, "The upload was cancelled.") from exc
    except OSError as exc:
        raise HTTPException(507, "The file could not be saved. Check your free disk space.") from exc
    finally:
        partial.unlink(missing_ok=True)


@router.get("/{media_id}/thumbnail")
def thumbnail(project_id: str, media_id: str) -> FileResponse:
    _row(project_id, media_id)
    path = _thumbnail(project_id, media_id)
    if not path.is_file():
        raise HTTPException(404, "Thumbnail not found")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/{media_id}/file")
def original(project_id: str, media_id: str) -> FileResponse:
    row = _row(project_id, media_id)
    path = _folder(project_id) / "originals" / (media_id + row["ext"])
    if not path.is_file():
        raise HTTPException(404, "The original file is missing from storage")
    return FileResponse(
        path, media_type=TYPES[row["kind"]][row["ext"]], headers={"X-Content-Type-Options": "nosniff"}
    )


@router.get("/{media_id}/analysis")
def get_analysis(project_id: str, media_id: str) -> dict:
    _row(project_id, media_id)
    with db.connect() as conn:
        row = conn.execute("SELECT result FROM analysis WHERE media_id = ?", (media_id,)).fetchone()
    if row is None or row["result"] is None:
        raise HTTPException(404, "This video has not been analysed yet")
    return json.loads(row["result"])


@router.post("/{media_id}/analysis", status_code=202)
def retry_analysis(project_id: str, media_id: str) -> None:
    """Analyse again after a failure. Finished and queued videos are left alone."""
    _row(project_id, media_id)
    with db.connect() as conn:
        failed = conn.execute(
            "DELETE FROM analysis WHERE media_id = ? AND error IS NOT NULL", (media_id,)
        ).rowcount
    if analysis.unsaved.pop(media_id, None) or failed:
        analysis.enqueue(media_id)


@router.get("/{media_id}/sheets/{number}")
def sheet(project_id: str, media_id: str, number: int) -> FileResponse:
    _row(project_id, media_id)
    path = analysis.sheet_folder(project_id, media_id) / f"{number}.jpg"
    if not path.is_file():
        raise HTTPException(404, "Sheet not found")
    return FileResponse(path, media_type="image/jpeg")


@router.delete("/{media_id}", status_code=204)
def remove(project_id: str, media_id: str) -> None:
    """Take a file out of the project and move it to storage/trash."""
    row = _row(project_id, media_id)
    path = _folder(project_id) / "originals" / (media_id + row["ext"])
    trash = config.STORAGE / "trash"
    trash.mkdir(exist_ok=True)
    with analysis.released(project_id, media_id), db.connect() as conn:
        conn.execute("DELETE FROM media WHERE id = ?", (media_id,))
        projects.touch(conn, project_id)
        try:
            if path.exists():
                path.rename(trash / f"{project_id}-{path.name}")
        except OSError as exc:  # raising rolls the row deletion back
            raise HTTPException(409, "This file is in use. Close it and try again.") from exc
    _thumbnail(project_id, media_id).unlink(missing_ok=True)
    shutil.rmtree(analysis.sheet_folder(project_id, media_id), ignore_errors=True)


def clear_partial_uploads() -> None:
    """Remove uploads that were cut off when the backend last stopped."""
    for path in (config.STORAGE / "projects").glob("*/originals/*.part.*"):
        path.unlink(missing_ok=True)
