import subprocess
import wave

import cv2
import numpy as np
import pytest

from app import music, style
from test_analysis import FFMPEG, client, url, wait  # noqa: F401

pytestmark = pytest.mark.skipif(FFMPEG is None, reason="FFmpeg is not installed")


def clicks(seconds, bpm, start=0.5):
    """A drum-like click track over quiet noise."""
    rng = np.random.default_rng(3)
    sound = rng.normal(0, 60, int(seconds * music.RATE))
    hit = rng.normal(0, 1, 800) * np.exp(-np.arange(800) / 150) * 12000
    for t in np.arange(start, seconds - 0.2, 60 / bpm):
        i = int(t * music.RATE)
        sound[i:i + 800] += hit[:len(sound) - i]
    return sound.clip(-32768, 32767).astype(np.int16)


@pytest.mark.parametrize("bpm", [75, 100, 128, 150])
def test_beats_are_found_on_time(bpm):
    tempo, beats = music.find_beats(clicks(20, bpm))
    assert tempo == pytest.approx(bpm, rel=0.02)
    expected = np.arange(0.5, 19.8, 60 / bpm)
    assert abs(len(beats) - len(expected)) <= 2
    assert max(np.abs(expected - b).min() for b in beats) < 0.04


def test_no_beat_in_noise_silence_or_a_short_sound():
    rng = np.random.default_rng(5)
    assert music.find_beats(rng.normal(0, 3000, 20 * music.RATE).astype(np.int16)) == (None, [])
    assert music.find_beats(np.zeros(20 * music.RATE, np.int16)) == (None, [])
    assert music.find_beats(clicks(2, 120)) == (None, [])


def test_changing_light_and_camera_moves_are_not_dissolves():
    rng = np.random.default_rng(1)
    wide = cv2.GaussianBlur(rng.integers(0, 255, (36, 400), np.uint8), (0, 0), 2)
    wide = cv2.normalize(wide, None, 0, 255, cv2.NORM_MINMAX)
    pan = np.stack([wide[:, i * 4:i * 4 + 64] for i in range(60)])
    assert style.find_blends(pan) == []
    big = cv2.resize(wide, None, fx=10, fy=10, interpolation=cv2.INTER_CUBIC)
    slow = np.stack([cv2.resize(big[:, i:i + 640], (64, 36), interpolation=cv2.INTER_AREA) for i in range(60)])
    assert style.find_blends(slow) == []
    lights = np.stack([(wide[:, :64] * (0.3 + 0.7 * i / 59)).astype(np.uint8) for i in range(60)])
    assert style.find_blends(lights) == []


@pytest.fixture(scope="session")
def reference(tmp_path_factory):
    """Cut at 2.5 s, dissolve at 5 s, dip to black at 8 s, cuts at 10 and 11 s, closing fade. 120 beats per minute."""
    folder = tmp_path_factory.mktemp("reference")
    inputs, shots = [], []
    for i, seconds in enumerate([2.5, 2.9, 3.4, 2.5, 1, 3]):
        noise = np.random.default_rng(i).integers(0, 200, (24, 40, 3), np.uint8)
        noise[..., 2] = np.minimum(noise[..., 2] + 55, 255)  # a warm look
        cv2.imencode(".png", cv2.resize(noise, (800, 480), interpolation=cv2.INTER_CUBIC))[1].tofile(folder / f"{i}.png")
        inputs += ["-loop", "1", "-r", "30", "-t", str(seconds), "-i", str(folder / f"{i}.png")]
        shots.append(f"[{i}]crop=640:360:'20+t*10':60,settb=1/30,setsar=1[s{i}]")
    with wave.open(str(folder / "beat.wav"), "wb") as file:
        file.setnchannels(1), file.setsampwidth(2), file.setframerate(music.RATE)
        file.writeframes(clicks(14, 120).tobytes())
    graph = ";".join([
        *shots,
        "[s1][s2]xfade=fade:duration=0.8:offset=2.1[mid]",
        "[mid]fade=out:st=5.0:d=0.5[mid2]", "[s3]fade=in:st=0:d=0.5[late]", "[s5]fade=out:st=2:d=1[last]",
        "[s0][mid2][late][s4][last]concat=n=5[v]",
    ])
    path = folder / "reference.mp4"
    subprocess.run(
        [FFMPEG, "-v", "error", "-y", *inputs, "-i", str(folder / "beat.wav"), "-filter_complex", graph,
         "-map", "[v]", "-map", "6:a", "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(path)], check=True)
    return path


def test_reference_style(client, url, reference):  # noqa: F811
    media = client.post(url, params={"kind": "reference"}, content=reference.read_bytes(),
                        headers={"X-Filename": "reference.mp4"}).json()
    assert wait(client, url, "done", "failed")["analysis_error"] is None
    result = client.get(f"{url}/{media['id']}/analysis").json()
    measured = result["style"]
    assert [t["kind"] for t in measured["transitions"]] == [
        "cut", "dissolve", "dip to black", "cut", "cut", "fade out to black"]
    times = [t["time"] for t in measured["transitions"]]
    assert times == pytest.approx([2.5, 5, 8, 10.5, 11.5, 14], abs=0.25)
    assert measured["transitions"][1]["duration"] == pytest.approx(0.8, abs=0.3)
    assert len(result["scenes"]) == measured["rhythm"]["shots"] == 6
    assert "warm" in measured["colour"]["summary"]
    assert measured["tempo"] == pytest.approx(120, rel=0.02)
    assert measured["sync"]["on_beat"] >= 0.8 > measured["sync"]["by_chance"]
    last = result["sheets"] + measured["transition_sheets"]
    assert client.get(f"{url}/{media['id']}/sheets/{last}").status_code == 200
    assert client.get(f"{url}/{media['id']}/sheets/{last + 1}").status_code == 404


def test_music_file(client, url, reference):  # noqa: F811
    beat = reference.with_name("beat.wav")
    media = client.post(url, params={"kind": "music"}, content=beat.read_bytes(), headers={"X-Filename": "beat.wav"}).json()
    wait(client, url, "done")
    result = client.get(f"{url}/{media['id']}/analysis").json()
    assert result["tempo"] == pytest.approx(120, rel=0.02)
    assert len(result["energy_db"]) == 14
