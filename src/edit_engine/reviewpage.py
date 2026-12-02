"""Ratings that survive a refresh on the output/**/review.html pages.

The review pages are written by throwaway scripts in each session, and their old radio buttons kept
nothing: a reload wiped every rating. `add_ratings` swaps those for love / ok / no buttons plus a note
per edit, saved in the browser's localStorage on every click, and a bar with Copy (text to paste into a
chat) and Save (a ratings-<folder>.txt download). Idempotent: run it again after a page is rewritten.

    .venv/bin/python -m edit_engine.reviewpage output/        # every review.html under output/
    .venv/bin/python -m edit_engine.reviewpage serve output/  # http://127.0.0.1:8780/<folder>/review.html
    .venv/bin/python -m edit_engine.reviewpage pending output/  # output/pending/review.html: every unrated render

`pending` (pendingpage.py) is the one page for everything not yet rated; the server rebuilds it whenever it is
loaded, so renders other sessions finish show up on a reload.

Served that way, every click is also written to <folder>/ratings.json (and appended to
work/feedback/review_ratings.jsonl), so sessions can read the ratings without the user pasting them.
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import get_settings

log = logging.getLogger(__name__)

START, END = "<!-- ee-ratings:start -->", "<!-- ee-ratings:end -->"

SNIPPET = START + r"""
<style>
.ee-rate{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:8px 12px 12px;font-size:13px}
.ee-rate button{font:inherit;padding:4px 12px;border-radius:999px;border:1px solid #555;background:transparent;
  color:inherit;cursor:pointer}
