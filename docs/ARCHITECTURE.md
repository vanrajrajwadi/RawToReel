# Architecture

Local-first video editor. Claude Code is the only AI. Everything else is ordinary, deterministic software.

## 1. How the AI director works without API costs

Claude Code connects **to the app**. The app never connects to Claude.

```
 Browser (Next.js :3000)                    Claude Code (your subscription login)
   upload, preview, export                    looks at frames, makes edit decisions
            |                                               |
            | HTTP, localhost only                          | MCP tools, local stdio
            v                                               v
        +---------------- FastAPI backend :8000 ----------------+
        |  projects - media - analysis - timeline check - jobs   |
        +-------+------------------+-------------------+--------+
                |                  |                   |
             SQLite            FFmpeg/ffprobe        OpenCV
          (metadata)         (probe, render)   (frames, scenes, motion)
```

One edit, start to finish:

1. You upload media in the browser. The backend probes and analyses it with FFmpeg and OpenCV.
2. The app shows a ready-made request, such as `/edit-video a1b2c3d4e5f6`, with a copy button.
3. You send it to Claude Code, opened in this folder. This is the one manual step.
4. Claude Code calls the app's tools: read the project brief, view frame contact sheets, read measured cuts, motion and beats, then submit a timeline.
5. The backend validates the timeline. If it is invalid, Claude gets the exact errors and corrects it.
6. FFmpeg renders locally. The browser shows real progress and the result.
7. For changes, tell Claude Code "make the ending slower", or add requests in the app and send the command again. It submits a new timeline version. Old versions are kept.

### MCP tools

`.mcp.json` tells Claude Code how to start `backend/mcp_server.py`. The skill in `.claude/skills/edit-video` tells it how to direct.

| Tool | Purpose |
|---|---|
| `list_projects`, `get_project` | Brief, settings, files with measurements, reference style, open change requests |
| `view_sheet`, `view_frames`, `view_photos` | Labelled contact sheets returned as images |
| `get_music` | Beat times and loudness per second |
| `get_timeline`, `submit_timeline` | Read an edit, or check and save a new version, which starts its preview |
| `wait_for_render`, `view_render` | Follow the render and look at the result |
| `export_video` | Final 1080p or 4K file, when the user asks |

## 2. Subscription limits (checked in the official docs, December 2026)

| Finding | What it means here |
|---|---|
| Subscription login is for ordinary use of Claude Code and Anthropic's own apps. Products should use API keys, and must not collect or route Claude credentials. ([source](https://code.claude.com/docs/en/legal-and-compliance)) | The app never reads, stores or forwards your Claude login. A button in the web page cannot silently run Claude. |
| Claude Code supports local MCP servers, and their tools can return images. ([source](https://code.claude.com/docs/en/mcp)) | This is the supported bridge between Claude and the editor. |
| MCP output is limited to 25,000 tokens by default. | Frames are sent as small contact sheets, in pages. |
| A set `ANTHROPIC_API_KEY` can replace the subscription login and **bill the API**. ([source](https://code.claude.com/docs/en/authentication)) | The dashboard warns if the backend sees this variable. |
| Claude and Claude Code share the same usage limits. Paid usage credits are billed at API rates. ([source](https://support.claude.com/en/articles/11145838-using-claude-code-with-your-pro-or-max-plan)) | Large projects use your allowance. Decline usage credits if offered, and wait for the reset. |

`claude -p` (scripted Claude Code) could remove the copy step. The pages checked do not clearly say whether a
personal app may drive it on a subscription login, so this project does not use it.

## 3. Requested features that need an alternative

| Request | Limit | Zero-cost alternative |
|---|---|---|
| Claude watches the video | Claude receives images, not MP4 | Sampled frames plus measured motion, cuts and loudness |
| Claude hears the music | No audio input | Beat and energy detection by signal processing; Claude gets timestamps |
| Automatic subtitles | Needs a speech model, which you excluded | You give Claude Code an SRT file or timed text; the app styles it and burns it in |
| Finding the best moments | Movement and sharpness can be measured; meaning cannot | The app marks busy moments and quality problems; Claude judges the frames |
| Slow motion, wipes and text effects in the reference | A finished video does not say how they were made | Claude judges them from frames taken across the transitions |
| Exact copy of a reference style | Effects cannot be recovered exactly from finished video | Measured cut rhythm, colour and motion, plus Claude's reading of the frames |
| Reference text animation | No OCR model | Claude reads the text in frames; the closest built-in animation is used |
| iPhone HEIC photos | Not accepted yet: untested, and most browsers cannot show them | Convert to JPG first |
| Smooth slow motion from 30 fps | No real in-between frames | FFmpeg motion interpolation (slow, can show artefacts); best with 60 fps+ footage |

## 4. Target hardware

Planned around a 4-core laptop with integrated Intel graphics and 16 GB RAM.

- Previews render at low resolution. 1080p is the practical export default.
- 4K export works but is slow. Intel hardware encoding was tested and was no faster than x264 here, so it is not used.
- Media, temporary files and renders stay under `storage/` in the project folder.
- One render at a time.

## 5. Data

```
storage/
  app.db                     SQLite: projects, files, measurements, every timeline version
  projects/<id>/
    originals/               uploads, never modified
    analysis/                frames, contact sheets, measurements
    renders/                 previews and exports; cache/ holds finished preview clips (at most 2 GB)
  trash/                     deleted projects and removed files are moved here, not erased
```

### Timeline

The full format, with limits and descriptions, is in `backend/app/timeline.py`. An example:

```json
{
  "clips": [
    { "media_id": "6ba30e893ffb", "source_start": 4.2, "source_end": 7.0, "speed": 0.5, "zoom_to": 1.12 },
    { "media_id": "807a4f7c881c", "duration": 2.5, "focus_to": { "x": 0.7, "y": 0.5 },
      "transition": { "type": "dissolve", "duration": 0.4 } }
  ],
  "look": { "contrast": 0.15, "teal_orange": 0.3 },
  "texts": [{ "content": "Day one", "start": 0.5, "end": 3.0, "animation": "rise" }],
  "music": { "media_id": "bcdd9fbb04fa", "fade_out": 2.5 },
  "fade_out": 1.5
}
```

### Rendering

`engine.py` draws each clip as an exact number of frames, blends neighbours where there is a transition, and feeds
everything into one encoder that adds the grade, texts and sound. `mix.py` mixes the sound. `renders.py` runs one job at a time.

Claude writes this data only. It never writes FFmpeg commands: the backend builds them from validated values,
so a bad timeline cannot run arbitrary commands or touch the originals.

## 6. Security

Both servers listen on `127.0.0.1` only. The API accepts local host names and the local frontend origin only.

## 7. Phases

| Phase | Result |
|---|---|
| 1 | Setup, dashboard, create/edit/delete projects, system check |
| 2 | Upload videos, photos, music and reference |
| 3 | ffprobe data, scene detection, frames, motion, quality |
| 4 | Reference style profile |
| 5 | MCP server, timeline schema and validation |
| 6 | FFmpeg render engine |
| 7 | Preview and export |
| 8 | Conversational edits and timeline versions |
