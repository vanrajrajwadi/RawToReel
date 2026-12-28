# RawToReel

Local video editor directed by Claude Code. No AI API, no cloud rendering.
Design and limits: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). **Status: Phase 3 of 8.**

## Requirements

Windows, [Git](https://git-scm.com), [Node.js](https://nodejs.org) 20.9 or newer, and [uv](https://docs.astral.sh/uv/).
uv installs Python 3.14 if you do not have it.

## Set up (PowerShell, from the cloned folder)

Run the second command again whenever you pull changes to `requirements.txt`.

```powershell
uv venv backend\.venv --python 3.14
uv pip install --python backend\.venv\Scripts\python.exe -r backend\requirements-dev.txt
npm --prefix frontend ci
powershell -ExecutionPolicy Bypass -File scripts\get-ffmpeg.ps1
```

The last command downloads FFmpeg 9.1 (252 MB) into `tools/`, checks it, and keeps about 440 MB.

## Run

```powershell
.\start.cmd
```

Then open http://localhost:3000. API reference: http://127.0.0.1:8000/docs

## Test

```powershell
cd backend; .venv\Scripts\python.exe -m pytest; cd ..
npm --prefix frontend run lint
npm --prefix frontend run build
```

Projects are stored in `storage/`. Deleted projects and removed files move to `storage/trash/`.