.ee-rate button[aria-pressed=true][data-r=love]{background:#276b43;border-color:#276b43}
.ee-rate button[aria-pressed=true][data-r=ok]{background:#6b6b2f;border-color:#6b6b2f}
.ee-rate button[aria-pressed=true][data-r=no]{background:#8a3434;border-color:#8a3434}
.ee-rate textarea{flex:1 1 100%;min-height:2.6em;font:inherit;font-size:12.5px;background:#0006;color:inherit;
  border:1px solid #444;border-radius:6px;padding:4px 6px;resize:vertical}
#ee-overall{max-width:1180px;margin:0 auto;padding:8px 24px 96px;box-sizing:border-box}
#ee-overall h2{font-size:16px;margin:0 0 8px}
#ee-overall textarea{width:100%;min-height:9em;box-sizing:border-box;font:14px/1.5 -apple-system,sans-serif;
  background:#0006;color:inherit;border:1px solid #555;border-radius:8px;padding:10px;resize:vertical}
#ee-bar{position:fixed;right:16px;bottom:16px;z-index:99;display:flex;gap:8px;align-items:center;
  background:#000d;color:#eee;border:1px solid #444;border-radius:10px;padding:8px 10px;font:13px -apple-system,sans-serif}
#ee-bar button{font:inherit;padding:4px 10px;border-radius:6px;border:1px solid #666;background:#222;color:#eee;cursor:pointer}
</style>
<script>
(() => {
  const parts = decodeURIComponent(location.pathname).split('/').filter(Boolean);
  const out = parts.lastIndexOf('output');
  const rel = location.protocol.startsWith('http') ? parts.slice(0, -1)
    : out >= 0 ? parts.slice(out + 1, -1) : parts.slice(-2, -1);
  const folder = rel.join('/') || 'review';
  const KEY = 'ee-ratings:' + folder;
  let data = {};
  try { data = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) {}
  const served = location.protocol.startsWith('http');
  let timer = 0, onDisk = false;
  const post = () => fetch('ratings', {method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({folder, ratings: data})}).then(r => { onDisk = r.ok; count(); }).catch(() => { onDisk = false; count(); });
  const save = () => {
    try { localStorage.setItem(KEY, JSON.stringify(data)); } catch (e) {}
    if (served) { clearTimeout(timer); timer = setTimeout(post, 400); }
    count();
  };
  const videos = [...document.querySelectorAll('video')];
  const build = () => videos.forEach((v, i) => {
    const src = v.getAttribute('src') || ('#' + (i + 1));
    const box = v.closest('article, .card') || v.parentElement;
    box.querySelectorAll('.rate').forEach(el => el.remove());
    const row = document.createElement('div');
    row.className = 'ee-rate';
    const cur = data[src] || {};
    for (const r of ['love', 'ok', 'no']) {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = r; b.dataset.r = r;
      b.setAttribute('aria-pressed', String(cur.r === r));
      b.onclick = () => {
        const d = data[src] = data[src] || {};
        d.r = d.r === r ? '' : r; d.t = new Date().toISOString();
        row.querySelectorAll('button').forEach(x => x.setAttribute('aria-pressed', String(x.dataset.r === d.r)));
        save();
      };
      row.appendChild(b);
    }
    const note = document.createElement('textarea');
    note.placeholder = 'note (optional)'; note.value = cur.note || '';
    note.oninput = () => { const d = data[src] = data[src] || {}; d.note = note.value; d.t = new Date().toISOString(); save(); };
    row.appendChild(note);
    box.appendChild(row);
  });
  const text = () => {
    const lines = ['Ratings for output review page: ' + folder + ' (' + new Date().toLocaleString() + ')'];
    videos.forEach((v, i) => {
      const src = v.getAttribute('src') || ('#' + (i + 1)); const d = data[src] || {};
      lines.push((i + 1) + '. ' + src + ': ' + (d.r || 'unrated') + (d.note ? ' | ' + d.note.replace(/\s+/g, ' ') : ''));
    });
    if ((data._overall || {}).note) lines.push('Overall: ' + data._overall.note.trim());
    return lines.join('\n') + '\n';
  };
  const bar = document.createElement('div'); bar.id = 'ee-bar';
  const n = document.createElement('span');
  const copy = document.createElement('button'); copy.type = 'button'; copy.textContent = 'Copy';
  copy.onclick = async () => {
    try { await navigator.clipboard.writeText(text()); copy.textContent = 'Copied'; }
    catch (e) { prompt('Copy these ratings:', text()); }
    setTimeout(() => copy.textContent = 'Copy', 1500);
  };
  const dl = document.createElement('button'); dl.type = 'button'; dl.textContent = 'Save';
  dl.onclick = () => {
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text()], {type: 'text/plain'}));
    a.download = 'ratings-' + folder.replace(/\//g, '-') + '.txt'; a.click();
  };
  bar.append(n, copy, dl); document.body.appendChild(bar);
  function count() {
    const k = videos.filter((v, i) => (data[v.getAttribute('src') || ('#' + (i + 1))] || {}).r).length;
    n.textContent = k + '/' + videos.length + ' rated · ' + (onDisk ? 'saved to disk' : 'saved in this browser');
  }
  // Served by `python -m edit_engine.reviewpage serve`: ratings.json on disk wins per edit when it is newer.
  const overall = () => {
    const sec = document.createElement('section'); sec.id = 'ee-overall';
    const h = document.createElement('h2'); h.textContent = 'Your feedback on this set';
    const ta = document.createElement('textarea');
    ta.placeholder = 'Anything: which ones work, what to change, which look you prefer overall...';
    ta.value = (data._overall || {}).note || '';
    ta.oninput = () => { data._overall = {note: ta.value, t: new Date().toISOString()}; save(); };
    sec.append(h, ta);
    const m = document.querySelector('main, .grid');
    if (m) m.after(sec); else document.body.appendChild(sec);
  };
  const start = () => { build(); overall(); count(); };
  if (!served) return start();
  fetch('ratings.json', {cache: 'no-store'}).then(r => r.ok ? r.json() : {}).then(disk => {
    for (const [src, d] of Object.entries(disk.ratings || {}))
      if (!data[src] || (d.t || '') > (data[src].t || '')) data[src] = d;
    onDisk = true;
  }).catch(() => {}).finally(start);
})();
</script>
""" + END

_OLD_BLOCK = re.compile(re.escape(START) + r".*?" + re.escape(END), re.S)
_OLD_RADIOS = re.compile(r"<div class=\"?rate\"?>\s*Rating:.*?</div>", re.S)


def add_ratings(html: str) -> str:
    """Return the page with the old radio rows removed and exactly one ratings snippet."""
    html = _OLD_BLOCK.sub("", html)
    html = _OLD_RADIOS.sub("", html)
    i = html.lower().rfind("</body>")
    return html[:i] + SNIPPET + html[i:] if i >= 0 else html + SNIPPET


def save_ratings(page_dir: Path, body: dict, feedback_dir: Path) -> Path:
    """Write a page's full ratings state next to it and append the change to the feedback log."""
    ratings = body.get("ratings") if isinstance(body.get("ratings"), dict) else {}
    rec = {"saved": time.strftime("%Y-%m-%d %H:%M:%S"), "folder": str(body.get("folder", page_dir.name)),
           "ratings": ratings}
    out = page_dir / "ratings.json"
    out.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    feedback_dir.mkdir(parents=True, exist_ok=True)
    with (feedback_dir / "review_ratings.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    if any("note" in v for v in ratings.values() if isinstance(v, dict)):
        try:  # a note marked "for all edits" is a rule for the whole engine at once (userrules.py)
            from .userrules import sync

            sync(fetch=False, quiet=True)
        except Exception as exc:  # noqa: BLE001 - saving the rating never fails on this
            log.warning("user rules not synced: %s", exc)
    return out


def serve(root: Path, port: int = 8780) -> None:
    """Serve `root` (output/) on localhost: videos with Range support, POST <dir>/ratings -> <dir>/ratings.json."""
    root = root.resolve()
    feedback_dir = get_settings().work_dir / "feedback"

    import threading

    lock, last = threading.Lock(), [0.0]

    def refresh_pending() -> None:  # the pending page lists what is on disk now (at most one rebuild per 15 s)
        from .pendingpage import build

        with lock:
            if time.time() - last[0] < 15:
                return
            try:
                build(root)
            except Exception as exc:  # a stale page beats no page
                print(f"pending page rebuild failed: {exc}", flush=True)
            last[0] = time.time()

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(root), **kw)

        def do_GET(self):  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path in ("/", "/review.html", "/pending", "/pending/"):  # the root is the pending page
                self.send_response(302)
                self.send_header("Location", "/pending/review.html")
                self.end_headers()
                return
            if path == "/pending/review.html":
                refresh_pending()
            super().do_GET()

        def do_POST(self):  # noqa: N802
            rel = self.path.split("?", 1)[0]
            page_dir = (root / rel.lstrip("/")).parent.resolve()
            if not rel.endswith("/ratings") or root not in (page_dir, *page_dir.parents) or not page_dir.is_dir():
                self.send_error(404)
                return
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except (ValueError, json.JSONDecodeError):
                self.send_error(400)
                return
            save_ratings(page_dir, body, feedback_dir)
            self.send_response(204)
            self.end_headers()

        def send_head(self):  # Range support: Safari will not play <video> without it
            rng = self.headers.get("Range", "")
            path = Path(self.translate_path(self.path))
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
            if not m or not path.is_file():
                return super().send_head()
            size = path.stat().st_size
            a, b = m.groups()
            start = int(a) if a else max(0, size - int(b or 0))
            end = min(int(b), size - 1) if a and b else size - 1
            if start > end or start >= size:
                self.send_error(416)
                return None
            f = path.open("rb")
            f.seek(start)
            self.send_response(206)
            self.send_header("Content-Type", self.guess_type(str(path)))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()
            self._remaining = end - start + 1
            return f

        def copyfile(self, source, outputfile):
            left = getattr(self, "_remaining", None)
            if left is None:
                return super().copyfile(source, outputfile)
            try:
                while left > 0:
                    chunk = source.read(min(1 << 16, left))
                    if not chunk:
                        break
                    outputfile.write(chunk)
                    left -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass
            finally:
                self._remaining = None

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

        def log_message(self, *a):  # quiet
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"review pages: http://127.0.0.1:{port}/  (everything unrated: /pending/; ratings -> <folder>/ratings.json)",
          flush=True)
    srv.serve_forever()


def main(argv: list[str]) -> int:
    if argv[:1] == ["serve"]:
        rest = argv[1:]
        port = int(rest[rest.index("--port") + 1]) if "--port" in rest else 8780
        dirs = [a for a in rest if not a.startswith("--") and not a.isdigit()]
        serve(Path(dirs[0]) if dirs else Path("output"), port)
        return 0
    if argv[:1] == ["pending"]:
        from .pendingpage import build

        page, todo, done = build(Path(argv[1]) if len(argv) > 1 else Path("output"))
        print(f"{page}: {todo} pending, {done} rated here")
        return 0
    paths = [Path(a) for a in argv] or [Path("output")]
    pages = [p for a in paths for p in ([a] if a.is_file() else sorted(a.rglob("review.html")))]
    for p in pages:
        p.write_text(add_ratings(p.read_text(encoding="utf-8")), encoding="utf-8")
        print(p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
