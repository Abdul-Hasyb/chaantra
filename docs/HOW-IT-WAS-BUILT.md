# Chaantra — How It Was Built

> 🎬 The full story of Chaantra (first called ClipForge): a desktop clipping and Shorts studio run by a team of bots. What each bot does, how a long stream becomes vertical clips, how posting and learning work, how the app keeps work from being lost or done twice, and the problems we hit. Built by Abdul Haseeb · [github.com/Abdul-Hasyb](https://github.com/Abdul-Hasyb)

**Contents**

- [What Chaantra is](#what-chaantra-is)
- [Tech stack](#tech-stack)
- [Big picture: how the parts connect](#big-picture-how-the-parts-connect)
- [Project tree](#project-tree)
- [How it works, step by step](#how-it-works-step-by-step)
- [Work that can't be done twice, and can't get lost](#work-that-cant-be-done-twice-and-cant-get-lost)
- [Interface design](#interface-design)
- [Problems we hit & how we fixed them](#problems-we-hit--how-we-fixed-them)
- [What I learned](#what-i-learned)
- [Running it](#running-it)
- [What's next](#whats-next)

## What Chaantra is

My own clipping and Shorts studio. It runs on my laptop, and a team of bots shares the work. Give it a YouTube or Twitch stream (with the streamer's permission) and it finds the best moments, edits them into vertical Shorts, checks every video, and posts them at the times that work best for each channel. Nothing goes online until I approve it.

| Bot | Job |
| --- | --- |
| Downloader | Grabs a YouTube or Twitch VOD or live stream in 1080p, with the chat replay |
| Style Analyst | Studies sample Shorts I like: which moments they pick, and how they're edited (layout, captions, pace) |
| Moment Hunter | Scores every second of the stream and picks the best clips, starting and ending on sentence edges |
| Editor | Makes 1080 × 1920 Shorts: blurred background, face-tracking crop or facecam split, word-by-word captions, a punch zoom on the peak, audio at -14 LUFS |
| Checker | Inspects every video: resolution, length, audio, loudness, silence, black frames, sharpness, clean cuts, hook, duplicates |
| Uploader | Connects any number of YouTube channels on any Gmail and uploads with an exact publish time |
| Learner | Learns for each channel when to post, how many a day, and which moments and lengths do best, from that channel's own views |
| Story Studio | Writes original scripts in the style of sample Shorts, then voices them, finds footage and edits the videos, including hand-drawn stickman videos |

## Tech stack

| Layer | What we use | Why |
| --- | --- | --- |
| Bots and pipeline | Python, one file per bot | Each job can be tested and improved on its own |
| Download | yt-dlp, chat-downloader | YouTube and Twitch VODs, live streams and chat replays |
| Speech | faster-whisper | Word-by-word timings for captions and for cutting on sentence edges |
| Vision | OpenCLIP, OpenCV (YuNet face detection) | "Looks like my references" scores, and face-tracking crops |
| Video | FFmpeg | Cutting, layouts, captions, loudness to -14 LUFS |
| Voices | edge-tts, and my own Voiceover Tool | Narration in English, Urdu, Hindi and more |
| AI scripts | Claude or Ollama (optional) | Better scripts and scenes, or free and fully local |
| Data | SQLite, shared by every bot | Projects, jobs, videos, views and what was learned, in one file |
| Backend | FastAPI (`server.py`), only on this computer | What the screens talk to |
| Interface | React 19, TypeScript, Vite, Tailwind 4, Recharts, React Flow | A fast desktop-style interface with real charts |
| App window | pywebview (Edge WebView2), pystray | A real Windows app with a tray icon, so uploads go out with the window closed |
| YouTube and Drive | Google API client, OAuth for desktop apps | Uploads, publish times, views, and a Drive copy |
| Tests | pytest: 143 tests in 6 files, plus a one-click check for any PC | Uploader, bots, pages and claims stay correct |

## Big picture: how the parts connect

```mermaid
flowchart TD
    L["Stream link: YouTube or Twitch"] --> D["Downloader: 1080p video + chat replay"]
    D --> T["faster-whisper: every word with its time"]
    S["Sample Shorts I like"] --> SA["Style Analyst: layout, length, pace, captions"]
    T --> H["Moment Hunter: scores every second"]
    SA --> H
    H --> E["Editor: 1080 x 1920 Shorts"]
    E --> C["Checker: inspects every video"]
    C --> R{"I approve?"}
    R -->|yes| P["Scheduler: a posting time from my week or from what the channel learned"]
    R -->|no| X["Rejected"]
    P --> U["Uploader: YouTube, publish time set"]
    U --> V["Views at 1 h, 6 h, 24 h, 3 days, 7 days"]
    V --> LE["Learner: best times, posts per day, best kinds of clips"]
    LE --> P
```

## Project tree

```txt
clipforge/
├── chaantra_app.py        ← the app window, the tray icon and the uploader
├── server.py              ← FastAPI: what the screens talk to (only on this computer)
├── web/                   ← the interface: React + TypeScript + Vite
├── clipforge/
│   ├── pipeline.py        ← runs a clipping job from link to finished clips
│   ├── daemon.py          ← the scheduler: plan, upload, collect views, learn
│   ├── assistant.py       ← the command box: a sentence becomes steps
│   ├── chat.py            ← the chat beside the editor
│   ├── db.py              ← SQLite store shared by every bot
│   ├── locks.py           ← claims, so no work is done twice
│   ├── drive.py           ← the Google Drive copy
│   ├── bots/              ← one file per bot: hunter, editor, checker, publisher, learner, story, studio, director, critic…
│   └── media/             ← ffmpeg, transcribe, align, embed
├── tests/                 ← 143 tests, and check_this_pc.py
├── setup.bat, install_app.bat, check_this_pc.bat
├── config.example.yaml    ← the settings most likely to change
└── workspace/, secrets/   ← my data and Google keys: never shared, never in git
```

## How it works, step by step

### 1. Teach it a style

Paste links to Shorts or Reels I like, or drop files in. The Style Analyst learns the layout, length, pace and captions. 5 to 20 samples is ideal; a damaged file is skipped and the rest still count.

### 2. Cut clips

Paste a YouTube or Twitch link. The Downloader grabs the video and the chat, faster-whisper times every word, and the Moment Hunter scores every second on loudness, hype words, chat spikes, how much it looks like my references, and motion. The top clips start and end on sentence edges, so no one is cut off mid-word.

### 3. Edit

The Editor turns each clip into a 1080 × 1920 Short with the learned layout (blurred background, face-tracking crop or facecam split), word-by-word captions and a punch zoom on the peak, with the loudness set to -14 LUFS.

### 4. Check

The Checker inspects every video before I see it: resolution, length, audio, loudness, silence, black frames, sharpness, clean cuts, the hook and duplicates.

### 5. Approve and post

I watch, fix titles, then approve or reject. Approving gives the clip a posting time at once. The Uploader sends videos up to 48 hours early with their publish time set, so YouTube publishes at that minute even if the laptop is off by then.

### 6. Learn

Views are collected at 1 hour, 6 hours, 24 hours, 3 days and 7 days. For each channel, the Learner compares every video's views after one day with what is usual for that channel. It mostly posts at times that worked and now and then tries others. Real patterns show after about 10 to 20 posts per channel.

### 7. Say it in your own words

The command box turns a sentence into steps, like "Create a project for clipping these livestreams and post five Shorts daily" or "Leave 4 hours between posts". Every step is one of the app's own operations, they run one at a time, and the page shows what really came back. Steps that publish, change a setting or touch several videos wait for a button press.

### 8. Drawn videos

Story Studio can also make hand-drawn stickman videos from my script and voiceover: the Narrator times every word, the Director plans a scene every few seconds, the Studio draws each scene in the chosen look, and the Reviewer checks every scene and the finished video, then draws again what isn't right. Built-in rules that can't be switched off: nobody has a face, prophets and the best-known Companions are never drawn, and other honoured people appear only as a calm dark silhouette.

## Work that can't be done twice, and can't get lost

- Every piece of work is claimed with a small file (`locks.py`) that holds the number of the program doing it. When that program is gone, the claim is free at once.
- The uploader claims each video and looks at it again right before sending, so nothing goes up twice, and nothing goes up that was taken back meanwhile.
- If the PC is turned off or something crashes mid-job, Chaantra notices when it opens again, frees that work and keeps the finished parts.
- Only one uploader ever runs. If one crashes, the app takes over within a minute.

## Interface design

A dim edit room: plum-grey walls, paper-white text and one amber "cue" light that means only one thing everywhere: this needs you.

- A project is a room, with the stations its work needs, in the order the work goes.
- Pictures of the work, not cards about it: a stream is a strip with its clips marked, the week is a line per channel.
- Real numbers only. Every chart comes from the database, and where there is too little data the page says so.
- Every text colour has at least 4.5:1 contrast, the pages fit beside the open chat (container queries), and with reduce motion on, everything stands still.

## Problems we hit & how we fixed them

| Problem | Cause | Fix |
| --- | --- | --- |
| YouTube said "Sign in to confirm you're not a bot" | Too many downloads from one connection in a short time | Wait, use cookies from a signed-in Firefox, or paste a file I downloaded myself |
| Instagram sample Reels often wouldn't download | Instagram blocks downloads without a login | Cookies exported from a signed-in browser, or drop the Reel into the samples folder |
| Channel logins expired after 7 days | Google's consent screen in Testing mode | Publish the consent screen; "Connect again" in the meantime, with videos waiting safely |
| Uploads stayed private | YouTube locks uploads from unverified API projects to private | The YouTube API audit form; until then the app flags them, which is fine for testing |
| AI voices read ﷺ out as "letter FDFA" | The symbol isn't a word to a speech model | "Peace be upon him" is spoken and written, re-said in the same voice when it came from my Voiceover Tool |
| The PC turned off in the middle of a job | A laptop's normal life | Claims that free themselves, "Try again" goes on from where it stopped, finished clips are kept |
| Two copies of the uploader could run | The app and `run_scheduler.bat` could both start one | Only one runs; the second says so and stops, and the app takes over if one crashes |
| Whisper was slow or crashed on some runs | The most precise setting uses the biggest model, which is heavy for a GTX 1650 | A "balanced" setting with the small model, or running it on the processor |

## What I learned

- Breaking a big app into bots with one job each makes it testable.
- Real-world video work is mostly edge cases: rate limits, expired logins, private uploads, crashes.
- Claims with process ids are a simple way to make work safe across crashes.
- A learner should compare each video with what is normal for its own channel, not with other channels.
- Asking before anything goes public is a feature, not a delay.

## Running it

```txt
setup.bat            # FFmpeg, Python packages and PyTorch, once
install_app.bat      # the app window and a desktop icon
run_tests.bat        # all tests
check_this_pc.bat    # tests Chaantra on this PC in about two minutes, uploads nothing
```

YouTube needs a Google Cloud project with the YouTube Data API v3 and an OAuth client for a desktop app; the README walks through it.

## What's next

1. Custom thumbnails (YouTube wants a verified channel for them).
2. Renaming and deleting a project.
3. Building your own order of steps on the project map.
