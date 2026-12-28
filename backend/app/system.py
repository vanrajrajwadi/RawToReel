"""Reports what is really installed on this computer. Nothing here is assumed."""

import importlib.util
import os
import shutil
import subprocess
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel

from . import config, ffmpeg

router = APIRouter(prefix="/api/system", tags=["system"])

LOW_DISK_GB = 20


class Check(BaseModel):
    key: str
    label: str
    status: Literal["ok", "warning", "missing"]
    detail: str


def _ffmpeg_tool(name: str) -> Check:
    path = ffmpeg.find(name)
    label = "FFmpeg" if name == "ffmpeg" else "FFprobe"
    if path is None:
        return Check(key=name, label=label, status="missing", detail="Not installed. See the setup steps in the README.")
    try:
        result = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=10, check=True)
        version = result.stdout.split()[2]
    except (OSError, subprocess.SubprocessError, IndexError):
        return Check(key=name, label=label, status="warning", detail="Found, but it does not run.")
    return Check(key=name, label=label, status="ok", detail=f"Version {version}")


def _opencv() -> Check:
    found = importlib.util.find_spec("cv2") is not None
    return Check(
        key="opencv",
        label="OpenCV",
        status="ok" if found else "missing",
        detail="Installed" if found else "Not installed. See the setup steps in the README.",
    )


def _disk() -> Check:
    free = shutil.disk_usage(config.STORAGE).free / 1024**3
    low = free < LOW_DISK_GB
    return Check(
        key="disk",
        label="Media storage",
        status="warning" if low else "ok",
        detail=f"{free:.0f} GB free" + (". Video projects may need more." if low else ""),
    )


def _billing() -> Check:
    # Presence only. The value is never read into a response or a log.
    risky = [name for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN") if os.environ.get(name)]
    return Check(
        key="billing",
        label="API billing",
        status="warning" if risky else "ok",
        detail=f"{risky[0]} is set. Claude Code may bill the API." if risky else "No API key in this environment",
    )


@router.get("")
def system_status() -> list[Check]:
    return [_ffmpeg_tool("ffmpeg"), _ffmpeg_tool("ffprobe"), _opencv(), _disk(), _billing()]
