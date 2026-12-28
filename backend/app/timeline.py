"""The editing timeline Claude writes: its format, and the checks it must pass before anything is rendered."""

import math
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

MAX_LENGTH = 3600
Seconds = Annotated[float, Field(ge=0, le=36000)]
Share = Annotated[float, Field(ge=0, le=1)]
Adjust = Annotated[float, Field(ge=-1, le=1)]
Speed = Annotated[float, Field(ge=0.25, le=4)]
Zoom = Annotated[float, Field(ge=1, le=3)]
Line = Annotated[str, Field(min_length=1, max_length=300)]

# Name in the timeline -> FFmpeg xfade transition.
TRANSITIONS = {
    "dissolve": "fade", "fade_black": "fadeblack", "fade_white": "fadewhite",
    "wipe_left": "wipeleft", "wipe_right": "wiperight", "wipe_up": "wipeup", "wipe_down": "wipedown",
    "slide_left": "slideleft", "slide_right": "slideright", "slide_up": "slideup", "slide_down": "slidedown",
    "smooth_left": "smoothleft", "smooth_right": "smoothright",
    "zoom": "zoomin", "circle": "circleopen", "blur": "hblur",
}


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Transition(Model):
    type: Literal[tuple(TRANSITIONS)]
    duration: float = Field(0.5, ge=0.1, le=3, description="Seconds both clips overlap. This shortens the video.")


class Point(Model):
    x: Share = 0.5
    y: Share = 0.5


class Clip(Model):
    """One shot. Clips play in list order."""

    media_id: str
    source_start: Seconds = Field(0, description="Videos: where the shot starts in the source file, in seconds.")
    source_end: Seconds | None = Field(None, description="Videos (required): where the shot ends in the source file.")
    duration: float | None = Field(None, ge=0.2, le=60, description="Photos (required): seconds on screen.")
    speed: Speed = Field(1, description="0.5 is half speed (slow motion), 2 is double speed.")
    speed_to: Speed | None = Field(None, description="Ramp: change steadily from `speed` to this speed.")
    smooth: bool = Field(False, description="Invent in-between frames for slow motion. Exports only, and slow.")
    zoom_from: Zoom = 1
    zoom_to: Zoom = Field(1, description="Differs from zoom_from for a moving zoom. 1.0 to 1.12 is subtle.")
    focus_from: Point = Field(Point(), description="What the frame centres on. 0,0 is top left.")
    focus_to: Point | None = Field(None, description="Set for a pan. Default: same as focus_from.")
    fit: Literal["fill", "blur", "fit"] = Field(
        "fill", description="When shapes differ: fill crops around the focus, blur adds a blurred background, fit adds bars."
    )
    stabilize: bool = Field(False, description="Videos: reduce camera shake. Crops slightly.")
    volume: float = Field(0, ge=0, le=2, description="The clip's own sound. 0 is silent, 1 is as recorded.")
    brightness: Adjust = 0
    contrast: Adjust = 0
    saturation: Adjust = 0
    warmth: Adjust = 0
    transition: Transition | None = Field(None, description="How this clip replaces the one before. None is a cut.")

    def seconds(self) -> float:
        """Time on screen."""
        if self.duration is not None:
            return self.duration
        length, a, b = (self.source_end or 0) - self.source_start, self.speed, self.speed_to or self.speed
        return length / a if abs(a - b) < 1e-3 else length * math.log(b / a) / (b - a)


class Look(Model):
    """Colour grade for the whole video. 0 leaves a setting alone."""

    brightness: Adjust = 0
    contrast: Adjust = 0
    saturation: Adjust = 0
    warmth: Adjust = 0
    teal_orange: Share = Field(0, description="Cool shadows with warm highlights.")
    fade: Share = Field(0, description="Lifted blacks, like faded film.")
    vignette: Share = 0
    grain: Share = 0
    black_bars: bool = Field(False, description="Widescreen 2.39:1 bars. Landscape videos only.")


