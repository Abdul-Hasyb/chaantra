# Chaantra

Your own clipping and Shorts studio. It runs on your laptop, and a team of bots shares the work:

| Bot | Job |
|---|---|
| **Downloader** | Takes a YouTube or Twitch link (VOD or **live**) and grabs it in 1080p, plus the chat replay |
| **Style Analyst** | Studies your reference Shorts: *which* moments they pick (look, words, loudness, where the peak sits, length) and *how* they're edited (layout, captions, cut pace) |
| **Moment Hunter** | Scores every second of the stream (loudness, hype words, chat spikes, "looks like my references", motion) and picks the best clips, starting and ending on sentence edges |
| **Editor** | Makes 1080×1920 Shorts: blurred background, face-tracking crop or facecam split, word-by-word captions, punch zoom on the peak, audio at -14 LUFS |
| **Checker** | Inspects every video: resolution, length, audio, loudness, silence, black frames, sharpness, clean cuts, hook, duplicates |
| **Uploader** | Connects **any number of YouTube channels on any Gmail** and uploads with an exact publish time |
| **Learner** | Learns separately for **each channel** when to post, **how many per day**, and which kinds of moments/topics and lengths do best, from that channel's own views |
| **Story Studio** (Writer, Narrator, Footage Finder, Assembler) | Writes original scripts in the style of sample Shorts, then voices them, finds footage and edits the videos |

Nothing goes online until you approve it.

---

**How it was built, step by step:** [docs/HOW-IT-WAS-BUILT.md](docs/HOW-IT-WAS-BUILT.md) · design notes: [docs/REDESIGN.md](docs/REDESIGN.md)

**Building the interface:** the screens are a React app in `web/`. Build them once with Node.js 20+: `cd web`, `npm install`, `npm run build`. That makes `web/dist`, which the app opens.

## 1 · Install (once)

1. Double-click **`setup.bat`**. It installs FFmpeg if it's missing, then Python packages and PyTorch for your GTX 1650.
   *If it installed FFmpeg, close the window and run `setup.bat` again.*
2. Double-click **`install_app.bat`**. It adds the app window and puts a **Chaantra** icon on your Desktop and in the Start menu (right-click it there → *Pin to taskbar*).
3. Optional: double-click **`run_tests.bat`**. All tests should pass.

### Opening Chaantra

- **Chaantra icon**: the app in its own window. The uploader runs inside it. Closing the window keeps Chaantra in the **system tray** (next to the clock) so scheduled uploads still go out; right-click the tray icon → *Quit* to stop.
- **After an update**: open Chaantra again and the new version takes the place of the old one, also when that is still in the tray.
  If the window is open, press **Restart now** in the bar at the top. An upload that is running is finished first.
- `run_web.bat`: the same interface in your browser (no uploader).
- `run_app_debug.bat`: the app with a console window, if something won't open.
- Only one uploader ever runs. If you start `run_scheduler.bat` while the app is open, it says so and stops. If one crashes, the app takes over within a minute.
- The old Streamlit screen (`run_app.bat`) still works but is no longer updated.

## 2 · AI and stock footage (optional)

Both are set up in **Settings → Integrations**, and Chaantra works without them. Keys stay on this computer.

