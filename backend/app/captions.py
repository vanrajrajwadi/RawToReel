"""Writes texts and subtitles as an ASS file, which FFmpeg draws onto the video."""

import unicodedata
from pathlib import Path

from .timeline import Timeline

SIZES = {"small": 40, "medium": 62, "large": 100, "huge": 160}  # for a picture whose short side is 1080
FONTS = {"sans": "Segoe UI", "condensed": "Bahnschrift Condensed", "serif": "Georgia", "script": "Segoe Script", "mono": "Consolas"}
ALIGN = {"bottom_left": 1, "bottom": 2, "bottom_right": 3, "left": 4, "center": 5, "right": 6, "top_left": 7, "top": 8, "top_right": 9}
MARGIN = 80


def _time(seconds: float) -> str:
    cs = round(seconds * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02}:{cs // 100 % 60:02}.{cs % 100:02}"


def _escape(text: str) -> str:
    # The invisible joiner stops a typed backslash from starting a command.
    text = text.replace("\\", "\\\u2060").replace("{", "\\{").replace("}", "\\}")
    return "\\N".join(text.replace("\r", "").split("\n"))


def write(timeline: Timeline, path: Path, width: int, height: int) -> bool:
    """`width` and `height` only set the shape. Returns False when there is nothing to draw."""
    if not timeline.texts and not timeline.subtitles:
        return False
    scale = 1080 / min(width, height)
    w, h = round(width * scale), round(height * scale)
    style = "Style: {},{},{},&H00FFFFFF,&H00FFFFFF,&H64000000,&H96000000,{},0,0,0,100,100,0,0,1,{},{},{},{m},{m},{v},1"
    lines = [
        "[Script Info]", "ScriptType: v4.00+", f"PlayResX: {w}", f"PlayResY: {h}", "WrapStyle: 0", "ScaledBorderAndShadow: yes",
        "", "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, "
        "StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        style.format("Text", FONTS["sans"], SIZES["large"], 0, 0, 2, 5, m=MARGIN, v=MARGIN),
        # Vertical video apps cover the bottom of the picture, so subtitles sit higher there.
        style.format("Subtitle", FONTS["sans"], 50, -1, 3, 1, 2, m=MARGIN, v=280 if h > w else 64),
        "", "[Events]", "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    for text in timeline.texts:
        align = ALIGN[text.position]
        x = (MARGIN, w / 2, w - MARGIN)[(align - 1) % 3]
        y = (h - MARGIN, h / 2, MARGIN)[(align - 1) // 3]
        red, green, blue = text.color[1:3], text.color[3:5], text.color[5:7]
        length = round((text.end - text.start) * 1000)
        ease = min(500, length // 3)
        tags = f"\\an{align}\\fn{FONTS[text.font]}\\fs{SIZES[text.size]}\\b{int(text.bold)}\\1c&H{blue}{green}{red}&"
        tags += f"\\move({x:g},{y + 60:g},{x:g},{y:g},0,{ease})" if text.animation == "rise" else f"\\pos({x:g},{y:g})"
        if text.animation != "none":
            tags += f"\\fad({ease if text.animation != 'pop' else ease // 3},{ease})"
        if text.animation == "pop":
            tags += f"\\fscx60\\fscy60\\t(0,{ease * 2 // 3},\\fscx106\\fscy106)\\t({ease * 2 // 3},{ease},\\fscx100\\fscy100)"
        # Spreading letters tears apart scripts that join them, such as Hindi and Arabic.
        joined = any(unicodedata.category(c) in ("Mn", "Mc") or "\u0590" <= c <= "\u08ff" for c in text.content)
        if text.animation == "track" and not joined:
            tags += f"\\fsp4\\t(0,{length},\\fsp22)"
        lines.append(f"Dialogue: 1,{_time(text.start)},{_time(text.end)},Text,,0,0,0,,{{{tags}}}{_escape(text.content)}")
    for line in timeline.subtitles:
        lines.append(f"Dialogue: 0,{_time(line.start)},{_time(line.end)},Subtitle,,0,0,0,,{_escape(line.text)}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return True
