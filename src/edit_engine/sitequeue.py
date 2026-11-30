"""The rerender queue at michael-han.com/edits/queue/: the user's explicit list of edits to render again.

The user adds an edit there (from the gallery or the New page, or a prompt alone for an edit that isn't on the
site), says what to change, and drags the list into the order they want. Each item counts as their explicit ask
for one rerender (CLAUDE.md "No rerenders"); work the queue top-down, skipping held items, and post what you're
doing so the page shows it. New edits never go here.

    .venv/bin/python -m edit_engine.sitequeue                  # the queue in order, with each edit's output file
    .venv/bin/python -m edit_engine.sitequeue next             # the first item to work on (exit 1 if none)
    .venv/bin/python -m edit_engine.sitequeue start QID [NOTE] # working on it (the page shows "Working" + NOTE)
    .venv/bin/python -m edit_engine.sitequeue note QID NOTE    # a progress note, status unchanged
    .venv/bin/python -m edit_engine.sitequeue done QID output/X.mp4 [NOTE]
                                                               # web copy -> website edits/v/q/, commit + push
                                                               # that folder only, item -> Finished with the video
    .venv/bin/python -m edit_engine.sitequeue fail QID NOTE    # couldn't do it: say why on the page
    .venv/bin/python -m edit_engine.sitequeue requeue QID      # back to queued (undo a start)
    .venv/bin/python -m edit_engine.sitequeue add EDIT_ID "prompt"   # queue one yourself (e.g. a fix note on a
                                                               # version the user watched); EDIT_ID - = none

Rerenders the user asks for in a Claude session go on the page too (queuetrack.py: the job adds itself, "asked in
Claude", claimed by that job so `next` never offers it).

Only items added by the user's own browsers (~/.edits/devices, as for ratings) or by edit-engine are worked; the
page is open to everyone, so an item from another browser is listed but left alone until the user confirms it.
Writes that change status need ~/.edits/engine-token (its SHA-256 is in the worker's wrangler.jsonc).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from . import sitegallery, siteratings

API = sitegallery.API
TOKEN = Path.home() / ".edits" / "engine-token"
SNAPSHOT = sitegallery.RATINGS.with_name("site_queue.json")
QUEUE_MEDIA = "v/q"  # under website/edits/
UA = {"User-Agent": "edit-engine-sitequeue/1"}  # Cloudflare's bot check answers Python's default agent with 403


# ---------- API ----------
def _request(path: str, body: dict | None = None, token: str | None = None) -> dict:
    headers = dict(UA)
    data = None
    if body is not None:
        headers["content-type"] = "application/json"
        data = json.dumps(body).encode()
    if token:
        headers["authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API + path, data=data, headers=headers, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("error", "")
        except Exception:
            msg = ""
        raise SystemExit(f"queue API {path}: HTTP {e.code} {msg}".rstrip()) from None


def _token() -> str:
    try:
        return TOKEN.read_text().strip()
    except OSError:
        raise SystemExit(f"no engine token at {TOKEN} (the worker checks its SHA-256: ENGINE_TOKEN_SHA256)") from None


def pull() -> dict:
    q = _request("/queue")
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(json.dumps(q, indent=1, ensure_ascii=False) + "\n")
    return q


def post_status(qid: str, status: str, note: str | None = None, result: dict | None = None) -> dict:
    body: dict = {"id": qid, "status": status}
    if note is not None:
        body["note"] = note
    if result is not None:
        body["result"] = result
    return _request("/queue/engine", body, token=_token())


# ---------- which items to work ----------
def mine(item: dict, owners: set[str]) -> bool:
    return item.get("by") == "engine" or item.get("by") in owners


def actionable(q: dict, owners: set[str] | None = None) -> list[dict]:
    """Queued, not held, added by the user's browsers or by edit-engine, not claimed by a Claude session's job (a
    rerender the user asked for in chat runs in that session: queuetrack.py): in the user's order."""
    owners = siteratings.owner_devices() if owners is None else owners
    return [x for x in q.get("active", []) if x.get("status") == "queued" and not x.get("hold") and not x.get("job")
            and mine(x, owners)]


