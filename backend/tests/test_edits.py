"""Edits through the API, and through the MCP server the way Claude Code uses it."""

import json
import socket
import threading
import time

import anyio
import httpx2
import pytest
import uvicorn
from mcp import Client, StdioServerParameters
from test_media import client, pytestmark, samples, send, url  # noqa: F401

from app import config, renders
from app.main import app


def finished(client, base, kind=None):
    for _ in range(400):
        rows = [r for r in client.get(base + "/edit").json()["renders"] if kind in (None, r["kind"])]
        if rows and all(r["status"] not in ("waiting", "running") for r in rows):
            return rows
        time.sleep(0.1)
    raise AssertionError("The render did not finish")


@pytest.fixture
def base(url):
    return url.removesuffix("/media")


@pytest.fixture
def clip(client, url, samples):
    return send(client, url, samples / "clip.mp4", "video").json()["id"]


def edit(media_id, **more):
    return {"summary": "First cut", "timeline": {"clips": [{"media_id": media_id, "source_end": 1.5}], **more}}


def test_submit_render_restore_and_export(client, base, clip):
    assert client.get(base + "/edit").json() == {"versions": [], "requests": [], "renders": [], "activity": None}
    request = client.post(base + "/requests", json={"text": "Make it shorter"}).json()

    broken = client.post(base + "/timelines", json=edit("nope"))
    assert broken.status_code == 422 and "no file with the id nope" in broken.json()["detail"]
    assert client.get(base + "/edit").json()["versions"] == []

    sent = client.post(base + "/timelines", json=edit(clip) | {"answered_requests": [request["id"]]}).json()
    assert sent["version"] == 1 and sent["duration"] == 1.5
    preview = finished(client, base)[0]
    assert (preview["status"], preview["width"], preview["height"], preview["duration"]) == ("done", 960, 540, 1.5)
    assert client.get(f"{base}/renders/{preview['id']}/file", headers={"Range": "bytes=0-9"}).status_code == 206
    assert client.get(f"{base}/renders/{preview['id']}/sheet").content[:2] == b"\xff\xd8"
    assert client.get(base + "/edit").json()["requests"][0]["version"] == 1

    assert client.post(base + "/timelines/1/restore").json() == {"version": 2}
    assert client.post(base + "/timelines/2/restore").json() == {"version": 3}
    versions = client.get(base + "/edit").json()["versions"]
    assert [v["version"] for v in versions] == [3, 2, 1] and versions[0]["summary"] == "Restored version 2: First cut"
    assert client.get(base + "/timelines/3").json()["timeline"] == {"clips": [{"media_id": clip, "source_end": 1.5}]}

    client.post(base + "/renders", json={"version": 1, "kind": "1080p"})
    export = finished(client, base, "1080p")[0]
    assert (export["status"], export["width"]) == ("done", 1920)
    download = client.get(f"{base}/renders/{export['id']}/file", params={"download": True})
    assert "Test%20v1%201080p.mp4" in download.headers["content-disposition"]
    assert client.delete(f"{base}/renders/{export['id']}").status_code == 204
    assert client.get(f"{base}/renders/{export['id']}/file").status_code == 404
    left = {p.name for p in renders.folder(base.split("/")[-1]).iterdir()}
    assert not any(name.startswith("work-") for name in left) and export["id"] + ".mp4" not in left


def test_a_removed_file_is_explained(client, base, url, clip):
    client.post(base + "/timelines", json=edit(clip))
    finished(client, base)
    client.delete(f"{url}/{clip}")
    client.post(base + "/renders", json={"version": 1, "kind": "4k"})
    failed = finished(client, base, "4k")[0]
    assert failed["status"] == "failed" and "The files or settings changed" in failed["error"]
    assert client.get(base + "/timelines/1").json()["errors"]
    assert client.post(base + "/renders", json={"version": 9, "kind": "4k"}).status_code == 404


