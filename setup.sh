#!/bin/bash
# One-command setup for the edit-engine kit on an Apple-silicon Mac. Safe to re-run: `make update` runs it after
# every pull, and it skips whatever has not changed (pip only when pyproject.toml or constraints.txt changed, npm only when
# remotion/package-lock.json changed). SKIP_VOICE=1 ./setup.sh leaves out demucs (voice isolation, ~1 GB of torch).
set -euo pipefail
cd "$(dirname "$0")"

say() { printf '\n==> %s\n' "$*"; }
die() { printf '\nSetup stopped: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = Darwin ] && [ "$(uname -m)" = arm64 ] || die "this kit needs an Apple-silicon Mac (M1 or later)."

# Xcode command line tools: git, and swiftc for the Apple Vision cut-outs (words behind the subject, mattes)
if ! xcode-select -p >/dev/null 2>&1; then
  xcode-select --install >/dev/null 2>&1 || true
  die "installing the Xcode command line tools (a window opened). When it finishes, run ./setup.sh again."
fi

# Homebrew and the command-line tools the engine calls
if ! command -v brew >/dev/null 2>&1 && [ -x /opt/homebrew/bin/brew ]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
fi
command -v brew >/dev/null 2>&1 || die "install Homebrew first (https://brew.sh), then run ./setup.sh again."
need=()
command -v python3.12 >/dev/null 2>&1 || [ -x "$(brew --prefix)/opt/python@3.12/bin/python3.12" ] || need+=(python@3.12)
command -v ffmpeg >/dev/null 2>&1 || need+=(ffmpeg)
command -v node >/dev/null 2>&1 || need+=(node)
command -v yt-dlp >/dev/null 2>&1 || need+=(yt-dlp)
command -v deno >/dev/null 2>&1 || need+=(deno)  # yt-dlp needs a JavaScript runtime for YouTube
if [ ${#need[@]} -gt 0 ]; then
  say "brew install ${need[*]}"
  brew install "${need[@]}"
fi
node_major=$(node -p 'process.versions.node.split(".")[0]')
[ "$node_major" -ge 20 ] || die "Node $node_major is too old for Remotion here (need 20+): brew upgrade node"

PY=$(command -v python3.12 || echo "$(brew --prefix)/opt/python@3.12/bin/python3.12")

# Python venv + packages (re-installed only when pyproject.toml or the extras change)
if [ ! -x .venv/bin/python ]; then
  say "Creating the Python venv (.venv)"
  "$PY" -m venv .venv
fi
extras="dev,whisper"
[ "${SKIP_VOICE:-0}" = 1 ] || extras="$extras,voice"
stamp="$(cat pyproject.toml constraints.txt | shasum -a 256 | cut -c1-16) $extras"
if [ "$(cat .venv/.kit-installed 2>/dev/null)" != "$stamp" ]; then
  say "Installing Python packages ($extras); the first time takes a few minutes"
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q -e ".[$extras]" -c constraints.txt
  echo "$stamp" > .venv/.kit-installed
else
  echo "Python packages: up to date"
fi

# Remotion (the renderer), re-installed only when its lockfile changes
lock="$(shasum -a 256 remotion/package-lock.json | cut -c1-16)"
if [ "$(cat remotion/node_modules/.kit-lock 2>/dev/null)" != "$lock" ]; then
  say "Installing Remotion (npm ci)"
  (cd remotion && npm ci --no-fund --no-audit)
  echo "$lock" > remotion/node_modules/.kit-lock
else
  echo "Remotion: up to date"
fi

# .env: your own settings (git-ignored)
if [ ! -f .env ]; then
  cp .env.example .env
  say "Created .env from .env.example"
fi
if ! grep -q '^GEMINI_API_KEY=..' .env; then
  echo
  echo "Next: put your Gemini API key in .env (GEMINI_API_KEY=...). Get one at https://aistudio.google.com/apikey"
  echo "Without a key, edits still render, with simpler offline choices."
fi

say "Setup done. Check it works with:  make demo   (renders output/demo-corporate_dystopia.mp4)"