def resolve(edit: str, fetch: bool = True) -> Path | None:
    """The output file behind a gallery or New-page edit id. A reviewed render moved to the mini (renderclean) is
    copied back first unless fetch=False."""
    if not edit:
        return None
    path = None
    try:
        data = json.loads(sitegallery.LINEUP.read_text())
        for e in data.get("top", []) + data.get("contestants", []):
            if e.get("id") == edit:
                path = sitegallery.OUTPUT / e["src"]
                break
    except (OSError, ValueError):
        pass
    if path is None:
        try:
            index = json.loads(sitegallery.NEW_INDEX.read_text())
            if edit in index:
                path = sitegallery.OUTPUT / index[edit]
        except (OSError, ValueError):
            pass
    if path is not None and fetch and not path.exists():
        from . import renderclean

        try:
            renderclean.restore_render(path, sitegallery.OUTPUT)
        except Exception as exc:  # noqa: BLE001 - callers handle a missing original
            print(f"(output/{path.relative_to(sitegallery.OUTPUT)} is on the mini; copying it back failed: {exc})")
    return path


def sources(out: Path | None) -> list[Path]:
    """Where an output probably came from: a story / treatment / mog spec of the same name, and the job dir that
    rendered a file of the same size (output/ holds copies of job renders)."""
    if out is None:
        return []
    root = sitegallery.ROOT
    stem = out.stem.removesuffix("-preview")
    found = [p for kind in ("story", "treatment", "avant") for p in sorted(root.glob(f"assets/*/{kind}/{stem}.json"))]
    try:
        size = out.stat().st_size
    except OSError:
        return found
    skip = {"public", "clips", "proxies", "frames", "stage"}
    jobs = root / "work" / "jobs"
    for dirpath, dirnames, filenames in os.walk(jobs):
        dirnames[:] = [d for d in dirnames if d not in skip]
        for name in filenames:
            if name.endswith(".mp4"):
                p = Path(dirpath) / name
                try:
                    if p.stat().st_size == size:
                        found.append(p.parent if p.parent != jobs else p)
                except OSError:
                    pass
    return list(dict.fromkeys(found))[:4]


# ---------- printing ----------
def _rel(p: Path) -> str:
    return str(p.relative_to(sitegallery.ROOT)) if p.is_relative_to(sitegallery.ROOT) else str(p)


def _label(item: dict) -> str:
    return item.get("title") or item.get("edit") or "(other edit: see prompt)"


def describe(item: dict, pos: int | None, owners: set[str], detail: bool = False) -> list[str]:
    state = item.get("status", "")
    flags = [state] + (["HELD"] if item.get("hold") else [])
    if item.get("via") == "claude":
        flags.append("asked in Claude" + (f", job {item['job']}" if item.get("job") else ""))
    if not mine(item, owners):
        flags.append("another browser: ignore until the user confirms")
    head = f"{pos:3}. " if pos else "     "
    lines = [f"{head}{_label(item)}  [{', '.join(flags)}]  {item.get('id')}"]
    prompt = (item.get("prompt") or "(no prompt: render again with current code)").replace("\n", " / ")
    lines.append(f"       prompt: {prompt}")
    out = resolve(item.get("edit", ""))
    if item.get("edit"):
        where = _rel(out) if out else "not found in site_edits.json / site_new_index.json"
        lines.append(f"       edit:   {item['edit']} -> {where}")
    if detail:
        for p in sources(out):
            lines.append(f"       source: {_rel(p)}")
    if item.get("note"):
        lines.append(f"       note:   {item['note']}")
    if item.get("result", {}) and item["result"].get("path"):
        lines.append(f"       result: {item['result']['path']}")
    return lines


def show(q: dict, owners: set[str] | None = None, finished: int = 5) -> None:
    owners = siteratings.owner_devices() if owners is None else owners
    active = q.get("active", [])
    if not active:
        print("  (empty)")
    for i, item in enumerate(active, 1):
        print("\n".join(describe(item, i, owners)))
    done = q.get("finished", [])[:finished]
    if done:
        print("  finished:")
        for item in done:
            print("\n".join(describe(item, None, owners)))


