import sqlite3
import subprocess
import time

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import analysis, config, ffmpeg
from app.main import app

FFMPEG = ffmpeg.find("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="FFmpeg is not installed")


@pytest.fixture(scope="session")
def footage(tmp_path_factory):
    """Clips with known cuts and camera moves over a detailed still picture."""
    folder = tmp_path_factory.mktemp("footage")
    noise = np.random.default_rng(1).integers(0, 255, (240, 400, 3), np.uint8)
    cv2.imwrite(str(folder / "scene.png"), cv2.resize(noise, (1200, 720), interpolation=cv2.INTER_CUBIC))
    still = ["-loop", "1", "-r", "30", "-i", str(folder / "scene.png"), "-t", "2"]

    def make(name, *args):
        subprocess.run([FFMPEG, "-v", "error", "-y", *args, "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(folder / name)], check=True)

    make("static.mp4", *still, "-vf", "crop=640:360:250:150")
    make("pan right.mp4", *still, "-vf", "crop=640:360:50+t*160:150")
    make("pan left.mp4", *still, "-vf", "crop=640:360:450-t*160:150")
    make("tilt down.mp4", *still, "-vf", "crop=640:360:300:50+t*120")
    make("zoom in.mp4", *still, "-vf", "scale=w='1200*(1+0.15*t)':h=-2:eval=frame,crop=640:360")
    make("shaky.mp4", *still, "-vf", "crop=640:360:250+12*sin(n*2.1):150+12*cos(n*2.7)")
    flash = "drawbox=c=white:t=fill:enable='between(t,1,1.06)'"
    make("flash.mp4", *still, "-vf", f"crop=640:360:250:150,{flash}")
    make("late pan.mp4", *still[:-1], "12", "-vf", "crop=640:360:'50+max(0,t-8)*100':150")
    make("whole.mkv", *still[:-1], "10", "-vf", "crop=640:360", "-g", "15")
    whole = (folder / "whole.mkv").read_bytes()
    (folder / "damaged.mkv").write_bytes(whole[:len(whole) // 2])
    make("dark.mp4", *still, "-vf", "crop=640:360:250:150,lutyuv=y=val*0.1+14")
    make("blurry.mp4", *still, "-vf", "crop=640:360:250:150,gblur=30")
    make("cuts.mp4", "-f", "lavfi", "-i", "color=red:s=640x360:r=30:d=1", "-f", "lavfi", "-i",
         "testsrc2=s=640x360:r=30:d=2", "-f", "lavfi", "-i", "color=blue:s=640x360:r=30:d=1.5",
         "-f", "lavfi", "-i", "sine=d=1", "-filter_complex",
         "[0][1][2]concat=n=3[v];[3]apad=whole_dur=4.5[a]", "-map", "[v]", "-map", "[a]")
    make("long.mp4", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=25")
    return folder


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE", tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def url(client):
    return f"/api/projects/{client.post('/api/projects', json={'name': 'Test'}).json()['id']}/media"


def send(client, url, path):
    response = client.post(url, params={"kind": "video"}, content=path.read_bytes(), headers={"X-Filename": path.name})
    assert response.status_code == 201, response.text
    return response.json()


def wait(client, url, *statuses):
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        media = client.get(url).json()[-1]
        if media["analysis"] in statuses:
            return media
        time.sleep(0.05)
    pytest.fail(f"still {media['analysis']}")


def analysed(client, url, path):
    media = send(client, url, path)
    assert media["analysis"] == "waiting"
    assert wait(client, url, "done", "failed")["analysis_error"] is None
    return media, client.get(f"{url}/{media['id']}/analysis").json()


def test_cuts_sound_and_sheets(client, url, footage):
    media, result = analysed(client, url, footage / "cuts.mp4")
    assert [s["start"] for s in result["scenes"]] == pytest.approx([0, 1, 3], abs=0.1)
    assert result["scenes"][-1]["end"] == pytest.approx(4.5, abs=0.1)
    loud, _, silent = (s["loudness_db"] for s in result["scenes"])
    assert loud > -30 and silent < -80
    assert {f["scene"] for f in result["frames"]} == {1, 2, 3}
    for frame in result["frames"]:
        scene = result["scenes"][frame["scene"] - 1]
        assert scene["start"] <= frame["time"] < scene["end"]
    sheet = client.get(f"{url}/{media['id']}/sheets/1").content
    image = cv2.imdecode(np.frombuffer(sheet, np.uint8), cv2.IMREAD_COLOR)
    assert image.shape[1] == 1536
    assert image[150, 192, 2] > 200 and image[150, 192, 0] < 50  # the first cell is the red scene
    assert client.get(f"{url}/{media['id']}/sheets/2").status_code == 404


@pytest.mark.parametrize("name", ["static", "pan right", "pan left", "tilt down", "zoom in"])
def test_camera_movement(client, url, footage, name):
    _, result = analysed(client, url, footage / f"{name}.mp4")
    assert [([c["motion"] for c in s["camera"]], s["issues"]) for s in result["scenes"]] == [([name], [])]
    assert result["warning"] is None


@pytest.mark.parametrize("name", ["shaky", "dark", "blurry"])
def test_quality_hints(client, url, footage, name):
    _, result = analysed(client, url, footage / f"{name}.mp4")
    assert len(result["scenes"]) == 1
    assert name in result["scenes"][0]["issues"]
    if name == "blurry":  # too little detail to judge the camera
        assert result["scenes"][0]["camera"][0]["motion"] == "unknown"
        assert result["scenes"][0]["issues"] == ["blurry"]


def test_flash_is_not_a_cut(client, url, footage):
    _, result = analysed(client, url, footage / "flash.mp4")
    assert len(result["scenes"]) == 1


def test_camera_move_late_in_a_long_take(client, url, footage):
    _, result = analysed(client, url, footage / "late pan.mp4")
    camera = result["scenes"][0]["camera"]
    assert [c["motion"] for c in camera] == ["static", "pan right"]
    assert camera[1]["start"] == pytest.approx(8, abs=0.1)


def test_damaged_video_carries_a_warning(client, url, footage):
    _, result = analysed(client, url, footage / "damaged.mkv")
    assert "of 10.0 seconds" in result["warning"]


def test_failed_save_does_not_stop_the_next_video(client, url, footage, monkeypatch):
    real, broken = analysis._run_job, []

    def full_disk(media_id):
        if not broken:
            broken.append(media_id)
            raise sqlite3.OperationalError("database or disk is full")
        real(media_id)

    monkeypatch.setattr(analysis, "_run_job", full_disk)
    first = send(client, url, footage / "static.mp4")
    send(client, url, footage / "static.mp4")
    wait(client, url, "done")
    assert client.get(url).json()[0]["analysis"] == "failed"
    client.post(f"{url}/{first['id']}/analysis")
    deadline = time.monotonic() + 20
    while client.get(url).json()[0]["analysis"] != "done":
        assert time.monotonic() < deadline
        time.sleep(0.05)


def test_old_results_are_measured_again(client, url, footage, monkeypatch):
    analysed(client, url, footage / "static.mp4")
    analysis.stop()
    monkeypatch.setattr(analysis, "VERSION", analysis.VERSION + 1)
    analysis.start()
    assert client.get(url).json()[0]["analysis"] != "done"
    wait(client, url, "done")


@pytest.mark.parametrize("target", ["file", "project"])
def test_removing_a_video_while_it_is_analysed(client, url, footage, tmp_path, target):
    media = send(client, url, footage / "long.mp4")
    wait(client, url, "running")
    path = f"{url}/{media['id']}" if target == "file" else url.removesuffix("/media")
    assert client.delete(path).status_code == 204
    assert client.get(url).json() == []
    assert len(list((tmp_path / "trash").iterdir())) == 1


def test_unfinished_analysis_resumes_after_restart(client, url, footage):
    media = send(client, url, footage / "long.mp4")
    wait(client, url, "running")
    analysis.stop()
    assert client.get(url).json()[0]["analysis"] == "waiting"
    analysis.start()
    assert wait(client, url, "done")["id"] == media["id"]


def test_failure_is_reported_and_can_be_retried(client, url, footage, monkeypatch):
    def broken(_):
        raise ffmpeg.UnreadableMedia("Broken")

    with monkeypatch.context() as patch:
        patch.setattr(analysis, "analyse", broken)
        media = send(client, url, footage / "static.mp4")
        assert wait(client, url, "failed")["analysis_error"] == "Broken"
    assert client.get(f"{url}/{media['id']}/analysis").status_code == 404
    assert client.post(f"{url}/{media['id']}/analysis").status_code == 202
    wait(client, url, "done")


def test_frame_budget():
    assert len(analysis._pick_frames([(0, 3600)])) == analysis.MAX_FRAMES
    assert len(analysis._pick_frames([(i, i + 1) for i in range(200)])) == analysis.MAX_FRAMES
    assert analysis._pick_frames([(0, 1), (1, 9)]) == [(0, 0.5), (1, pytest.approx(7 / 3)), (1, 5), (1, pytest.approx(23 / 3))]
