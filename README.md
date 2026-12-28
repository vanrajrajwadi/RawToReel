# RawToReel

Local video editor directed by Claude Code. No AI API, no cloud rendering.
Design and limits: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). All eight planned phases are built.

## Requirements

Windows, [Claude Code](https://code.claude.com/docs) with a Claude subscription, [Git](https://git-scm.com), [Node.js](https://nodejs.org) 20.9 or newer, and [uv](https://docs.astral.sh/uv/).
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

## Make a video

1. Create a project, write the brief, and add videos, photos, music and a reference video. Only videos or photos are required.
2. Wait until everything is analysed.
3. Open **Edit with Claude** and copy the command, such as `/edit-video a1b2c3d4e5f6`.
4. Open Claude Code in this folder and send it. The first time, allow the project's `rawtoreel` tools. If the command
   or the tools are missing, start a new Claude Code session, and check `/mcp`.
5. Claude looks at the footage, submits an edit and checks the result. Watch it on the **Preview** page.
6. To change something, tell Claude Code directly, or add requests in the app and send the command again.
7. Make the final file on the **Export** page.

Keep the app running while Claude edits. This uses your Claude plan's normal limits, never an API key.

## Test

```powershell
cd backend; .venv\Scripts\python.exe -m pytest; cd ..
npm --prefix frontend run lint
npm --prefix frontend run build
```

Projects are stored in `storage/`. Deleted projects and removed files move to `storage/trash/`.