def test_cancel_and_project_removal_during_a_render(client, base, url, samples):
    clip = send(client, url, samples / "clip.mp4", "video").json()["id"]
    long = {"summary": "Long", "timeline": {"clips": [{"media_id": clip, "source_end": 2, "speed": 0.25}] * 6}}
    client.post(base + "/timelines", json=long)
    render = client.post(base + "/renders", json={"version": 1, "kind": "4k"}).json()
    client.post(f"{base}/renders/{render['id']}/cancel")
    assert finished(client, base, "4k")[0]["status"] == "cancelled"
    client.post(base + "/renders", json={"version": 1, "kind": "4k"})
    while renders.progress(client.get(base + "/edit").json()["renders"][0]["id"]) is None:
        time.sleep(0.05)
    assert client.delete(base).status_code == 204
    assert not (config.STORAGE / base[5:]).exists()


def test_photo_sheets_and_frames(client, base, url, clip, samples):
    assert client.get(base + "/photo-sheets/1").status_code == 404
    photo = send(client, url, samples / "photo.jpg", "photo").json()["id"]
    assert client.get(base + "/photo-sheets/1").content[:2] == b"\xff\xd8"
    assert client.get(f"{url}/{clip}/frames", params={"start": 0.5, "end": 1}).content[:2] == b"\xff\xd8"
    assert client.get(f"{url}/{clip}/frames", params={"start": 5}).status_code == 422
    assert client.get(f"{url}/{photo}/frames").status_code == 422


def test_claude_can_edit_through_mcp(tmp_path, monkeypatch, samples):
    """Starts the real server file over stdio against a real backend, as Claude Code does."""
    monkeypatch.setattr(config, "STORAGE", tmp_path)
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    python = config.ROOT / "backend" / ".venv" / "Scripts" / "python.exe"
    params = StdioServerParameters(
        command=str(python), args=[str(config.ROOT / "backend" / "mcp_server.py")], env={"RAWTOREEL_BACKEND": f"http://127.0.0.1:{port}"}
    )

    async def direct():
        async with httpx2.AsyncClient(base_url=f"http://127.0.0.1:{port}") as http, Client(params) as claude:
            async def use(tool, **arguments):
                result = await claude.call_tool(tool, arguments)
                return result.is_error, result.content

            project = (await http.post("/api/projects", json={"name": "Trip"})).json()["id"]
            for name, kind in (("clip.mp4", "video"), ("photo.jpg", "photo")):
                await http.post(f"/api/projects/{project}/media", params={"kind": kind},
                                content=(samples / name).read_bytes(), headers={"X-Filename": name})
            await http.post(f"/api/projects/{project}/requests", json={"text": "Slower please"})
            while any(m["analysis"] in ("waiting", "running") for m in (await http.get(f"/api/projects/{project}/media")).json()):
                await anyio.sleep(0.1)

            bad, content = await use("get_project", project_id=project)
            assert not bad
            state = json.loads(content[0].text)
            video, photo = state["media"]
            assert video["sheets"] == 1 and video["scenes"] and photo["photo_sheet"] == 1
            for tool, arguments in (
                ("view_sheet", {"media_id": video["id"]}), ("view_photos", {}),
                ("view_frames", {"media_id": video["id"], "start": 0, "end": 1}),
            ):
                bad, content = await use(tool, project_id=project, **arguments)
                assert not bad and content[0].type == "image" and content[0].mime_type == "image/jpeg"

            timeline = {"clips": [{"media_id": video["id"], "source_end": 1}, {"media_id": photo["id"]}]}
            bad, content = await use("submit_timeline", project_id=project, timeline=timeline, summary="Try")
            assert bad and "Clip 2: a photo needs a duration" in content[0].text
            timeline["clips"][1]["duration"] = 1
            bad, content = await use("submit_timeline", project_id=project, timeline=timeline, summary="Try",
                                     answered_requests=[state["open_requests"][0]["id"]])
            assert not bad
            render_id = json.loads(content[0].text)["render_id"]
            bad, content = await use("wait_for_render", project_id=project, render_id=render_id)
            assert json.loads(content[0].text)["status"] == "done"
            assert (await use("view_render", project_id=project, render_id=render_id))[1][0].type == "image"
            assert json.loads((await use("list_projects"))[1][0].text)["open_requests"] == 0
            server.should_exit = True
            await anyio.to_thread.run_sync(thread.join)
            bad, content = await use("list_projects")
            assert bad and "start.cmd" in content[0].text

    try:
        anyio.run(direct)
    finally:
        server.should_exit = True
        thread.join()
