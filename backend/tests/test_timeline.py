import pytest
from pydantic import ValidationError

from app.captions import write
from app.timeline import Timeline, check

VIDEO = {"kind": "video", "name": "a.mp4", "duration": 10.0, "fps": 30, "has_audio": 1}
MEDIA = {
    "v": VIDEO, "p": {"kind": "photo", "name": "p.jpg", "duration": None, "fps": None, "has_audio": 0},
    "r": VIDEO | {"kind": "reference", "name": "ref.mp4"}, "m": {"kind": "music", "name": "m.mp3", "duration": 5.0, "has_audio": 1},
}
PROJECT = {"fps": 30, "aspect_ratio": "16:9", "target_duration": None}
SHOT = {"media_id": "v", "source_start": 0, "source_end": 3}


def run(clips, project=PROJECT, beats=(), **rest):
    return check(Timeline.model_validate({"clips": clips, **rest}), MEDIA, project, list(beats))


def test_schedule_counts_overlaps_speed_and_beats():
    report = run([
        SHOT,
        {"media_id": "p", "duration": 2, "transition": {"type": "dissolve", "duration": 1}},
        {"media_id": "v", "source_start": 4, "source_end": 6, "speed": 0.5},
    ], beats=[0.5, 1.5, 2.5, 3.5, 4.4], music={"media_id": "m", "start": 0.5})
    assert report["errors"] == []
    assert [(c["start"], c["end"]) for c in report["clips"]] == [(0, 3), (2, 4), (4, 8)]
    assert report["duration"] == 8
    # The dissolve is centred at 2.5, as close to 2.0 as to 3.0. Beats are heard 0.5 s earlier than their place in the track.
    assert [c["beat_offset"] for c in report["clips"]] == [None, 0.5, 0.1]
    assert any("music stops after 4.5" in w for w in report["warnings"])


@pytest.mark.parametrize(("clips", "rest", "words"), [
    ([{"media_id": "zzz", "duration": 1}], {}, "no file with the id"),
    ([{"media_id": "r", "source_end": 2}], {}, "Clips must be raw videos or photos"),
    ([{"media_id": "m", "source_end": 2}], {}, "Clips must be raw videos or photos"),
    ([{"media_id": "p"}], {}, "needs a duration"),
    ([{"media_id": "p", "duration": 2, "speed": 0.5}], {}, "photos cannot use"),
    ([{"media_id": "v", "duration": 2}], {}, "duration is only for photos"),
    ([{"media_id": "v"}], {}, "source_end is missing"),
    ([{**SHOT, "source_end": 12}], {}, "ends at 10.00"),
    ([{**SHOT, "source_start": 3}], {}, "at least 0.2 seconds"),
    ([{**SHOT, "transition": {"type": "dissolve"}}], {}, "nothing comes before"),
    ([SHOT, {**SHOT, "source_end": 1, "transition": {"type": "blur", "duration": 2}}], {}, "transitions last 2.00 s"),
    ([{**SHOT, "source_end": 0.5}], {}, "between 1 second and 1 hour"),
    ([SHOT], {"texts": [{"content": "x", "start": 2, "end": 1}]}, "end must be after start"),
    ([SHOT], {"subtitles": [{"text": "x", "start": 4, "end": 5}]}, "after the video ends"),
    ([SHOT], {"music": {"media_id": "v"}}, "not a music file"),
    ([SHOT], {"music": {"media_id": "m", "start": 6}}, "after the end"),
    ([SHOT], {"fade_in": 2, "fade_out": 2}, "longer than the video"),
])
def test_mistakes_are_explained(clips, rest, words):
    assert words in " ".join(run(clips, **rest)["errors"])


def test_warnings():
    text = " ".join(run([{**SHOT, "speed": 0.25}, {**SHOT, "source_start": 1}], {**PROJECT, "target_duration": 60})["warnings"])
    for words in ("choppy", "repeats footage already shown in clip 1", "does not use it", "no sound", "asks for 60 s"):
        assert words in text


@pytest.mark.parametrize("bad", [
    {"clips": []}, {"clips": [{**SHOT, "speed": 9}]}, {"clips": [{**SHOT, "zoom": 2}]},
    {"clips": [{**SHOT, "source_start": float("nan")}]}, {"clips": [SHOT], "texts": [{"content": "x", "start": 0, "end": 1, "color": "red"}]},
])
def test_format_is_strict(bad):
    with pytest.raises(ValidationError):
        Timeline.model_validate(bad)


def test_captions_cannot_inject_commands(tmp_path):
    timeline = Timeline.model_validate({"clips": [SHOT], "texts": [
        {"content": "{\\pos(0,0)}a\\Nb\nc", "start": 0, "end": 1.234, "color": "#ff8000"},
        {"content": "नमस्ते", "start": 1, "end": 2, "animation": "track"},
    ]})
    assert write(timeline, tmp_path / "t.ass", 1080, 1920)
    content = (tmp_path / "t.ass").read_text("utf8")
    assert "PlayResX: 1080" in content and "PlayResY: 1920" in content
    first, second = [line for line in content.splitlines() if line.startswith("Dialogue")]
    assert first.endswith("}\\{\\\u2060pos(0,0)\\}a\\\u2060Nb\\Nc")
    assert "0:00:00.00,0:00:01.23" in first and "&H0080ff&" in first
    assert "\\fsp" not in second  # joined scripts are never spread out