- **AI**: talks freely in the chat, designs richer scenes and writes scripts. Choose **Claude** (best, paid by use, with a key from
  https://platform.claude.com/keys/api-keys made for one workspace) or **Ollama** (free, runs on this computer, weaker scripts).
- **Pexels**: free stock footage for narrated videos, with a free key from https://www.pexels.com/api/.

## 3 · Connect YouTube (once per Google Cloud project)

1. Go to https://console.cloud.google.com, create a project, then go to **APIs & Services → Library** and enable **YouTube Data API v3**.
2. **OAuth consent screen**: choose External and add your name and email.
   Under **Audience / Test users**, add **every Gmail** whose channel you'll post to.
3. **Credentials → Create credentials → OAuth client ID → Desktop app**. Download the JSON and save it as
   `secrets/client_secret.json`.
4. Open **Publishing → Channels**, press **Connect a channel**, type a short name for it (e.g. `main`) and pick the account
   and channel in the Google window. Do this once per channel (different Gmails and brand channels all work).

**Two Google rules to know:**
- While the consent screen is in **Testing**, logins expire after **7 days**. If that happens, press **Connect again** on that channel.
  Clicking **Publish app** on the consent screen stops this. You'll see an "unverified app" warning when you sign in,
  which is fine for your own use.
- Videos uploaded through the API by **unverified API projects are locked to private** by YouTube. To post publicly,
  submit the **YouTube API Services Audit** form (https://support.google.com/youtube/contact/yt_api_form).
  Until then, everything still works end to end, but the uploads stay private, which is good for testing.

## 4 · How you work

### Say it

The box on **Home** (and in every project, and under **Ctrl+K**) does things when you say them in your own words:

- "Create a project for clipping IShowSpeed livestreams and post five Shorts daily"
- "Turn off captions", "Leave 4 hours between posts", "Use a blurred background"
- "What goes out today", "Why did my video fail", "How are my videos doing"

It shows every step, runs them one at a time and tells you what really came back. Steps that publish, change a setting or touch
several videos are marked, and nothing starts before you press the button.

### Where things are

- **Home**: what needs you, what is being made, what goes out next.
- **Calendar** and **Videos**: everything from every project.
- **Publishing**: *Uploads*, *Posting times* and *Channels*.
- **Analytics**: *Results*, *What it learned* and *Activity*.
- **Settings**: *General*, *Integrations*, *Templates* and *Style library*.

Everything else happens inside a **project**. Each project has its own folder on your PC (and in Google Drive if you turn that on):

```
Projects/Clips/<project>/      1 Samples · 2 Sources · 3 Clips
Projects/Stories/<project>/    1 Samples · 2 Music · 3 My footage · 4 Videos
```

### A clipping project

1. **New project** (the + beside *Projects*): choose what it makes, give it a name and pick the channel it posts to.
2. **Style**: paste links to Shorts or Reels you like (one per line), drop files in, or put them into the `1 Samples` folder.
   Press **Study them now** and Chaantra learns the layout, length, pace and captions. 5 to 20 samples is ideal.
   A damaged file is skipped; the others still count.
3. **Cut clips**: paste a YouTube or Twitch link (or a file path). You see each step while it works. Streams are cut one after
   another. If the PC is turned off in the middle, press **Try again**: finished clips are kept and it goes on from there.
4. **Clips**: watch, fix titles, then **Approve** or **Reject**. Approving gives the clip a posting time straight away.
5. **Publishing**: the calendar. Drag a video to another time, or open **Posting times** to set your own week.
6. **Results**: views of this project's videos.

### Drawn (stickman) videos

Open a long or short video project, press **Make a video**, choose **Drawn by hand** as the kind of video, and give it your script
and your voiceover. Your stickman pictures go under **Characters and look**. Everything after that is done by the app:

1. The **Narrator** listens to the voiceover, times every word and spells the captions the way your script does.
2. The **Director** plans a scene for every few seconds: who is on which side, what the line means, what to show.
3. The **Studio** draws every scene in the look you chose. *Paste a link (or pick a video file) to copy that video's style*:
   its colours, line, texture, backgrounds, camera and pace. The result is always a flat drawing, never 3D or anime.
4. The **Reviewer** looks at every scene before it is drawn, then watches the finished video to the end and draws again
   what isn't right. What it checked and fixed is shown in the **Editor**.

**Arabic words** look after themselves:

- After the Prophet's name, "peace be upon him" is spoken and written (AI voices read ﷺ out as "letter FDFA"). If your voiceover
  was made with your own Voiceover Tool, those sentences are said again in the very same voice, and so are the ones with words the
  voice gets wrong, like Hijrah, Mu'tah or Umar. The Voiceover Tool is started for that if it isn't open. A recording of a person,
  or of a voice your tool doesn't have, is never replaced: there the code words are only cut out, without leaving a gap.
- When a word like Hijrah is said, it is written big into its scene with a simple meaning in brackets. To change one, tell the chat:
  *scene 12, write "Ummah (the whole Muslim community)"*, or *take the writing out*. The list of words is in
  `clipforge/bots/terms.py`: one line for each word, with its meaning.

**Sound effects** are short, real recordings that belong to what is seen: soft air for a move or a big word, paper for a page, a dull
thud for something that lands, quiet wind outside. All are heard equally loud, far below the voice, and there is one every five
seconds or so. Tell the chat *sound effects softer*, *no sound on the big words* or *sound effects off*, or choose it in the project's
settings under **How videos are made**. Every recording is free to use in any video; `assets/sounds/soft/CREDITS.md` names them.

Rules that can't be switched off: nobody has a face, prophets and the best-known Companions are never drawn, and other
honoured people are only a calm dark silhouette.

The **chat** (bottom right, or **Ctrl+J**) sits beside your work and knows what you are looking at: "scene 12, put it at night",
"copy the style of <link>", "is everything right?". Only changed scenes are drawn again.

**Instagram samples:** Instagram often blocks downloads without a login. If a Reel doesn't download:
1. Install the "Get cookies.txt LOCALLY" extension in Chrome while logged in to Instagram, and export `cookies.txt`.
2. Put it in the `secrets` folder.
3. Add `instagram_cookies: secrets/cookies.txt` to `config.yaml`.

Or simply download the Reel yourself and drop it into `1 Samples`.

## 5 · Google Drive copy

**Settings → Integrations → Google Drive → Connect**, then turn on **Copy samples and finished videos**. They are copied to
*My Drive / ClipForge / Clips|Stories / <project>*. Chaantra can only see files it created itself.
The Google Drive API has to be enabled in the same Google Cloud project as YouTube.

## 6 · Posting and learning

While Chaantra is open (also in the tray), it does this every 15 minutes, and within 20 seconds when something is waiting:

1. **Plans**: every approved video gets a posting time, from your own week or from what the channel learned.
2. **Uploads** videos up to 48 hours early with their time set, so YouTube publishes at that minute even if your PC is off by then.
   A project can also be set to upload at the posting time instead (project settings → *When videos go up*).
   **Upload now** sends one video straight away. A video that is being uploaded can't be changed or uploaded a second time.
   If a video's time passes before it could be uploaded, it gets a new one.
   If YouTube keeps a video private after its time, it is shown as a problem (see the audit note above).
3. **Checks views** at 1 h, 6 h, 24 h, 3 days and 7 days after each video goes public.
4. **Learns** for each channel: when to post, how many a day, and which lengths and kinds of moments do best, by comparing every
   video's views after one day with what is usual for that channel. It mostly posts at times that worked and now and then tries
   others. *Most posts a day* in the settings is only a ceiling.

Real patterns show up after about 10 to 20 posts per channel. **Analytics → What it learned** shows them in real views.

If the PC is turned off or something crashes in the middle of work, Chaantra notices when it opens again, frees that work and
tells you under the bell. Nothing stays "being made" for ever, and finished parts are kept.

## Folders

```
clipforge/
  chaantra_app.py        the app window, the tray icon and the uploader
  server.py              what the screens talk to (only on this computer)
  web/                   the screens
  clipforge/bots/        one file per bot
  workspace/             your data: the database, and Projects/ (change that place in Settings → Projects folder)
  secrets/               Google client + one token per channel (never share this folder)
```

## Command line (optional)

```
python -m clipforge clip "https://twitch.tv/videos/..." --project "StreamerName"
python -m clipforge write-scripts --project "Geography Stories" --topic "strange borders" --count 10
python -m clipforge scheduler --once
python -m clipforge upload 123        (one scheduled video, now)
```

## If something goes wrong

- **Not sure it all works?** Double-click **`check_this_pc.bat`**. It tests Chaantra on this computer in about two minutes, uploads
  nothing and changes nothing. The result is in `check_this_pc.txt`.
- **YouTube says "Sign in to confirm you're not a bot"**: too many downloads from your internet in a short time. Either:
  - wait a few hours;
  - add cookies: log in to YouTube in **Firefox**, then put `cookies: {from_browser: firefox}` in `config.yaml`
    (Chrome's cookies can't be read on Windows), or export a `cookies.txt` and set `cookies: {file: secrets/cookies.txt}`;
  - or download the stream yourself (e.g. with 4K Video Downloader) and paste the **file path** as the source.
- **Whisper is slow or crashes**: set `precision: balanced` (uses the small model), or `transcribe: device: cpu`.
- **"OpenCLIP unavailable"**: the app falls back to a simpler visual match. Run `setup.bat` again with internet on
  (it downloads the model the first time).
- **Wrong layout**: set it in the project's settings under **How clips look**. For the facecam layout you can also give the facecam box.
- **Login expired**: **Publishing → Channels → Connect again** (see the 7-day note above). The videos wait and go up afterwards.
