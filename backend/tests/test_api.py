import pytest
from fastapi.testclient import TestClient

from app import config, projects, system
from app.main import app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE", tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        yield client


def create(client, **fields):
    response = client.post("/api/projects", json={"name": "Goa trip", **fields})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_persists_and_makes_folders(client, tmp_path):
    project = create(client, name="  Goa trip  ", aspect_ratio="9:16", target_duration=60)
    assert project["name"] == "Goa trip"
    assert client.get(f"/api/projects/{project['id']}").json() == project
    folders = {p.name for p in (tmp_path / "projects" / project["id"]).iterdir()}
    assert folders == {"originals", "analysis", "timelines", "renders"}


@pytest.mark.parametrize(
    "bad",
    [{"name": "   "}, {"name": "x" * 101}, {"aspect_ratio": "4:3"}, {"fps": 29},
     {"target_duration": 2}, {"instructions": "x" * 5001}, {"unknown": 1}],
)
def test_create_rejects_bad_input(client, bad):
    assert client.post("/api/projects", json={"name": "ok", **bad}).status_code == 422
    assert client.get("/api/projects").json() == []


def test_update_changes_only_sent_fields_and_reorders(client):
    first, _second = create(client, target_duration=60), create(client, name="Second")
    url = f"/api/projects/{first['id']}"
    updated = client.patch(url, json={"instructions": "Slow, warm"}).json()
    assert (updated["instructions"], updated["target_duration"]) == ("Slow, warm", 60)
    assert client.get("/api/projects").json()[0]["id"] == first["id"]
    assert client.patch(url, json={"target_duration": None}).json()["target_duration"] is None
    assert client.patch(url, json={"name": None}).status_code == 422


def test_delete_moves_files_to_trash(client, tmp_path):
    project = create(client)
    (tmp_path / "projects" / project["id"] / "originals" / "clip.mp4").write_bytes(b"raw")
    assert client.delete(f"/api/projects/{project['id']}").status_code == 204
    assert client.get(f"/api/projects/{project['id']}").status_code == 404
    assert [p.read_bytes() for p in (tmp_path / "trash").glob("*/originals/clip.mp4")] == [b"raw"]


def test_delete_keeps_project_when_files_are_locked(client, monkeypatch):
    project = create(client)

    def locked(*_):
        raise PermissionError

    monkeypatch.setattr(projects.config.STORAGE.__class__, "rename", locked)
    assert client.delete(f"/api/projects/{project['id']}").status_code == 409
    assert client.get(f"/api/projects/{project['id']}").status_code == 200


def test_missing_project(client):
    assert client.get("/api/projects/nope").status_code == 404
    assert client.patch("/api/projects/nope", json={}).status_code == 404
    assert client.delete("/api/projects/nope").status_code == 404


def test_system_reports_real_state_without_leaking_key(client, monkeypatch):
    monkeypatch.setattr(system.shutil, "which", lambda _: None)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret-value")
    response = client.get("/api/system")
    checks = {c["key"]: c for c in response.json()}
    assert checks["ffmpeg"]["status"] == "missing"
    assert checks["billing"]["status"] == "warning"
    assert "secret-value" not in response.text


def test_only_local_hosts_and_frontend_origin(client):
    assert client.get("/api/health", headers={"Host": "evil.example"}).status_code == 400
    allowed = client.get("/api/health", headers={"Origin": "http://localhost:3000"})
    assert allowed.headers["access-control-allow-origin"] == "http://localhost:3000"
    denied = client.get("/api/health", headers={"Origin": "http://evil.example"})
    assert "access-control-allow-origin" not in denied.headers
