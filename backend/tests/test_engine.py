"""Renders real videos and measures the result."""

import subprocess
import threading

import cv2
import numpy as np
import pytest

from app import engine, ffmpeg, mix
from app.timeline import Timeline

FFMPEG = ffmpeg.find("ffmpeg")
pytestmark = pytest.mark.skipif(FFMPEG is None, reason="FFmpeg is not installed")
FPS = 30


@pytest.fixture(scope="module")
def originals(tmp_path_factory):
    folder = tmp_path_factory.mktemp("originals")

    def make(name, *args):
        subprocess.run([FFMPEG, "-v", "error", "-y", *args, str(folder / name)], check=True)

    # Brightness counts the time: 20 more every second.
    count = "nullsrc=s=640x360:r=30:d=6,format=gray,geq=lum='40+20*T',format=yuv420p"
    make("count.mp4", "-f", "lavfi", "-i", count, "-f", "lavfi", "-i", "sine=1000:d=6", "-crf", "5", "-shortest")
    make("red.mp4", "-f", "lavfi", "-i", "color=red:s=360x640:r=25:d=3", "-pix_fmt", "yuv420p")
    make("half.png", "-f", "lavfi", "-i", "color=black:s=800x450,drawbox=400:0:400:450:white:fill", "-frames:v", "1")
    make("song.wav", "-f", "lavfi", "-i", "sine=200:d=20")
    return folder


MEDIA = {
    "count": {"kind": "video", "name": "count", "ext": ".mp4", "width": 640, "height": 360, "has_audio": 1},
    "red": {"kind": "video", "name": "red", "ext": ".mp4", "width": 360, "height": 640, "has_audio": 0},
    "half": {"kind": "photo", "name": "half", "ext": ".png", "width": 800, "height": 450, "has_audio": 0},
    "song": {"kind": "music", "name": "song", "ext": ".wav", "has_audio": 1},
}


def shot(start, end, **more):
    return {"media_id": "count", "source_start": start, "source_end": end, **more}


def render(originals, tmp_path, clips, aspect="16:9", cache=None, cancelled=None, report=lambda _: None, **rest):
    job = engine.Job(
        Timeline.model_validate({"clips": clips, **rest}), MEDIA, originals, tmp_path / "work", cache, aspect, "preview", FPS,
        tmp_path / "out.mp4", report, cancelled or threading.Event(),
    )
    job.render()
    capture, frames = cv2.VideoCapture(str(tmp_path / "out.mp4")), []
    while (read := capture.read())[0]:
        frames.append(cv2.resize(read[1], None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA))
    capture.release()
    return np.stack(frames)


def sound(path):
    data = ffmpeg.run_bytes(["-i", str(path), "-ac", "1", "-ar", "8000", "-f", "f32le", "-"], 60)
    return np.frombuffer(data, np.float32)


def test_cuts_and_dissolves_land_on_exact_frames(originals, tmp_path):
    seen = []
    frames = render(originals, tmp_path, [
        shot(0, 1), shot(3, 4), {"media_id": "red", "source_end": 1.0, "transition": {"type": "dissolve", "duration": 0.5}},
    ], report=seen.append)
    assert frames.shape == (75, 135, 240, 3)
    light = frames.mean(axis=(1, 2))
    assert light[29, 0] < 70 and light[30, 0] > 95  # the hard cut
    blue, red = light[:, 0], light[:, 2]
    assert blue[44] > 95 and abs(blue[59]) < 25  # one second of clip two, then the blend
    assert 30 < blue[52] < 90 and red[74] > 200
    assert seen == sorted(seen) and seen[-1] > 0.9


def test_speed_and_ramps(originals, tmp_path):
    slow = render(originals, tmp_path, [shot(0, 1, speed=0.5)]).mean(axis=(1, 2, 3))
    assert len(slow) == 60 and slow[45] - slow[15] == pytest.approx(10, abs=2.5)
    ramp = render(originals, tmp_path, [shot(0, 3, speed=2, speed_to=0.5)]).mean(axis=(1, 2, 3))
    assert len(ramp) == round(3 * np.log(4) / 1.5 * FPS)
    # It starts fast and ends slow.
    assert (ramp[20] - ramp[0]) > 2 * (ramp[-1] - ramp[-21])


