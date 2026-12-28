"""Turns a checked timeline into a video file with FFmpeg.

Every clip becomes a run of exactly counted raw frames. Those runs, and the blends
between them, are fed into one encoder, which adds the grade, texts and sound.
"""

import hashlib
import math
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from . import captions, ffmpeg, mix
from .timeline import TRANSITIONS, Clip, Look, Timeline, layout

SHAPES = {"16:9": (16, 9), "9:16": (9, 16), "1:1": (1, 1)}
SHORT_SIDE = {"preview": 540, "1080p": 1080, "4k": 2160}
CACHE_LIMIT = 2 * 1024**3
CACHE_VERSION = 1  # raise this when clips are drawn differently


class Cancelled(Exception):
    pass


class RenderFailed(Exception):
    """The message is written for the user."""


def canvas(aspect_ratio: str, quality: str) -> tuple[int, int]:
    w, h = SHAPES[aspect_ratio]
    side = SHORT_SIDE[quality]
    return side * w // min(w, h), side * h // min(w, h)


def _even(value: float) -> int:
    return max(2, round(value / 2) * 2)


def _grade(brightness: float, contrast: float, saturation: float, warmth: float) -> list[str]:
    filters = []
    if brightness or contrast or saturation:
        filters.append(f"eq=brightness={brightness * 0.2:.4f}:contrast={1 + contrast * 0.4:.4f}:saturation={1 + saturation:.4f}")
    if warmth:
        w = warmth * 0.12
        filters.append(f"colorbalance=rs={w / 2:.4f}:bs={-w / 2:.4f}:rm={w:.4f}:bm={-w:.4f}:rh={w / 2:.4f}:bh={-w / 2:.4f}")
    return filters


def _look(look: Look, width: int, height: int) -> list[str]:
    filters = _grade(look.brightness, look.contrast, look.saturation, look.warmth)
    if look.teal_orange:
        t = look.teal_orange * 0.16
        filters.append(f"colorbalance=rs={-t:.4f}:gs={t / 4:.4f}:bs={t:.4f}:rh={t:.4f}:bh={-t:.4f}")
    if look.fade:
        filters.append(f"curves=all='0/{look.fade * 0.14:.4f} 0.5/0.5 1/{1 - look.fade * 0.06:.4f}'")
    if look.vignette:
        filters.append(f"vignette=angle={look.vignette * math.pi / 4:.4f}")
    if look.grain:
        filters.append(f"noise=alls={round(look.grain * 24)}:allf=t")
    if look.black_bars and width / height > 1.7:
        bar = _even((height - width / 2.39) / 2)
        filters += [f"drawbox=0:0:iw:{bar}:black:fill", f"drawbox=0:ih-{bar}:iw:{bar}:black:fill"]
    return filters


