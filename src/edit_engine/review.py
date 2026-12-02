"""Minimal review page: watch candidates side by side (optionally next to references), pick a favourite,
type notes. `edit-engine review <job>` serves it on localhost; feedback is appended to
work/feedback/<project>.jsonl (fed to the director on later jobs) and the job's feedback.json."""

from __future__ import annotations

import html
import json
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import get_settings

PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Review: {title}</title>
<style>
:root {{ color-scheme: dark; }}
body {{ font: 14px/1.4 -apple-system, system-ui, sans-serif; margin: 0; background: #0d0f12; color: #e6e8eb; }}
header {{ padding: 14px 20px; border-bottom: 1px solid #23272e; display: flex; gap: 16px; align-items: baseline; }}
h1 {{ font-size: 16px; margin: 0; }}
.row {{ display: flex; gap: 18px; padding: 18px 20px; overflow-x: auto; }}
.card {{ flex: 0 0 300px; background: #15181d; border: 1px solid #23272e; border-radius: 10px; padding: 10px; }}
.card.ref {{ opacity: .9; border-style: dashed; }}
video {{ width: 100%; aspect-ratio: 9/16; background: #000; border-radius: 6px; }}
.name {{ font-weight: 600; margin: 8px 0 2px; }}
.meta {{ color: #9aa3ad; font-size: 12px; }}
details {{ margin-top: 6px; color: #9aa3ad; font-size: 12px; }}
label.pick {{ display: block; margin-top: 8px; cursor: pointer; }}
form {{ padding: 0 20px 24px; max-width: 980px; }}
textarea {{ width: 100%; height: 110px; background: #15181d; color: inherit; border: 1px solid #2d333b;
  border-radius: 8px; padding: 10px; font: inherit; }}
button {{ margin-top: 10px; padding: 8px 16px; border-radius: 8px; border: 0; background: #2563eb; color: white;
  font-weight: 600; cursor: pointer; }}
#status {{ margin-left: 12px; color: #9aa3ad; }}
.controls {{ padding: 0 20px 6px; color: #9aa3ad; }}
</style></head><body>
<header><h1>{title}</h1><span class="meta">{subtitle}</span></header>
<div class="controls"><button type="button" onclick="playAll()">Play all from start</button></div>
<div class="row">{cards}</div>
<form id="fb" onsubmit="return send(event)">
  <div class="meta">Pick a favourite above, then say what works and what doesn't (hook, music, quotes, pacing,
  effects, text, ending). This is remembered for the next edits, and your favourite is the ground truth the
  automatic judge is calibrated against.</div>
  <textarea name="note" placeholder="e.g. 2 has the best hook but the drop is weak; captions too big; more Karp"></textarea>
  <button>Save feedback</button><span id="status"></span>
</form>
<script>
function playAll() {{ document.querySelectorAll('video').forEach(v => {{ v.currentTime = 0; v.play(); }}); }}
async function send(e) {{
  e.preventDefault();
  const fav = document.querySelector('input[name=fav]:checked');
  const body = {{favourite: fav ? fav.value : null, note: e.target.note.value}};
  const r = await fetch('feedback', {{method: 'POST', headers: {{'Content-Type': 'application/json'}},
    body: JSON.stringify(body)}});
  document.getElementById('status').textContent = r.ok ? 'Saved.' : 'Could not save (is the review server running?)';
  return false;
}}
</script></body></html>"""

CARD = """<div class="card{cls}"><video src="{src}" controls playsinline preload="metadata"></video>
<div class="name">{name}</div><div class="meta">{meta}</div>{details}{pick}</div>"""


def latest_favourite(job: Path) -> str | None:
    """The user's most recent favourite for this job (feedback.json is a list of saved records, newest last)."""
    fb = job / "feedback.json"
    try:
        items = json.loads(fb.read_text()) if fb.exists() else []
    except (OSError, ValueError):
        return None
    if isinstance(items, dict):
        items = [items]
    return next((r.get("favourite") for r in reversed(items) if isinstance(r, dict) and r.get("favourite")), None)


def write_review_page(job: Path, project: str, built: list[dict], refs: list[Path] | None = None) -> Path:
    cards = []
    for b in built:
        if not b.get("video"):
            continue
        plan, d = b["plan"], b["design"]
        rel = Path(b["video"]).relative_to(job)
        meta = f"{plan.duration_frames / plan.fps:.1f} s · {len(plan.clips)} shots · {html.escape(d.music_id)}"
        details = (f"<details><summary>design</summary><p><b>Concept:</b> {html.escape(d.concept)}</p>"
                   f"<p><b>Hook:</b> {html.escape(d.hook_strategy)}</p>"
                   f"<p><b>Why:</b> {html.escape(d.why_it_works)}</p>"
                   f"<p><b>Notes:</b> {html.escape('; '.join(plan.meta.notes[3:]))}</p></details>")
        pick = f'<label class="pick"><input type="radio" name="fav" value="{html.escape(b["name"])}"> favourite</label>'
        cards.append(CARD.format(cls="", src=html.escape(str(rel)), name=html.escape(b["name"]), meta=meta,
                                 details=details, pick=pick))
    for r in refs or []:
        cards.append(CARD.format(cls=" ref", src=html.escape(str(r)), name="reference: " + html.escape(r.stem),
                                 meta="", details="", pick=""))
    page = PAGE.format(title=html.escape(f"{project} — {job.name}"), subtitle="candidates", cards="".join(cards))
    out = job / "review.html"
    out.write_text(page)
    (job / "review.json").write_text(json.dumps({"project": project}))
    return out


def serve(job: Path, port: int = 8765) -> None:
    project = json.loads((job / "review.json").read_text()).get("project", "default") if (job / "review.json").exists() \
        else "default"
    fb_dir = get_settings().work_dir / "feedback"

    class Handler(SimpleHTTPRequestHandler):
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(job), **kw)

        def do_POST(self):  # noqa: N802
            if not self.path.endswith("/feedback"):
                self.send_error(404)
                return
            n = int(self.headers.get("Content-Length", 0))
            try:
                d = json.loads(self.rfile.read(n) or b"{}")
            except json.JSONDecodeError:
                self.send_error(400)
                return
            rec = {"date": time.strftime("%Y-%m-%d %H:%M"), "job": job.name,
                   "favourite": d.get("favourite"), "note": str(d.get("note", ""))[:4000]}
            fb_dir.mkdir(parents=True, exist_ok=True)
            with (fb_dir / f"{project}.jsonl").open("a") as f:
                f.write(json.dumps(rec) + "\n")
            hist = job / "feedback.json"
            items = json.loads(hist.read_text()) if hist.exists() else []
            items.append(rec)
            hist.write_text(json.dumps(items, indent=1))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *a):  # quiet
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"review: http://127.0.0.1:{port}/review.html  (Ctrl-C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
