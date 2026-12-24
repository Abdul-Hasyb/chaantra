# Chaantra: how the interface is built, and why

## The idea

A dim edit room: plum-grey walls, paper-white ink (the paper the doodles are drawn on) and one amber "cue" light.
The cue means one thing everywhere: **this needs you**. It is never decoration.

- **One place to say what you want.** The box on Home, in every project and under Ctrl+K turns a sentence into steps. Every step
  is one of the app's own operations. They run one at a time, and the page shows what really came back. Nothing is claimed
  before it happened. Steps that publish, change a setting or touch several videos are marked.
- **A project is a room, not a list of tabs.** Each kind of project gets the stations its work needs, in the order the work goes:
  clipping has *Overview, Cut clips, Clips, Style, Publishing, Results*; a drawn video has *Overview, Make a video, Videos,
  Characters and look, Publishing, Results*.
- **Pictures of the work, not cards about it.** A stream is a strip with its clips marked where they were cut. The week is a line
  per channel with the videos on it. A video in the making is a row of stages. A script is a sheet of paper with the drawn scene
  beside it.
- **The chat sits beside the page**, never on top of it, and knows which project, video and scene is open.
- **Real numbers only.** Every chart comes from the database. Where there is too little to say something, the page says so.

## What every screen stands on

| Screen | Works with |
|---|---|
| Home | the command box (`assistant.py`), the state of every video, the coming week |
| Calendar | `publish_at`; a video that is already on YouTube is moved there too (`videos.update`) |
| Publishing: Uploads, Posting times, Channels | `daemon`, `publisher`, `projects.timetable_json`, `channels.json` |
| Analytics: Results, What it learned, Activity | `stats`, `learner`, `events` |
| Clipping project: Cut clips, Clips, Style | `jobs`, `pipeline.run_clip_job`, `samples` |
| Drawn and narrated videos: Make a video, Characters and look | `story`, `stickman`, `studio`, `director`, `critic`, `look` |
| Editor | `editor.render`, the scene plan of a drawn video, `chat.py` |
| Settings: General, Integrations, Templates, Style library | `ui_settings.yaml`; keys are never sent back to the screen |

Not there yet: custom thumbnails (YouTube wants a verified channel for them), renaming and deleting a project, building your own
order of steps. The map of a project shows how it works; it can't be rearranged.

## Words

- **Waiting for you** is only ever a video that is ready for review. A problem is called a problem and counted apart.
- Errors say what happened and what to do, in plain words (`_problem`, `_note` and `_why` in `server.py`). The full text stays
  under Activity.
- A button says what it does, and the message afterwards uses the same word.

## Work that can't be done twice, and can't get lost

- Every piece of work is claimed with a small file (`locks.py`) that holds the number of the program doing it. When that program
  is gone, the claim is free at once.
- The uploader claims each video and looks at it again right before sending, so nothing goes up twice and nothing goes up that
  was taken back meanwhile. While a video is being sent it can't be changed.
- Work that was cut off (the PC was turned off, a crash) is freed when Chaantra opens again. Finished parts are kept.
- One Chaantra runs at a time, and always the one on the disk: opening the app ends an older copy that is still in the tray
  (`running` and `take_over` in `chaantra_app.py`), and an open window offers *Restart now* (`/api/version`).
- A page that fails shows a message in its own place and is written down under Activity; the menu and the other pages stay
  (`components/safety.tsx`).
- Only the app's own window can use the address it runs on. Websites get nothing, and only the interface folder is handed out.

## Design tokens (`web/src/styles.css`)

| Name | Dark | Light | For |
|---|---|---|---|
| canvas | #17151e | #f3f2f5 | the room |
| panel | #1e1b27 | #ffffff | surfaces |
| raised | #2a2635 | #eae8ef | controls, the open station |
| line | #312c3e | #dedbe5 | dividers |
| text | #f0ede4 | #1d1a26 | words |
| muted | #aba4b8 | #544e62 | second words |
| faint | #948da0 | #6b6579 | labels |
| cue | #ffb347 | #9d5600 | needs you |
| sched | #a69bff | #5a4fc4 | planned, and all single-colour charts |
| ok | #5fcf9f | #197653 | public, done |
| bad | #ff7a80 | #c0303c | a problem |
| paper | #ddd8cb | #fbf9f3 | the script sheet |

Every text colour has at least 4.5:1 contrast on every surface it stands on.

**Type.** Bricolage Grotesque for titles and big numbers, Geist Sans for everything else, Geist Mono for technical text.
Sizes: 11, 12, 13.5, 14.5, 17, 21, 30 and 44 px. Sentence case everywhere.

**Motion.** It answers something you did or shows real progress: stations slide the way you went, a picture you open travels to
its new place, bars grow to their value, a pencil line runs while something is being made. With *reduce motion* switched on in
Windows it all stands still.

**Sizes.** The window goes down to 1024 × 680. Pages react to the width they really have (container queries), so they also fit
beside the open chat.