class Text(Model):
    content: Line
    start: Seconds
    end: Seconds
    position: Literal[
        "top_left", "top", "top_right", "left", "center", "right", "bottom_left", "bottom", "bottom_right"
    ] = "center"
    size: Literal["small", "medium", "large", "huge"] = "large"
    font: Literal["sans", "condensed", "serif", "script", "mono"] = "sans"
    bold: bool = True
    color: str = Field("#ffffff", pattern="^#[0-9a-fA-F]{6}$")
    animation: Literal["none", "fade", "rise", "pop", "track"] = "fade"


class Subtitle(Model):
    start: Seconds
    end: Seconds
    text: Line


class Music(Model):
    media_id: str
    start: Seconds = Field(0, description="Where in the track to begin.")
    volume: float = Field(0.8, ge=0, le=1.5)
    fade_in: float = Field(0, ge=0, le=20)
    fade_out: float = Field(2, ge=0, le=20)
    duck: Share = Field(0.6, description="How far the music drops while a clip's own sound is heard.")


class Timeline(Model):
    clips: list[Clip] = Field(min_length=1, max_length=400)
    look: Look = Look()
    texts: list[Text] = Field([], max_length=100)
    subtitles: list[Subtitle] = Field([], max_length=1000)
    music: Music | None = None
    fade_in: float = Field(0, ge=0, le=5, description="Seconds to fade picture and sound in from black.")
    fade_out: float = Field(0, ge=0, le=10, description="Seconds to fade picture and sound out to black.")


def layout(timeline: Timeline, fps: int) -> list[tuple[int, int, int]]:
    """(first frame, frames, frames shared with the clip before) for every clip."""
    placed, end = [], 0
    for clip in timeline.clips:
        frames = max(1, round(clip.seconds() * fps))
        overlap = max(1, round(clip.transition.duration * fps)) if clip.transition else 0
        placed.append((end - overlap, frames, overlap))
        end += frames - overlap
    return placed