def test_photo_zoom_moves_to_the_focus(originals, tmp_path):
    frames = render(originals, tmp_path, [
        {"media_id": "half", "duration": 1, "zoom_from": 1, "zoom_to": 2, "focus_to": {"x": 0.9, "y": 0.5}},
    ])
    white = (frames.mean(axis=3) > 128).mean(axis=(1, 2))
    assert len(frames) == 30 and white[0] == pytest.approx(0.5, abs=0.04) and white[-1] > 0.95
    assert (np.diff(white) > -0.01).all()  # smooth, never jumping back


@pytest.mark.parametrize("start", [1.15, 1.3, 1.37, 2])
def test_zooming_out_to_the_whole_picture(originals, tmp_path, start):
    frames = render(originals, tmp_path, [
        {"media_id": "half", "duration": 1, "zoom_from": start, "zoom_to": 1, "focus_from": {"x": 0.62, "y": 0.9}},
    ])
    assert (frames[-1].mean(axis=2) > 128).mean() == pytest.approx(0.5, abs=0.04)


def test_portrait_fill_blur_fit_and_stabilize(originals, tmp_path):
    frames = render(originals, tmp_path, [
        {"media_id": "red", "source_end": 0.5, "fit": "fit"}, {"media_id": "red", "source_end": 0.5, "fit": "blur"},
        {"media_id": "red", "source_end": 0.5}, shot(1, 1.5, stabilize=True),
    ])
    side = frames[:, 40:90, 5:25, 2].mean(axis=(1, 2))
    assert side[5] < 5 and 60 < side[20] and side[35] > 200  # bars, blurred red, filled
    assert len(frames) == 60 and frames[50].mean() > 50


def test_look_text_bars_and_fades(originals, tmp_path):
    plain = render(originals, tmp_path, [shot(1, 3)])
    styled = render(
        originals, tmp_path, [shot(1, 3)], look={"warmth": 1, "black_bars": True}, fade_out=0.5,
        texts=[{"content": "HELLO", "start": 0, "end": 1, "size": "huge", "animation": "none"}],
        subtitles=[{"text": "below", "start": 1, "end": 1.5}],
    )
    assert styled[10, :5].max() < 10 and plain[10, :5].min() > 30
    middle = np.s_[60:75, 60:180]
    assert styled[10][middle].max() > 220 > 120 > styled[40][middle].max()
    colour = styled[40, 50, 20].astype(int)
    assert colour[2] > colour[0] + 15  # warmer: more red than blue
    assert styled[-1].mean() < 8


def test_sound_is_placed_ducked_and_faded(originals, tmp_path):
    render(originals, tmp_path, [
        {"media_id": "red", "source_end": 2}, shot(0, 2, volume=1), {"media_id": "red", "source_end": 2},
    ], music={"media_id": "song", "volume": 0.8, "duck": 1, "fade_out": 1})
    samples = sound(tmp_path / "out.mp4")

    def level(start, end, hertz):
        part = samples[int(start * 8000):int(end * 8000)]
        return np.abs(np.fft.rfft(part * np.hanning(len(part)))[round(hertz * len(part) / 8000)]) / len(part)

    assert abs(len(samples) / 8000 - 6) < 0.05
    assert level(2.5, 3.5, 1000) > 20 * level(0.5, 1.2, 1000)  # the clip is heard only in its place
    assert level(0.2, 1.2, 200) > 5 * level(2.7, 3.7, 200)  # the music makes room for it
    assert level(4.6, 4.9, 200) > 3 * level(5.8, 6.0, 200)
    assert mix.mix(Timeline.model_validate({"clips": [shot(0, 1)]}), {}, set(), FPS, tmp_path, lambda: None) is None


