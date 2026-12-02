# edit-engine kit

Michael's automated TikTok edit maker, set up to run on your own Mac. You give it a topic, footage and a song. It
gives you a finished 1080x1920 edit cut to the beat, with the grade, captions and effects done. No CapCut.

The code decides the timing (beats, drops, cut frames). Gemini makes the creative choices (which shots, which
order, the hook). The defaults come from Michael's ratings of ~200 edits: the taste rules in `CLAUDE.md`, the song
ratings in `src/edit_engine/music_catalog.json`, and the playbooks in `work/presets/`.

## What you need

- An **Apple-silicon Mac** (M1 or later) on macOS 14+. 16 GB of memory is comfortable; 8 GB works for previews.
- About **15 GB free** disk (tools ~4 GB, plus your footage).
- A **Gemini API key** of your own: https://aistudio.google.com/apikey. An edit usually costs well under $1 in
  Gemini calls. The kit caps your spend at an estimated $5 a day (`.env`, `EDIT_ENGINE_GEMINI_DAILY_USD`).
- Recommended: **Claude Code** (https://claude.com/claude-code). It's how Michael makes most edits (see below).

## Setup (once, ~10 minutes)

1. Accept the GitHub invite Michael sent you, then clone the repo:

   ```bash
   git clone https://github.com/michaellhan/edit-engine-kit.git ~/edit-engine-kit
   ```

2. Run the setup. It installs Homebrew packages (python 3.12, ffmpeg, node, yt-dlp), a Python venv, the Remotion
   renderer and the speech-to-text model. If it asks for the Xcode command line tools, let them install, then run
   it again.

   ```bash
   cd ~/edit-engine-kit && ./setup.sh
   ```

3. Put your Gemini key in `.env` (setup created it):

   ```
   GEMINI_API_KEY=your-key-here
   ```

4. Check it works. This renders a short test edit from synthetic footage to `output/`:

   ```bash
   make demo
   ```

The first real render downloads Remotion's headless Chrome (~100 MB). The first transcription downloads the
whisper model (~1.6 GB). Both happen only once.

## Making an edit

### The easy way: Claude Code

Open the folder in Claude Code and say what you want, for example *"make a hype edit of Anthony Edwards' best
dunks"*. `CLAUDE.md` teaches Claude the whole engine and Michael's taste rules. Claude downloads the footage, picks
a song that fits the edit type, writes the edit and renders it. Then tell it what to change.

### By hand

1. Make a project folder with footage and a song:

   ```bash
   mkdir -p assets/edwards/footage assets/edwards/music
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

```bash
make update
```

It pulls, then reinstalls only what changed. Your `.env`, `assets/`, `work/` and `output/` are never touched.
If you changed engine files yourself, git may stop with a conflict. `git stash` your changes, then run
`make update` again.

## Posting tips

- Edits are already full-screen 9:16 at 1080x1920. Post the `--scale 1` file, not the preview.
- TikTok can mute or flag copyrighted songs. Check each post a few minutes after it goes up.
- Pick one niche and post consistently (`python -m edit_engine.niches show <id>` has the brief and the footage to
  look for). Nobody has measured how these edits do on TikTok yet, so your numbers are the first real test.

## What's Michael-only (inactive here)

`KIT.json` switches this copy to standalone, so everything runs on your Mac. Some code and docs still mention
Michael's setup: a Mac mini that runs his jobs (`remote.py`, `remotejob.py`), his edits website and rerender queue
(`site*.py`, `queue*.py`, `pendingpage.py`), and footage cleanup (`assetclean.py`). They do nothing here.

## If something goes wrong

- `make test` runs the offline test suite (~2 minutes).
- A job that says it waits for "the mini" means `KIT.json` is missing: run `git checkout KIT.json`.
- Renders are slow on 8 GB Macs. Use the preview scale while trying ideas, then render once with `--scale 1`.
- Ask Michael, or ask Claude Code in this folder. It can read the engine's code and docs.