@dataclass
class Job:
    timeline: Timeline
    media: dict[str, dict]
    originals: Path
    folder: Path  # working files, removed by the caller
    cache: Path | None  # previews keep finished clips here, so a small change renders quickly
    aspect_ratio: str
    quality: str
    fps: int
    output: Path
    report: Callable[[float], None]
    cancelled: threading.Event

    def __post_init__(self):
        self.width, self.height = canvas(self.aspect_ratio, self.quality)
        self.placed = layout(self.timeline, self.fps)
        self.frames = self.placed[-1][0] + self.placed[-1][1]
        self.prepared = self.written = 0
        self.executable = ffmpeg.find("ffmpeg")
        if self.executable is None:
            raise RenderFailed("FFmpeg is not installed. Follow the README, then try again.")
        self.folder.mkdir(parents=True, exist_ok=True)

    # --- helpers

    def check(self) -> None:
        if self.cancelled.is_set():
            raise Cancelled

    def progress(self) -> None:
        self.report(min(0.99, (self.prepared + self.written) / (2 * self.frames)))

    def source(self, clip: Clip) -> Path:
        path = self.originals / (clip.media_id + self.media[clip.media_id]["ext"])
        if not path.is_file():
            raise RenderFailed(f"The original file {self.media[clip.media_id]['name']} is missing from storage.")
        return path

    def run(self, args: list[str], on_frame: Callable[[int], None] | None = None) -> None:
        """Run FFmpeg to the end, reporting its frame count and stopping on cancel."""
        with (self.folder / "ffmpeg.log").open("w+b") as log:
            process = subprocess.Popen(
                [self.executable, "-v", "error", "-nostats", "-stats_period", "0.3", "-progress", "pipe:1", "-y", *args],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, cwd=self.folder,
                creationflags=ffmpeg.NO_WINDOW,
            )
            try:
                for line in process.stdout:
                    self.check()
                    if on_frame and line.startswith(b"frame="):
                        on_frame(int(line[6:]))
                if process.wait():
                    log.seek(0)
                    raise RuntimeError(log.read()[-2000:].decode("utf-8", "replace"))
            finally:
                process.kill()
                process.stdout.close()
                process.wait()

    # --- one clip

    def picture(self, clip: Clip, frames: int) -> tuple[list[str], str]:
        """The input arguments and filter chain that draw one clip."""
        item, path = self.media[clip.media_id], self.source(clip)
        w, h, photo = self.width, self.height, item["kind"] == "photo"
        focus_to = clip.focus_to or clip.focus_from
        most = max(clip.zoom_from, clip.zoom_to)
        cover = max(w / item["width"], h / item["height"])
        # When zooming, start from more pixels if the source has them. Previews skip this to stay quick.
        extra = 1.0 if self.quality == "preview" else min(max(1, 1 / cover), most, 2)
        head = "scale=iw*sar:ih,setsar=1,"
        tone = ffmpeg.tone_filter(path)
        colour = "out_color_matrix=bt709:out_range=tv"
        if clip.fit == "fill":
            work_w, work_h = _even(max(w, item["width"] * cover) * extra), _even(max(h, item["height"] * cover) * extra)
            chain = f"{head}scale={work_w}:{work_h}:flags=bicubic:{colour},{tone}format=yuv420p"
        else:
            work_w, work_h = _even(w * extra), _even(h * extra)
            inside = f"scale={work_w}:{work_h}:force_original_aspect_ratio=decrease:force_divisible_by=2:{colour},{tone}format=yuv420p"
            if clip.fit == "fit":
                chain = f"{head}{inside},pad={work_w}:{work_h}:(ow-iw)/2:(oh-ih)/2"
            else:
                chain = (
                    f"{head}split[back][front];[back]scale=320:320:force_original_aspect_ratio=increase:{colour},{tone}"
                    f"format=yuv420p,scale={_even(work_w / 8)}:{_even(work_h / 8)}:force_original_aspect_ratio=increase:force_divisible_by=2,"
                    f"crop={_even(work_w / 8)}:{_even(work_h / 8)},gblur=sigma={max(work_w, work_h) / 8 / 30:.1f},"
                    f"scale={work_w}:{work_h}:flags=bicubic,eq=brightness=-0.12[blurred];"
                    f"[front]{inside}[sharp];[blurred][sharp]overlay=(W-w)/2:(H-h)/2:format=yuv420"
                )
        if photo:
            inputs = [*ffmpeg.INPUT_SAFETY, "-i", str(path)]
            chain += f",loop=loop=-1:size=1:start=0,settb=1/{self.fps},setpts=N,fps={self.fps}"
        else:
            length = clip.source_end - clip.source_start
            inputs = [*ffmpeg.INPUT_SAFETY, "-ss", f"{clip.source_start:.4f}", "-t", f"{length:.4f}", "-i", str(path)]
            if clip.stabilize:
                self.run([*inputs, "-filter_complex", f"[0:V:0]{chain},vidstabdetect=shakiness=7:result=shake.trf[v]",
                          "-map", "[v]", "-f", "null", "-"])
                chain += ",vidstabtransform=input=shake.trf:smoothing=20:optzoom=1:crop=black"
            a, b = clip.speed, clip.speed_to or clip.speed
            if abs(a - b) < 1e-3:
                speed = f"(PTS-STARTPTS)/{a:.5f}"
            else:
                k = (b - a) / length
                speed = f"log(max(({a:.5f}+{k:.7f}*(PTS-STARTPTS)*TB)/{a:.5f}\\,0.01))/{k:.7f}/TB"
            chain += f",setpts={speed}"
            if clip.smooth and min(a, b) < 1 and self.quality != "preview":
                chain += f",minterpolate=fps={self.fps}:mi_mode=mci:mc_mode=aobmc:vsbmc=1"
            else:
                chain += f",fps={self.fps}"
            chain += ",tpad=stop=-1:stop_mode=clone"  # the last picture fills any rounding gap

        # The window that is shown, as a share of the working picture.
        moving = clip.zoom_from != clip.zoom_to or clip.focus_from != focus_to
        share_w, share_h = w * extra / work_w, h * extra / work_h
        p = f"min(on/{max(1, frames - 1)}\\,1)" if moving else "0"
        zoom = f"({clip.zoom_from:.4f}+{clip.zoom_to - clip.zoom_from:.4f}*{p})"

        def edge(size: str, share: float, start: float, end: float) -> tuple[str, str]:
            window = f"{share:.6f}/{zoom}"
            low = f"{size}*clip({start:.4f}+{end - start:.4f}*{p}-{window}/2\\,0\\,max(0\\,1-{window}))"
            return low, f"{size}*{window}"

        size = ("W", "H") if moving else ("iw", "ih")
        x, across = edge(size[0], min(1, share_w), clip.focus_from.x, focus_to.x)
        y, down = edge(size[1], min(1, share_h), clip.focus_from.y, focus_to.y)
        if moving:
            chain += (f",perspective=x0={x}:y0={y}:x1={x}+{across}:y1={y}:x2={x}:y2={y}+{down}:x3={x}+{across}:y3={y}+{down}"
                      ":sense=source:eval=frame:interpolation=cubic")
        elif (work_w, work_h) != (w, h) or clip.zoom_from != 1:
            chain += f",crop=w={across}:h={down}:x={x}:y={y}"
        chain += f",scale={w}:{h}:flags=bicubic,setsar=1"
        for step in _grade(clip.brightness, clip.contrast, clip.saturation, clip.warmth):
            chain += "," + step
        return inputs, chain + ",format=yuv420p,setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709"

    def clip_file(self, index: int) -> Path:
        """Render one clip to a file in which every frame can be reached exactly."""
        clip, frames = self.timeline.clips[index], self.placed[index][1]
        # The transition and volume do not change the picture.
        text = clip.model_dump_json(exclude={"transition", "volume"})
        key = hashlib.sha256(f"{CACHE_VERSION} {self.width}x{self.height} {self.fps} {frames} {text}".encode()).hexdigest()[:24]
        path = (self.cache or self.folder) / f"{key}.mp4"
        before = self.prepared
        if not path.is_file():
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = self.folder / "clip.mp4"

            def on_frame(n: int) -> None:
                self.prepared = before + min(n, frames)
                self.progress()

            inputs, chain = self.picture(clip, frames)
            stream = "0:v:0" if self.media[clip.media_id]["kind"] == "photo" else "0:V:0"
            self.run([*inputs, "-filter_complex", f"[{stream}]{chain}[v]", "-map", "[v]", "-frames:v", str(frames), "-an",
                      "-c:v", "libx264", "-preset", "ultrafast", "-crf", "20" if self.cache else "12", "-g", "1",
                      "-video_track_timescale", str(self.fps * 1000), str(partial)], on_frame)
            partial.replace(path)
        elif self.cache:
            path.touch()  # recently used
        self.prepared = before + frames
        self.progress()
        return path

    # --- all frames in order

    def raw(self, args: list[str], frames: int) -> Iterator[bytes]:
        """Exactly `frames` raw pictures. A missing last picture is repeated."""
        if frames <= 0:
            return
        size = self.width * self.height * 3 // 2
        with (self.folder / "read.log").open("w+b") as log:
            process = subprocess.Popen(
                [self.executable, "-v", "error", *args, "-frames:v", str(frames), "-f", "rawvideo", "-pix_fmt", "yuv420p", "-"],
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log, cwd=self.folder, creationflags=ffmpeg.NO_WINDOW,
            )
            last = None
            try:
                for _ in range(frames):
                    self.check()
                    data = process.stdout.read(size)
                    if len(data) == size:
                        last = data
                    elif last is None:
                        process.wait()
                        log.seek(0)
                        raise RuntimeError(log.read()[-2000:].decode("utf-8", "replace") or "FFmpeg returned no pictures")
                    yield last
            finally:
                process.kill()
                process.stdout.close()
                process.wait()

    def seek(self, path: Path, frame: int) -> list[str]:
        # Half a frame early, so rounding can never land on the next one.
        return [*(["-ss", f"{(frame - 0.5) / self.fps:.6f}"] if frame else []), "-i", str(path)]

    def pictures(self) -> Iterator[bytes]:
        previous: Path | None = None
        for index, (_, frames, overlap) in enumerate(self.placed):
            after = self.placed[index + 1][2] if index + 1 < len(self.placed) else 0
            path = self.clip_file(index)
            if overlap:
                name = TRANSITIONS[self.timeline.clips[index].transition.type]
                same = f"settb=1/{self.fps},setpts=N,fps={self.fps}"
                blend = (f"[0:v]{same}[a];[1:v]{same}[b];"
                         f"[a][b]xfade=transition={name}:duration={overlap / self.fps:.6f}:offset=0,format=yuv420p[v]")
                first = self.seek(previous, self.placed[index - 1][1] - overlap)
                yield from self.raw([*first, *self.seek(path, 0), "-filter_complex", blend, "-map", "[v]"], overlap)
            if previous and not self.cache and previous != path:
                previous.unlink(missing_ok=True)  # 4K clips are large, so keep only what is still needed
            yield from self.raw(self.seek(path, overlap), frames - overlap - after)
            previous = path

    def render(self) -> None:
        w, h, fps, timeline = self.width, self.height, self.fps, self.timeline
        names = {c.media_id for c in timeline.clips} | ({timeline.music.media_id} if timeline.music else set())
        sources = {i: self.originals / (i + self.media[i]["ext"]) for i in names}
        for media_id, path in sources.items():
            if not path.is_file():
                raise RenderFailed(f"The original file {self.media[media_id]['name']} is missing from storage.")
        needed = self.disk_needed()
        if shutil.disk_usage(self.folder).free < needed + 1024**3:
            raise RenderFailed(f"This needs about {needed / 1024**3 + 1:.0f} GB of free disk space. You can empty the storage/trash folder.")

        sound = mix.mix(timeline, sources, {i for i in names if self.media[i]["has_audio"]}, fps, self.folder, self.check)
        filters = _look(timeline.look, w, h)
        if captions.write(timeline, self.folder / "texts.ass", w, h):
            filters.append("ass=texts.ass")
        if timeline.fade_in:
            filters.append(f"fade=t=in:st=0:d={timeline.fade_in:.3f}")
        if timeline.fade_out:
            filters.append(f"fade=t=out:st={self.frames / fps - timeline.fade_out:.3f}:d={timeline.fade_out:.3f}")
        filters.append("format=yuv420p")
        # Fine detail matters less in a preview, and 4K on a normal processor needs the faster setting.
        preset, crf = {"preview": ("veryfast", "22"), "1080p": ("fast", "18"), "4k": ("veryfast", "19")}[self.quality]
        partial = self.folder / "output.mp4"
        command = [
            self.executable, "-v", "error", "-y",
            "-f", "rawvideo", "-pix_fmt", "yuv420p", "-s", f"{w}x{h}", "-r", str(fps), "-i", "pipe:0",
            *(["-f", "f32le", "-ar", str(mix.RATE), "-ac", "2", "-i", str(sound)] if sound else []),
            "-vf", "setparams=range=tv:color_primaries=bt709:color_trc=bt709:colorspace=bt709," + ",".join(filters),
            "-map", "0:v", *(["-map", "1:a", "-c:a", "aac", "-b:a", "192k"] if sound else []),
            "-c:v", "libx264", "-preset", preset, "-crf", crf, "-profile:v", "high", "-g", str(fps),
            "-color_range", "tv", "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-movflags", "+faststart", str(partial),
        ]
        with (self.folder / "encode.log").open("w+b") as log:
            encoder = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log,
                                       cwd=self.folder, creationflags=ffmpeg.NO_WINDOW)
            pictures = self.pictures()
            try:
                try:
                    for picture in pictures:
                        encoder.stdin.write(picture)
                        self.written += 1
                        if self.written % 10 == 0:
                            self.progress()
                    encoder.stdin.close()
                except OSError:
                    pass  # the encoder stopped; its log says why
                while True:
                    self.check()
                    try:
                        code = encoder.wait(0.3)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                if code or self.written != self.frames:
                    log.seek(0)
                    raise RuntimeError(f"Encoder stopped with {code} after {self.written} of {self.frames} frames: "
                                       + log.read()[-2000:].decode("utf-8", "replace"))
            finally:
                pictures.close()
                encoder.kill()
                encoder.wait()
        self.output.parent.mkdir(parents=True, exist_ok=True)
        partial.replace(self.output)

    def disk_needed(self) -> float:
        """A generous guess in bytes: the finished video, its sound and the clip files."""
        pixels = self.width * self.height
        seconds = self.frames / self.fps
        clips = self.frames if self.cache else 2 * max(frames for _, frames, _ in self.placed)
        return pixels * (0.25 * self.frames / 8 + 0.8 * clips / 8) + seconds * mix.RATE * 8


def prune(cache: Path) -> None:
    """Drop the clips used longest ago once the cache is large."""
    files = sorted(cache.glob("*.mp4"), key=lambda p: p.stat().st_mtime, reverse=True)
    total = 0
    for path in files:
        total += path.stat().st_size
        if total > CACHE_LIMIT:
            path.unlink(missing_ok=True)


def still_frames(path: Path, times: list[float], height: int = 288) -> list[bytes]:
    """JPEG pictures at the given times. A time past the end gives a black picture."""
    tone, pictures = ffmpeg.tone_filter(path), []
    for time in times:
        data = ffmpeg.run_bytes(
            [*ffmpeg.INPUT_SAFETY, "-ss", f"{max(0, time):.4f}", "-i", str(path), "-map", "0:V:0", "-frames:v", "1",
             "-vf", f"scale=iw*sar:ih,setsar=1,scale=384:{height}:force_original_aspect_ratio=decrease:force_divisible_by=2,{tone}format=yuvj420p",
             "-f", "mjpeg", "-q:v", "3", "-"], 60,
        )
        pictures.append(data or cv2.imencode(".jpg", np.zeros((height, 384, 3), np.uint8))[1].tobytes())
    return pictures