def check(timeline: Timeline, media: dict[str, dict], project: dict, beats: list[float]) -> dict:
    """`media` maps ids to rows. Returns {errors, warnings, duration, clips}. Render only when errors is empty."""
    errors: list[str] = []
    warnings: list[str] = []
    fps = project["fps"]
    used: dict[str, list[tuple[float, float, int]]] = {}

    for number, clip in enumerate(timeline.clips, 1):
        name, item = f"Clip {number}", media.get(clip.media_id)
        if item is None:
            errors.append(f"{name}: there is no file with the id {clip.media_id} in this project.")
            continue
        if item["kind"] not in ("video", "photo"):
            errors.append(f"{name}: {item['name']} is {item['kind']}. Clips must be raw videos or photos.")
            continue
        if item["kind"] == "photo":
            if clip.duration is None:
                errors.append(f"{name}: a photo needs a duration.")
            if clip.source_end is not None or clip.source_start or clip.speed != 1 or clip.speed_to or clip.stabilize or clip.volume:
                errors.append(f"{name}: photos cannot use source times, speed, stabilize or volume.")
            continue
        if clip.duration is not None:
            errors.append(f"{name}: videos use source_start and source_end. duration is only for photos.")
            continue
        if clip.source_end is None:
            errors.append(f"{name}: source_end is missing.")
            continue
        if clip.source_end > item["duration"] + 0.1:
            errors.append(f"{name}: source_end is {clip.source_end:g} but {item['name']} ends at {item['duration']:.2f}.")
        if clip.source_end - clip.source_start <= 0 or clip.seconds() < 0.2:
            errors.append(f"{name}: it must last at least 0.2 seconds on screen.")
            continue
        slowest = min(clip.speed, clip.speed_to or clip.speed)
        if not clip.smooth and item["fps"] and item["fps"] * slowest < min(fps, 24) * 0.75:
            warnings.append(f"{name}: at this speed {item['name']} only has {item['fps'] * slowest:.0f} new pictures a second, "
                            "so motion will look choppy. Use a higher speed, or smooth.")
        if clip.volume and not item["has_audio"]:
            warnings.append(f"{name}: {item['name']} has no sound, so volume does nothing.")
        for start, end, other in used.get(clip.media_id, []):
            if min(end, clip.source_end) - max(start, clip.source_start) > 0.5:
                warnings.append(f"{name} repeats footage already shown in clip {other}.")
                break
        used.setdefault(clip.media_id, []).append((clip.source_start, clip.source_end, number))
    if errors:
        return {"errors": errors, "warnings": warnings}

    placed = layout(timeline, fps)
    if placed[0][2]:
        errors.append("Clip 1 cannot have a transition, because nothing comes before it. Use fade_in.")
    for i, (_, frames, overlap) in enumerate(placed):
        after = placed[i + 1][2] if i + 1 < len(placed) else 0
        if overlap + after > frames:
            errors.append(f"Clip {i + 1}: its transitions last {(overlap + after) / fps:.2f} s but the clip only lasts {frames / fps:.2f} s.")
    total = (placed[-1][0] + placed[-1][1]) / fps
    if not 1 <= total <= MAX_LENGTH:
        errors.append(f"The video would last {total:.1f} s. It must be between 1 second and 1 hour.")
    if timeline.fade_in + timeline.fade_out > total:
        errors.append("fade_in and fade_out together are longer than the video.")
    for label, items in (("Text", timeline.texts), ("Subtitle", timeline.subtitles)):
        for number, item in enumerate(items, 1):
            if item.end <= item.start:
                errors.append(f"{label} {number}: end must be after start.")
            elif item.start >= total:
                errors.append(f"{label} {number}: it starts at {item.start:g} s, after the video ends at {total:.2f} s.")
    for i, (a, b) in enumerate(zip(timeline.subtitles, timeline.subtitles[1:]), 1):
        if b.start < a.end - 0.01:
            warnings.append(f"Subtitles {i} and {i + 1} overlap.")

    if timeline.music:
        track = media.get(timeline.music.media_id)
        if track is None or track["kind"] != "music":
            errors.append("music.media_id is not a music file in this project.")
        elif timeline.music.start >= track["duration"]:
            errors.append(f"music.start is after the end of {track['name']} ({track['duration']:.1f} s).")
        elif track["duration"] - timeline.music.start < total - 0.5:
            warnings.append(f"The music stops after {track['duration'] - timeline.music.start:.1f} s, before the video ends.")
    elif any(m["kind"] == "music" for m in media.values()):
        warnings.append("This project has music, but the timeline does not use it.")
    if not timeline.music and not any(c.volume for c in timeline.clips):
        warnings.append("The video has no sound.")
    if timeline.look.black_bars and project["aspect_ratio"] != "16:9":
        warnings.append("black_bars only works in 16:9, so it is ignored.")
    target = project["target_duration"]
    if target and abs(total - target) > max(1, target * 0.1):
        warnings.append(f"The video lasts {total:.1f} s, but the brief asks for {target} s.")

    offset = timeline.music.start if timeline.music else 0
    heard = [b - offset for b in beats if 0 <= b - offset <= total] if timeline.music else []
    clips = []
    for clip, (first, frames, overlap) in zip(timeline.clips, placed):
        change = (first + overlap / 2) / fps
        clips.append({
            "name": media[clip.media_id]["name"], "kind": media[clip.media_id]["kind"], "media_id": clip.media_id,
            "start": round(first / fps, 3), "end": round((first + frames) / fps, 3),
            # How far the change to this clip is from the closest beat. Negative is early.
            "beat_offset": round(change - min(heard, key=lambda b: abs(b - change)), 3) if heard and first > 0 else None,
        })
    return {"errors": errors, "warnings": warnings, "duration": round(total, 3), "clips": clips}
