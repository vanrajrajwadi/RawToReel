import uuid
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from . import analysis, config, db, renders

router = APIRouter(prefix="/api/projects", tags=["projects"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Instructions = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Aspect = Literal["16:9", "9:16", "1:1"]
Resolution = Literal["1080p", "4k"]
Fps = Literal[24, 25, 30, 60]
Duration = Annotated[int, Field(ge=5, le=3600)]

SUBFOLDERS = ("originals", "analysis", "renders")


class ProjectCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    aspect_ratio: Aspect = "16:9"
    resolution: Resolution = "1080p"
    fps: Fps = 30
    target_duration: Duration | None = None  # seconds; None lets the director decide
    instructions: Instructions = ""


class ProjectUpdate(BaseModel):
    """Only the fields that are sent change. target_duration alone may be null."""

    model_config = ConfigDict(extra="forbid")

    name: Name | None = None
    aspect_ratio: Aspect | None = None
    resolution: Resolution | None = None
    fps: Fps | None = None
    target_duration: Duration | None = None
    instructions: Instructions | None = None

    @model_validator(mode="after")
    def reject_nulls(self):
        for field in self.model_fields_set - {"target_duration"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} cannot be null")
        return self


class Project(ProjectCreate):
    id: str
    created_at: str
    updated_at: str


def _now() -> str:
    return datetime.now(UTC).isoformat()


def touch(conn, project_id: str) -> None:
    """Mark a project as edited just now."""
    conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (_now(), project_id))


def _get(conn, project_id: str) -> Project:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Project not found")
    return Project(**row)


@router.get("")
def list_projects() -> list[Project]:
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()
    return [Project(**row) for row in rows]


@router.post("", status_code=201)
def create_project(body: ProjectCreate) -> Project:
    now = _now()
    project = Project(id=uuid.uuid4().hex[:12], created_at=now, updated_at=now, **body.model_dump())
    folder = config.STORAGE / "projects" / project.id
    for name in SUBFOLDERS:
        (folder / name).mkdir(parents=True)
    values = project.model_dump()
    with db.connect() as conn:
        conn.execute(
            f"INSERT INTO projects ({', '.join(values)}) VALUES ({', '.join(':' + k for k in values)})",
            values,
        )
    return project


@router.get("/{project_id}")
def get_project(project_id: str) -> Project:
    with db.connect() as conn:
        return _get(conn, project_id)


@router.patch("/{project_id}")
def update_project(project_id: str, body: ProjectUpdate) -> Project:
    changes = body.model_dump(exclude_unset=True)
    with db.connect() as conn:
        _get(conn, project_id)
        if changes:
            changes["updated_at"] = _now()
            # Column names come from the model above, never from the request.
            assignments = ", ".join(f"{key} = :{key}" for key in changes)
            conn.execute(f"UPDATE projects SET {assignments} WHERE id = :id", {**changes, "id": project_id})
        return _get(conn, project_id)


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str) -> None:
    """Remove the project from the app and move its files to storage/trash."""
    with renders.released(project_id), analysis.released(project_id), db.connect() as conn:
        _get(conn, project_id)
        conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
        folder = config.STORAGE / "projects" / project_id
        if folder.exists():
            trash = config.STORAGE / "trash"
            trash.mkdir(exist_ok=True)
            stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
            try:
                folder.rename(trash / f"{project_id}-{stamp}")
            except OSError as exc:  # raising rolls the row deletion back
                raise HTTPException(409, "Project files are in use. Close them and try again.") from exc
