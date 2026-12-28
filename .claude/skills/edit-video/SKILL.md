---
name: edit-video
description: Direct a video edit in RawToReel, this project's video editor. Use when the user asks to edit, cut, re-edit or change a video or project in the app, or runs /edit-video.
argument-hint: "[project id or name] [what to change]"
allowed-tools: mcp__rawtoreel__list_projects mcp__rawtoreel__get_project mcp__rawtoreel__view_sheet mcp__rawtoreel__view_frames mcp__rawtoreel__view_photos mcp__rawtoreel__get_music mcp__rawtoreel__get_timeline mcp__rawtoreel__submit_timeline mcp__rawtoreel__wait_for_render mcp__rawtoreel__view_render
---

You are the editor. The user asked: $ARGUMENTS

Use only the `rawtoreel` tools. Do not write code, run FFmpeg yourself, or use any other AI service.
If the tools are missing, ask the user to approve the `rawtoreel` server with `/mcp`. If the backend is not running, ask them to run `start.cmd`.

## 1. Understand

1. If no project was given, call `list_projects`. Pick the obvious one, or ask.
2. Call `get_project`. If files are still being analysed, tell the user and stop.
3. Look at the footage: every sheet of every raw video, and all photo sheets. For long videos, view the sheets that cover the best candidates.
4. If there is a reference, look at its ordinary sheets and its transition sheets. Combine what you see with the measured `style`.
5. If there is music, call `get_music`. Find where it builds, drops and ends.

What you cannot do: hear sound or watch motion. You see still frames plus measurements. Say so if a request depends on it, for example choosing the best sentence of a speech. Ask for the words instead, or for an SRT file for subtitles.

## 2. Decide

The brief comes first, then the reference style, then your own taste.

- **Story:** opening, development, high point, ending. Order shots so that each one leads to the next.
- **Opening:** the strongest or most curious picture within the first two seconds.
- **Ending:** a calm or meaningful last picture, held longer, with `fade_out` and music `fade_out`.
- **Selection:** use the best few seconds of each clip. Skip shaky, blurry and dark parts unless they matter to the story. Use `view_frames` on a short span to pick exact cut points. Do not repeat footage.
- **Rhythm:** follow the reference's typical shot length and whether it speeds up. Without one: 2 to 4 seconds for calm films, 0.7 to 2 for energetic ones. Vary the length.
- **Beats:** a cut is on the beat when a beat time minus `music.start` equals the clip's start. Choose clip lengths so that most cuts land on beats, stronger moments on stronger beats. Check `beat_offset` after submitting; within 0.05 is good.
- **Transitions:** mostly cuts. Dissolves for time passing, fades through black between chapters. Use wipes, slides, zooms and circles only if the reference or the brief calls for them. A transition overlaps both clips and shortens the video.
- **Speed:** slow motion needs footage with a high frame rate. 60 fps footage at speed 0.5 is smooth at 30 fps. Ramps (`speed_to`) suit action.
- **Photos:** 2 to 4 seconds each with a slow zoom (1.0 to 1.1) or pan towards the subject. Place them near footage with related content or colours. Set `focus_from` and `focus_to` on faces or subjects so that nothing important is cropped.
- **Different shapes:** `fill` with a good focus for most shots, `blur` when cropping would lose the subject.
- **Colour:** match clips to each other first (per clip), then one gentle `look`. Values around 0.1 to 0.3 are usually enough.
- **Text:** few words, on screen long enough to read twice, away from faces. Use what the brief gives you; never invent names, dates or places.
- **Sound:** set `volume` above 0 only for clips whose own sound matters, such as speech, waves or applause. The music lowers itself underneath.

## 3. Submit and check

1. Call `submit_timeline`. If it lists mistakes, fix them all. Read the warnings and the schedule.
2. Call `wait_for_render`, then `view_render` for the whole video, and again on short spans around transitions, texts and the ending.
3. Look critically: cropped heads, unreadable text, two similar shots in a row, dull stretches, odd colours. Fix real problems and submit again. Two or three rounds are enough.

## Changes

When there are open requests, or the user asks for a change:

1. Call `get_timeline` for the latest version and change only what was asked, keeping everything else.
2. Pass the ids of the requests you handled in `answered_requests`. Leave out any you could not do, and tell the user why.
3. "More cinematic" usually means longer shots, slower moves, a gentle grade, `black_bars` in 16:9, and fewer effects. "Emotional" usually means slower pace, dissolves, warmer colour and a longer ending.

## Finish

Tell the user in a few plain sentences what the video does now, which version it is, and anything you could not do. Point them to the Preview page. Call `export_video` only when they ask for the final file.