# ---------- done: put the new version on the page ----------
def publish(qid: str, video: Path, q: dict) -> dict:
    """Web copy (540x960 hardware encode, as the New page) + poster in website/edits/v/q/, then commit and push
    that folder only (other sessions leave unrelated work in the website repo). Files of items no longer on the
    queue page are dropped in the same commit."""
    media = sitegallery.GALLERY / QUEUE_MEDIA
    media.mkdir(parents=True, exist_ok=True)
    mp4, jpg = media / f"{qid}.mp4", media / f"{qid}.jpg"
    sitegallery.encode_new(video, mp4)
    sitegallery.poster({}, "new", mp4, jpg, sitegallery._probe_duration(mp4))
    keep = {x["id"] for x in q.get("active", []) + q.get("finished", [])} | {qid}
    for f in media.iterdir():
        if f.suffix in (".mp4", ".jpg") and f.stem not in keep:
            f.unlink()
    st = mp4.stat()
    v = f"{int(st.st_mtime) % 10**8:08d}"
    site = sitegallery.SITE
    rel = f"edits/{QUEUE_MEDIA}"
    git = lambda *a, check=True: subprocess.run(["git", "-C", str(site), *a], check=check, capture_output=True, text=True)
    git("add", "-A", "--", rel)
    if git("diff", "--cached", "--quiet", "--", rel, check=False).returncode:
        git("commit", "-m", f"edits queue: new version for {qid}", "--", rel)
        if git("push", check=False).returncode:
            git("pull", "--rebase", "--autostash")
            git("push")
        print(f"pushed {rel}/{mp4.name} (live in about a minute)")
    return {"video": f"/edits/{QUEUE_MEDIA}/{mp4.name}?{v}", "poster": f"/edits/{QUEUE_MEDIA}/{jpg.name}?{v}"}


def add_item(edit: str, prompt: str) -> tuple[dict, int]:
    """Queue an item as edit-engine (by "engine"), at the end; returns (item, its position)."""
    meta: dict = {}
    for name in ("edits.json", "new.json"):
        try:
            for e in json.loads((sitegallery.GALLERY / name).read_text()).get("edits", []):
                if e["id"] == edit and not meta:
                    base = "/edits/"
                    meta = {"title": e.get("title", ""), "poster": base + e["poster"], "video": base + e["video"]}
        except (OSError, ValueError, KeyError):
            pass
    q = _request("/queue/add", {"edit": edit, "prompt": prompt, **meta}, token=_token())
    return q["active"][-1], len(q["active"])


def remove_item(qid: str) -> dict:
    """Take an item off the queue page (active or finished). Only for edit-engine's own items: the user's are theirs
    to remove (queuerunner uses it to clean up its test items)."""
    return _request("/queue/remove", {"id": qid}, token=_token())


def mark_done(qid: str, video: Path, note: str | None = None) -> str:
    """Publish the new version (web copy, push) and move the item to Finished; returns its path under output/.
    SystemExit when the file is missing or the user removed the item meanwhile (nothing is posted then)."""
    if not video.exists():
        raise SystemExit(f"no such file: {video}")
    q = pull()
    if not any(x["id"] == qid for x in q.get("active", []) + q.get("finished", [])):
        raise SystemExit(f"{qid} is not on the queue any more (the user removed it); nothing posted")
    result = publish(qid, video, q)
    try:
        path = str(video.resolve().relative_to(sitegallery.OUTPUT))
    except ValueError:
        path = str(video)
    title = next(x for x in q["active"] + q["finished"] if x["id"] == qid).get("title", "")
    post_status(qid, "done", note, {**result, "path": path, "title": title})
    return path


def main(argv: list[str]) -> None:
    cmd = argv[0] if argv else "list"
    args = argv[1:]
    if cmd == "list":
        q = pull()
        n = len(actionable(q))
        print(f"RERENDER QUEUE ({len(q.get('active', []))} queued, {n} to work, top first)")
        show(q)
    elif cmd == "next":
        q = pull()
        items = actionable(q)
        if not items:
            print("nothing to work: the queue is empty, held, or only has items from other browsers")
            raise SystemExit(1)
        owners = siteratings.owner_devices()
        print("\n".join(describe(items[0], q["active"].index(items[0]) + 1, owners, detail=True)))
    elif cmd in ("start", "note", "fail", "requeue") and args:
        qid, note = args[0], " ".join(args[1:]) or None
        if cmd == "fail" and not note:
            raise SystemExit("fail needs a note saying why")
        if cmd == "note":
            q = pull()
            item = next((x for x in q.get("active", []) + q.get("finished", []) if x["id"] == qid), None)
            if not item:
                raise SystemExit(f"{qid} is not on the queue (removed?)")
            status = item["status"]
        else:
            status = {"start": "working", "fail": "failed", "requeue": "queued"}[cmd]
        post_status(qid, status, note)
        print(f"{qid}: {status}" + (f" ({note})" if note else ""))
    elif cmd == "done" and len(args) >= 2:
        qid, video = args[0], Path(args[1])
        path = mark_done(qid, video, " ".join(args[2:]) or None)
        print(f"{qid}: done -> {path}")
    elif cmd == "add" and len(args) >= 1:
        item, n = add_item("" if args[0] == "-" else args[0], " ".join(args[1:]))
        print(f"queued {item['id']} at {n}: {_label(item)}")
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
