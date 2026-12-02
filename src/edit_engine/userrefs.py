"""The user's own reference edits: taste ground truth.

`assets/references/links.txt`: one URL per line, optional " | note" (what is good or bad about it); "BAD" in
the note marks an edit the user dislikes (a negative example); lines starting with # are comments.
`sync()` downloads new links with yt-dlp into `assets/references/user/` and writes `user.json`
(file, url, note, bad). Good user references outrank view-count references everywhere (study, critic);
their notes are direct creative feedback; BAD ones are studied as what to avoid.
"""

from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

from .config import get_settings

log = logging.getLogger(__name__)
VIDEO_EXT = {".mp4", ".webm", ".mkv", ".mov"}


@dataclass
class UserRef:
    url: str
    note: str
    bad: bool
    file: str = ""


def refs_root() -> Path:
    return get_settings().assets_dir / "references"


def parse_links(path: Path) -> list[UserRef]:
    out: list[UserRef] = []
    if not path.exists():
        return out
    for raw in path.read_text().splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        url, _, note = line.partition("|")
        url, note = url.strip(), note.strip()
        if not re.match(r"https?://", url):
            continue
        out.append(UserRef(url=url, note=note, bad=bool(re.search(r"\bBAD\b", note))))
    return out


def _slug(url: str) -> str:
    m = re.search(r"/video/(\d+)", url) or re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{6,})", url)
    return m.group(1) if m else re.sub(r"\W+", "_", url)[-40:]


def download(url: str, dest: Path) -> Path | None:
    """The video at `url` in `dest` as `<slug>.mp4` (+ .info.json), downloaded once."""
    slug = _slug(url)
    have = [p for p in dest.glob(f"{slug}.*") if p.suffix in VIDEO_EXT]
    ytdlp = shutil.which("yt-dlp")
    if not have and ytdlp:
        dest.mkdir(parents=True, exist_ok=True)
        try:
            subprocess.run([ytdlp, "-q", "--no-warnings", "-f", "bv*[height<=1920]+ba/b", "--merge-output-format",
                            "mp4", "--write-info-json", "-o", str(dest / f"{slug}.%(ext)s"), "--", url],
                           check=True, timeout=300, capture_output=True)
        except (subprocess.SubprocessError, OSError) as exc:
            log.warning("could not download %s: %s", url, exc)
        have = [p for p in dest.glob(f"{slug}.*") if p.suffix in VIDEO_EXT]
    return have[0] if have else None


def sync(root: Path | None = None) -> list[UserRef]:
    """Download any new links; returns all user references (with local files where available)."""
    root = root or refs_root()
    refs = parse_links(root / "links.txt")
    dest = root / "user"
    if refs:
        dest.mkdir(parents=True, exist_ok=True)
    for r in refs:
        f = download(r.url, dest)
        r.file = str(f) if f else ""
    if refs:
        (dest / "user.json").write_text(json.dumps([asdict(r) for r in refs], indent=1))
    return refs


def notes_text(refs: list[UserRef]) -> str:
    lines = []
    for r in refs:
        if r.note:
            kind = "DISLIKED" if r.bad else "liked"
            lines.append(f"- The user {kind} an edit ({Path(r.file).stem if r.file else r.url}): {r.note}")
    return "\n".join(lines)
