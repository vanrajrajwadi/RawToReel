"""Finds and runs FFmpeg. Files are identified by their content, not their name."""

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from . import config

# Only plain media containers. This keeps out playlist formats, which can point at other files.
FORMATS = (
    "mov,mp4,matroska,webm,avi,mpegts,mp3,wav,aac,flac,ogg,"
    "image2,jpeg_pipe,png_pipe,webp_pipe"
)
INPUT_SAFETY = ["-protocol_whitelist", "file", "-format_whitelist", FORMATS]
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class FFmpegMissing(Exception):
    pass


class UnreadableMedia(Exception):
    """The message is written for the user."""


@dataclass
class MediaInfo:
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    codec: str | None = None
    has_audio: bool = False


def find(name: str) -> str | None:
    bundled = config.ROOT / "tools" / "ffmpeg" / f"{name}.exe"
    return str(bundled) if bundled.is_file() else shutil.which(name)


def _run(name: str, args: list[str], timeout: int) -> bytes:
    path = find(name)
    if path is None:
        raise FFmpegMissing
    try:
        result = subprocess.run(
            [path, "-v", "error", *args],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, creationflags=NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise UnreadableMedia("This file took too long to read. It may be damaged.") from exc
    if result.returncode != 0:
        raise UnreadableMedia("This file cannot be read. It may be damaged or in an unsupported format.")
    return result.stdout


def run_bytes(args: list[str], timeout: int) -> bytes:
    return _run("ffmpeg", args, timeout)


def _number(value) -> float | None:
    """Reads "12.5" or "30000/1001". Returns None for missing, "N/A" and "0/0"."""
    try:
        top, _, bottom = str(value).partition("/")
        number = float(top) / float(bottom or 1)
    except (ValueError, ZeroDivisionError):
        return None
    return number if number > 0 else None


def _probe(path: Path) -> dict:
    return json.loads(
        _run("ffprobe", [*INPUT_SAFETY, "-show_format", "-show_streams", "-of", "json", str(path)], 60)
    )


def tone_filter(path: Path) -> str:
    """Filters that bring HDR video, common on newer phones, into the normal colour range. Empty for other files."""
    streams = _probe(path).get("streams", [])
    if any(s.get("color_transfer") in ("smpte2084", "arib-std-b67") for s in streams):
        return ("zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,tonemap=hable:desat=0,"
                "zscale=t=bt709:m=bt709:r=tv,")
    return ""


def inspect(path: Path, kind: str, thumbnail: Path) -> MediaInfo:
    """Check that the file really is `kind`, measure it, and write its thumbnail."""
    data = _probe(path)
    streams = data.get("streams", [])
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    # Cover art in a music file is stored as a video stream, so it does not count.
    picture = next(
        (s for s in streams
         if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    main = audio if kind == "music" else picture
    if main is None:
        raise UnreadableMedia("There is no sound in this file." if kind == "music" else "There is no picture in this file.")

    info = MediaInfo(codec=main.get("codec_name"), has_audio=audio is not None)
    if kind != "photo":
        info.duration = _number(data.get("format", {}).get("duration")) or _number(main.get("duration"))
        if info.duration is None:
            raise UnreadableMedia("The length of this file cannot be read. Try converting it to MP4 first.")

    thumbnail.parent.mkdir(parents=True, exist_ok=True)
    source = [*INPUT_SAFETY, "-i", str(path)]
    output = ["-frames:v", "1", "-update", "1", "-y", str(thumbnail)]
    if kind == "music":
        wave = "[0:a:0]aformat=channel_layouts=mono,showwavespic=s=640x120:colors=#a3a6ac,format=rgb24[v]"
        _run("ffmpeg", [*source, "-filter_complex", wave, "-map", "[v]", *output], 300)
        return info

    seek = ["-ss", f"{info.duration * 0.1:.3f}"] if info.duration else []
    # Fits inside 640x640. FFmpeg applies the camera's rotation flag first.
    scale = "scale=iw*sar:ih,setsar=1,scale=640:640:force_original_aspect_ratio=decrease:force_divisible_by=2,"
    scale += tone_filter(path) + "format=yuvj420p"
    _run("ffmpeg", [*seek, *source, "-map", f"0:{picture['index']}", "-vf", scale, "-q:v", "4", *output], 120)
    if not thumbnail.is_file():
        raise UnreadableMedia("No picture could be read from this file. It may be damaged.")

    # Some camcorders store a narrow picture that players stretch.
    stretch = _number(picture.get("sample_aspect_ratio", "").replace(":", "/")) or 1
    info.width, info.height = round(picture["width"] * stretch), picture["height"]
    if kind != "photo":
        info.fps = _number(picture.get("avg_frame_rate")) or _number(picture.get("r_frame_rate"))
    # The thumbnail is already upright, so it shows whether the stored size is sideways.
    upright = _probe(thumbnail)["streams"][0]
    if (upright["width"] - upright["height"]) * (info.width - info.height) < 0:
        info.width, info.height = info.height, info.width
    return info
