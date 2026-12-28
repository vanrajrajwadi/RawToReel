import subprocess

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app import config, ffmpeg
from app.main import app

FFMPEG = ffmpeg.find("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="FFmpeg is not installed")


@pytest.fixture(scope="session")
def samples(tmp_path_factory):
    """Real, tiny media files made with FFmpeg."""
    folder = tmp_path_factory.mktemp("samples")
    picture = ["-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=2"]
    tone = ["-f", "lavfi", "-i", "sine=frequency=440:duration=2"]

    def make(name, *args):
        subprocess.run([FFMPEG, "-v", "error", "-y", *args, str(folder / name)], check=True)

    make("clip.mp4", *picture, *tone, "-pix_fmt", "yuv420p", "-shortest")
    make("silent.mp4", *picture, "-pix_fmt", "yuv420p")
    make("sideways.mp4", "-display_rotation", "90", "-i", str(folder / "silent.mp4"), "-c", "copy")
    make("narrow.mp4", *picture, "-vf", "scale=240:180,setsar=4/3", "-pix_fmt", "yuv420p")
    make("song.mp3", *tone)
    for name in ("photo.jpg", "photo.png", "photo.webp"):
        make(name, *picture, "-frames:v", "1")
    # A phone photo: stored sideways, with an EXIF note saying to rotate it.
    jpeg = (folder / "photo.jpg").read_bytes()
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"
    (folder / "phone.jpg").write_bytes(
        jpeg[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + jpeg[2:]
    )
    (folder / "cover.jpg").write_bytes(jpeg)
    make("cover.mp3", *tone, "-i", str(folder / "cover.jpg"), "-map", "0", "-map", "1",
         "-disposition:v", "attached_pic")
    return folder


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE", tmp_path)
    with TestClient(app, base_url="http://localhost") as client:
        yield client


@pytest.fixture
def url(client):
    project = client.post("/api/projects", json={"name": "Test"}).json()
    return f"/api/projects/{project['id']}/media"


def send(client, url, path, kind, name=None):
    return client.post(
        url, params={"kind": kind}, content=path.read_bytes(), headers={"X-Filename": name or path.name}
    )


def leftovers(tmp_path):
    return [p for p in (tmp_path / "projects").rglob("*") if p.is_file()]


def test_video_is_kept_exactly_and_measured(client, url, samples, tmp_path):
    response = send(client, url, samples / "clip.mp4", "video", "My%20clip%20%E2%9C%93.MP4")
    assert response.status_code == 201, response.text
    media = response.json()
    assert media["name"] == "My clip ✓.MP4"
    assert (media["width"], media["height"], media["fps"], media["codec"]) == (320, 180, 30, "h264")
    assert media["duration"] == pytest.approx(2, abs=0.1)
    assert media["has_audio"] is True
    assert [m["id"] for m in client.get(url).json()] == [media["id"]]

    source = (samples / "clip.mp4").read_bytes()
    file = client.get(f"{url}/{media['id']}/file")
    assert file.content == source
    assert file.headers["content-type"] == "video/mp4"
    part = client.get(f"{url}/{media['id']}/file", headers={"Range": "bytes=10-19"})
    assert (part.status_code, part.content) == (206, source[10:20])
    assert client.get(f"{url}/{media['id']}/thumbnail").content.startswith(b"\xff\xd8")


@pytest.mark.parametrize("name", ["photo.jpg", "photo.png", "photo.webp"])
def test_photo_formats(client, url, samples, name):
    media = send(client, url, samples / name, "photo").json()
    assert (media["width"], media["height"], media["duration"], media["fps"]) == (320, 180, None, None)


@pytest.mark.parametrize("name,kind", [("sideways.mp4", "video"), ("phone.jpg", "photo")])
def test_rotated_media_reports_its_upright_size(client, url, samples, name, kind):
    media = send(client, url, samples / name, kind).json()
    assert (media["width"], media["height"]) == (180, 320)


def test_stretched_video_reports_its_shown_size(client, url, samples):
    media = send(client, url, samples / "narrow.mp4", "video").json()
    assert (media["width"], media["height"]) == (320, 180)
    thumbnail = client.get(f"{url}/{media['id']}/thumbnail").content
    assert cv2.imdecode(np.frombuffer(thumbnail, np.uint8), cv2.IMREAD_COLOR).shape[:2] == (360, 640)


def test_adding_and_removing_files_marks_the_project_edited(client, url, samples):
    project = url.removesuffix("/media")
    dates = [client.get(project).json()["updated_at"]]
    media = send(client, url, samples / "photo.jpg", "photo").json()
    dates.append(client.get(project).json()["updated_at"])
    client.delete(f"{url}/{media['id']}")
    dates.append(client.get(project).json()["updated_at"])
    assert len(set(dates)) == 3 and dates == sorted(dates)


@pytest.mark.parametrize("name", ["song.mp3", "cover.mp3"])
def test_music(client, url, samples, name):
    response = send(client, url, samples / name, "music")
    assert response.status_code == 201, response.text
    assert response.json()["width"] is None
    assert client.get(f"{url}/{response.json()['id']}/thumbnail").status_code == 200


@pytest.mark.parametrize(
    "source,kind,name,status",
    [
        ("clip.mp4", "video", "clip.exe", 415),
        ("clip.mp4", "photo", "clip.mp4", 415),
        ("photo.jpg", "photo", "IMG_1.HEIC", 415),
        ("silent.mp4", "music", "silent.m4a", 422),
        ("song.mp3", "video", "song.mp4", 422),
    ],
)
def test_wrong_files_are_refused_and_cleaned_up(client, url, samples, tmp_path, source, kind, name, status):
    assert send(client, url, samples / source, kind, name).status_code == status
    assert client.get(url).json() == []
    assert leftovers(tmp_path) == []


@pytest.mark.parametrize("kind,name", [("video", "a.mp4"), ("photo", "a.jpg"), ("music", "a.mp3")])
@pytest.mark.parametrize("content", [b"", b"not media at all" * 50, b"#EXTM3U\n#EXTINF:1,\nfile:///C:/x.mp4\n"])
def test_non_media_content_is_refused(client, url, tmp_path, kind, name, content):
    response = client.post(url, params={"kind": kind}, content=content, headers={"X-Filename": name})
    assert response.status_code == 422, response.text
    assert leftovers(tmp_path) == []


def test_filename_cannot_leave_the_project_folder(client, url, samples, tmp_path):
    media = send(client, url, samples / "photo.jpg", "photo", "..%2F..%5C..%2Fevil.jpg").json()
    assert media["name"] == "evil.jpg"
    assert all(media["id"] in p.name for p in leftovers(tmp_path))


def test_only_one_reference(client, url, samples):
    first = send(client, url, samples / "clip.mp4", "reference")
    assert first.status_code == 201
    assert send(client, url, samples / "clip.mp4", "reference").status_code == 409
    client.delete(f"{url}/{first.json()['id']}")
    assert send(client, url, samples / "clip.mp4", "reference").status_code == 201


def test_remove_moves_the_original_to_trash(client, url, samples, tmp_path):
    media = send(client, url, samples / "photo.jpg", "photo").json()
    assert client.delete(f"{url}/{media['id']}").status_code == 204
    assert client.get(url).json() == []
    assert client.get(f"{url}/{media['id']}/file").status_code == 404
    assert leftovers(tmp_path) == []
    assert [p.read_bytes() for p in (tmp_path / "trash").iterdir()] == [(samples / "photo.jpg").read_bytes()]


def test_media_belongs_to_its_project(client, url, samples):
    media = send(client, url, samples / "photo.jpg", "photo").json()
    other = client.post("/api/projects", json={"name": "Other"}).json()["id"]
    assert client.get(f"/api/projects/{other}/media/{media['id']}/file").status_code == 404
    assert client.delete(f"/api/projects/{other}/media/{media['id']}").status_code == 404
    client.delete(url.removesuffix("/media"))
    assert client.get(url).json() == []


def test_upload_limits(client, url, samples, monkeypatch):
    assert send(client, "/api/projects/nope/media", samples / "photo.jpg", "photo").status_code == 404
    monkeypatch.setattr("app.media.DISK_RESERVE", 10**18)
    assert send(client, url, samples / "photo.jpg", "photo").status_code == 507
    monkeypatch.setattr(ffmpeg, "find", lambda _: None)
    assert send(client, url, samples / "photo.jpg", "photo").status_code == 503


def test_interrupted_uploads_are_cleared_at_startup(client, url, tmp_path):
    folder = next((tmp_path / "projects").iterdir()) / "originals"
    (folder / "abc.part.mp4").write_bytes(b"x")
    (folder / "keep.mp4").write_bytes(b"x")
    with TestClient(app, base_url="http://localhost"):
        assert [p.name for p in folder.iterdir()] == ["keep.mp4"]