def test_finished_clips_are_reused_and_cancel_stops(originals, tmp_path):
    cache = tmp_path / "cache"
    render(originals, tmp_path, [shot(0, 1), shot(2, 3)], cache=cache)
    first = {p.name: p.stat().st_size for p in cache.iterdir()}
    render(originals, tmp_path, [shot(2, 3), shot(0, 1), shot(4, 5)], cache=cache)
    assert len(first) == 2 and len(list(cache.iterdir())) == 3
    stop = threading.Event()
    stop.set()
    with pytest.raises(engine.Cancelled):
        render(originals, tmp_path, [shot(0, 3)], cancelled=stop)


def test_awkward_files_from_real_phones(tmp_path):
    """Rotated video, a sideways photo, HDR and transparency. Their left half must stay red and upright."""
    def make(name, *args):
        subprocess.run([FFMPEG, "-v", "error", "-y", *args, str(tmp_path / name)], check=True)

    # Upright, the picture is 360x640 with red on top.
    upright = "color=blue:s=360x640:r=30:d=1,drawbox=0:0:360:320:red:fill"
    make("plain.mp4", "-f", "lavfi", "-i", upright + ",transpose=1", "-pix_fmt", "yuv420p")
    make("turned.mp4", "-display_rotation", "90", "-i", str(tmp_path / "plain.mp4"), "-c", "copy")
    make("flat.jpg", "-f", "lavfi", "-i", upright + ",transpose=2", "-frames:v", "1", "-pix_fmt", "yuvj420p")
    jpeg = (tmp_path / "flat.jpg").read_bytes()
    exif = b"Exif\0\0MM\0*\0\0\0\x08\0\x01\x01\x12\0\x03\0\0\0\x01\0\x06\0\0\0\0\0\0"
    (tmp_path / "phone.jpg").write_bytes(jpeg[:2] + b"\xff\xe1" + (len(exif) + 2).to_bytes(2, "big") + exif + jpeg[2:])
    make("clear.png", "-f", "lavfi", "-i", upright + ",format=rgba", "-frames:v", "1")
    make("hdr.mp4", "-f", "lavfi", "-i", upright, "-vf", "scale=out_color_matrix=bt2020,format=yuv420p10le,"
         "setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc", "-c:v", "libx264")
    media = {}
    for name in ("turned.mp4", "phone.jpg", "clear.png", "hdr.mp4"):
        kind = "video" if name.endswith("mp4") else "photo"
        info = ffmpeg.inspect(tmp_path / name, kind, tmp_path / "thumb.jpg")
        assert (info.width, info.height) == (360, 640), name
        media[name[:-4]] = {"kind": kind, "name": name, "ext": name[-4:], "width": 360, "height": 640, "has_audio": 0}
    assert ffmpeg.tone_filter(tmp_path / "hdr.mp4") and not ffmpeg.tone_filter(tmp_path / "plain.mp4")
    timeline = Timeline.model_validate({"clips": [
        {"media_id": i, **({"source_end": 0.5} if m["kind"] == "video" else {"duration": 0.5})} for i, m in media.items()
    ]})
    engine.Job(timeline, media, tmp_path, tmp_path / "work", None, "9:16", "preview", FPS, tmp_path / "out.mp4",
               lambda _: None, threading.Event()).render()
    capture = cv2.VideoCapture(str(tmp_path / "out.mp4"))
    frames = [capture.read()[1] for _ in range(60)]
    capture.release()
    for index, name in enumerate(media):
        top, bottom = (frames[index * 15 + 7][y, 270].astype(int) for y in (200, 760))
        assert top[2] > top[0] + 80 and bottom[0] > bottom[2] + 80, name


def test_smooth_slow_motion_in_an_export(originals, tmp_path):
    engine.Job(Timeline.model_validate({"clips": [shot(0, 0.5, speed=0.4, smooth=True)]}), MEDIA, originals, tmp_path / "work", None,
               "16:9", "1080p", FPS, tmp_path / "out.mp4", lambda _: None, threading.Event()).render()
    streams = ffmpeg._probe(tmp_path / "out.mp4")["streams"]
    assert [s["nb_frames"] for s in streams] == ["38"]
