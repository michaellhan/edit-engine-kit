# edit-engine kit

Michael's automated TikTok edit maker, set up to run on your own computer (Windows or Mac). You give it a topic,
footage and a song. It gives you a finished 1080x1920 edit cut to the beat, with the grade, captions and effects
done. No CapCut.

The code decides the timing (beats, drops, cut frames). Gemini makes the creative choices (which shots, which
order, the hook). The defaults come from Michael's ratings of ~200 edits: the taste rules in `CLAUDE.md`, the song
ratings in `src/edit_engine/music_catalog.json`, and the playbooks in `work/presets/`.

## What you need

- A **Windows 10/11 PC (64-bit, x64)** or an **Apple-silicon Mac** (M1 or later, macOS 14+). 16 GB of memory is
  comfortable; 8 GB works for previews.
- About **15 GB free** disk (tools ~5 GB, plus your footage).
- A **Gemini API key** of your own: https://aistudio.google.com/apikey. An edit usually costs well under $1 in
  Gemini calls. The kit caps your spend at an estimated $5 a day (`.env`, `EDIT_ENGINE_GEMINI_DAILY_USD`).
- Recommended: **Claude Code** (https://claude.com/claude-code). It's how Michael makes most edits (see below).

## Setup on Windows (once, ~15 minutes)

1. Install Git if you don't have it. In PowerShell:

   ```powershell
   winget install --id Git.Git -e
   ```

   Then close PowerShell and open a new one.

2. Accept the GitHub invite Michael sent you, then clone the repo (Git asks you to sign in to GitHub the first
   time):

   ```powershell
   git clone https://github.com/michaellhan/edit-engine-kit.git $HOME\edit-engine-kit
   cd $HOME\edit-engine-kit
   ```

3. Run the setup. It installs Python 3.12, FFmpeg, Node.js, yt-dlp and Deno with winget, then a Python venv, the
   Remotion renderer and the speech-to-text engine. Click Yes if Windows asks for permission to install.

   ```powershell
   powershell -ExecutionPolicy Bypass -File setup.ps1
   ```

   If it stops and says a tool "is not on PATH yet", close PowerShell, open a new one, `cd $HOME\edit-engine-kit`
   and run the same line again.

4. Put your Gemini key in `.env` (setup created it; `notepad .env`):

   ```
   GEMINI_API_KEY=your-key-here
   ```

5. **Open a new PowerShell window** (so it picks up the settings setup made), then check it works. This renders a
   short test edit from synthetic footage to `output\`:

   ```powershell
   cd $HOME\edit-engine-kit
   .venv\bin\edit-engine demo
   ```

## Setup on a Mac (once, ~10 minutes)

```bash
git clone https://github.com/michaellhan/edit-engine-kit.git ~/edit-engine-kit
cd ~/edit-engine-kit && ./setup.sh     # Homebrew tools, venv, Remotion, speech-to-text
```

Put your Gemini key in `.env` (`GEMINI_API_KEY=...`), then `make demo`. If setup asks for the Xcode command line
tools, let them install, then run `./setup.sh` again.

On both: the first real render downloads Remotion's headless Chrome (~100 MB). The first transcription downloads
the whisper model (~1.6 GB). Both happen only once.

## Making an edit

### The easy way: Claude Code

Open the folder in Claude Code and say what you want, for example *"make a hype edit of Anthony Edwards' best
dunks"*. `CLAUDE.md` teaches Claude the whole engine and Michael's taste rules. Claude downloads the footage, picks
a song that fits the edit type, writes the edit and renders it. Then tell it what to change.

### By hand

The commands below work the same in PowerShell on Windows (`.venv\bin\...` with backslashes is fine too) and in a
Mac terminal.

1. Make a project folder with footage and a song:

   ```bash
   mkdir assets/edwards/footage, assets/edwards/music    # Mac: mkdir -p assets/edwards/footage assets/edwards/music
   yt-dlp -S res,fps --write-info-json -o "assets/edwards/footage/%(title).80s.%(ext)s" "<youtube url>"
   ```

2. Pick a song that fits the edit type (hype, aura, sad, rage...). The catalog ranks songs by fit and by Michael's
   by-ear ratings:

   ```bash
   .venv/bin/python -m edit_engine.musiccatalog suggest "Anthony Edwards hype dunks"
   ```

   Download your pick into `music/`, named by its catalog stem (the first column):

   ```bash
   yt-dlp -x --audio-format wav -o "assets/edwards/music/<stem>.%(ext)s" "ytsearch1:<artist> <title> audio"
   ```

3. Make the edit. Add `--scale 1` for the full-quality 1080x1920 file to post (the default is a faster
   half-size preview):

   ```bash
   .venv/bin/edit-engine create assets/edwards --topic "Anthony Edwards" --style nba --scale 1
   ```

   Your own opening clip (someone talking, then the drop hits on the cut):
   `--intro assets/edwards/footage/presser.mp4@12.5-21`

The finished edit lands in `output/`. Other useful commands:

| Command | What it does |
|---|---|
| `.venv/bin/edit-engine styles` | the looks (nba, anime, palantir, sakuga_cut, switch_up...) |
| `.venv/bin/python -m edit_engine.niches list` | 60 TikTok edit niches ranked from real view counts, each with a brief |
| `.venv/bin/edit-engine ref-music assets/X <tiktok url>` | takes the exact song of an edit you like, drop marked |
| `.venv/bin/edit-engine story assets/X/story/NAME.json` | a hand-written storyline edit (movie dialogue, then the drop); docs/STORY_FORMATS.md |
| `.venv/bin/edit-engine verify output/x.mp4` | checks a finished file decodes cleanly |
| `.venv/bin/python -m edit_engine.reviewpage serve output/` | rate your edits at http://127.0.0.1:8780/; a note "for all edits" becomes a rule |

## Getting updates

Michael's improvements reach this repo automatically. To get them:

- Windows: `powershell -ExecutionPolicy Bypass -File setup.ps1 -Update`
- Mac: `make update`

It pulls, then reinstalls only what changed. Your `.env`, `assets/`, `work/` and `output/` are never touched.
If you changed engine files yourself, git may stop with a conflict. `git stash` your changes, then update again.

## Windows notes

- Speech-to-text runs on the CPU on Windows, so the first transcription of a long clip takes a while (each file is
  transcribed once, then cached). With an NVIDIA GPU and CUDA 12 + cuDNN 9 installed, put
  `EDIT_ENGINE_WHISPER_DEVICE=cuda` in `.env`.
- Two Mac-only effects fall back: giant caption words show in front of the person instead of behind them, and the
  silhouette-window / double-exposure treatments aren't available. Everything else is the same.
- If YouTube asks you to sign in, add `--cookies-from-browser firefox` (or `edge`) to the yt-dlp command. yt-dlp
  usually can't read Chrome's cookies on Windows.

## Posting tips

- Edits are already full-screen 9:16 at 1080x1920. Post the `--scale 1` file, not the preview.
- TikTok can mute or flag copyrighted songs. Check each post a few minutes after it goes up.
- Pick one niche and post consistently (`python -m edit_engine.niches show <id>` has the brief and the footage to
  look for). Nobody has measured how these edits do on TikTok yet, so your numbers are the first real test.

## What's Michael-only (inactive here)

`KIT.json` switches this copy to standalone, so everything runs on your computer. Some code and docs still mention
Michael's setup: a Mac mini that runs his jobs (`remote.py`, `remotejob.py`), his edits website and rerender queue
(`site*.py`, `queue*.py`, `pendingpage.py`), and footage cleanup (`assetclean.py`). They do nothing here.

## If something goes wrong

- Tests: `.venv/bin/python -m pytest -q` (Mac: `make test`), ~3 minutes.
- A job that says it waits for "the mini" means `KIT.json` is missing: run `git checkout KIT.json`.
- Windows says "running scripts is disabled": run setup with `powershell -ExecutionPolicy Bypass -File setup.ps1`,
  exactly as written above.
- Renders are slow on 8 GB machines. Use the preview scale while trying ideas, then render once with `--scale 1`.
- Ask Michael, or ask Claude Code in this folder. It can read the engine's code and docs.
