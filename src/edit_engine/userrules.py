"""Standing rules: when the user writes, in a note on ONE edit, that something applies to ALL edits ("this applies
to all edits", "for every edit", "from now on", "in general"), that line becomes a rule the whole engine follows.

Where notes come from: the site gallery (michael-han.com/edits and /edits/new, pulled from the edits worker into
work/feedback/site_edits_ratings.json), every review page's ratings.json under output/ (and the
review_ratings.jsonl log of them), and `edit-engine review` job feedback (work/feedback/<project>.jsonl).

Where rules go:
- `user_rules.json` beside this file (versioned with the code, so the Mac mini gets it with every job).
- Every Gemini director and critic prompt: `GeminiClient.generate` appends `block()` (concepts, designs, the
  judge, the critique, remake shot picks, captions, soundbites, storyboard), so no creative call runs without them.
- The rules block in CLAUDE.md (between the user-rules markers), so every Claude session that writes a story,
  treatment, remake or avant spec by hand reads them; docs/USER_RULES.md keeps the full list with the user's words.

`sync` runs on its own before every whole job (`remotejob.maybe_run_remote`, here, before anything ships to the
mini), after `sitegallery status` pulls the site's notes, and each time a served review page saves a note. A rule
keeps the user's exact words (`quote`); `statement` is the rule in plain words, the quote itself until a session
rewrites it (`curated`). An edited note updates its rule (a curated one is flagged `review`); a note whose marked
line is gone retires its rule (kept in the file, out of the prompts). Rules added by hand (`add`) never retire.

    .venv/bin/python -m edit_engine.userrules            # the active rules (what every prompt gets)
    .venv/bin/python -m edit_engine.userrules sync       # pull the site's notes, scan every source, update
    .venv/bin/python -m edit_engine.userrules add "rule" [--quote "the user's words"]   # a rule said in chat
    .venv/bin/python -m edit_engine.userrules set ID "statement" [--rename new-id]   # curate: plain words
"""

from __future__ import annotations

import argparse
import difflib
import json
import logging
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path

log = logging.getLogger(__name__)

RULES_PATH = Path(__file__).with_name("user_rules.json")
REPO = Path(__file__).resolve().parents[2]
START, END = "<!-- user-rules:start -->", "<!-- user-rules:end -->"
STALE_S = 600  # pull the site's notes again when the local copy is older than this

# A line is marked for every edit when it says so in words.
_ALL = r"(?:all?|every|each|any)"  # "for al edits" (typed fast) counts
_THING = r"(?:edits?|videos?|vids?|ones?|of them|of these|clips?|cips|versions?|renders?)"
MARK = re.compile(
    "|".join([
        rf"\bappl(?:y|ies|ied)\s+(?:to\s+)?(?:{_ALL}\b|everything|everywhere|in general|across)",
        rf"\b(?:for|to|in|on|with|across)\s+{_ALL}\s+(?:the\s+|my\s+|future\s+|other\s+)?{_THING}\b",
        rf"\b{_ALL}\s+(?:the\s+|my\s+|future\s+|other\s+)?edits?\b",
        r"\bsame (?:for|with|goes for) (?:all|every|everything|the rest)\b",
        r"\bfrom now on\b",
        r"\bgoing forward\b",
        r"\bin (?:the )?future\b",
        r"\bfuture (?:edits?|videos?|ones|renders?)\b",
        r"\bacross the board\b",
    ]),
    re.I,
)
# "(this applies to all edits)" and similar asides are taken out of the rule's plain-words statement.
ASIDE = re.compile(r"\(([^()]*)\)")


@dataclass
class Note:
    source: str  # "site", "review:<folder>", "job:<project>"
    item: str  # the edit the note was written on
    verdict: str
    text: str
    t: str


# --- the rules file -------------------------------------------------------------------------------------------

def rules_path() -> Path | None:
    """EDIT_ENGINE_USER_RULES: unset = the versioned file beside this module, "off" = no rules (tests), else a path."""
    v = os.environ.get("EDIT_ENGINE_USER_RULES", "").strip()
    if v.lower() in {"off", "0", "false", "no"}:
        return None
    return Path(v) if v else RULES_PATH


def load(path: Path | None = None) -> dict:
    path = path or rules_path()
    if path is None or not path.exists():
        return {"rules": []}
    try:
        return json.loads(path.read_text())
    except (OSError, json.JSONDecodeError) as exc:
        log.warning("user rules unreadable (%s): %s", path, exc)
        return {"rules": []}


def save(data: dict, path: Path | None = None) -> None:
    path = path or rules_path()
    if path is None:
        return
    data["updated"] = time.strftime("%Y-%m-%d %H:%M")
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n")


def active(data: dict | None = None) -> list[dict]:
    data = data if data is not None else load()
    return [r for r in data.get("rules", []) if r.get("status", "active") == "active"]


# --- finding marked lines -------------------------------------------------------------------------------------

def marked_lines(text: str) -> list[str]:
    """The lines of a note that say they are meant for every edit (a line = one point; the user writes one per
    line, often without punctuation)."""
    return [" ".join(ln.split()) for ln in (text or "").splitlines() if MARK.search(ln)]


def plain(line: str) -> str:
    """The line without its "(this applies to all edits)" aside: the default plain-words statement."""
    out = ASIDE.sub(lambda m: "" if MARK.search(m.group(1)) else m.group(0), line)
    out = " ".join(out.split()).strip(" ,;.-")
    return (out[:1].upper() + out[1:]) if out else line


def _slug(text: str, taken: set[str]) -> str:
    words = re.findall(r"[a-z0-9]+", text.lower())[:6]
    base = "-".join(words) or "rule"
    sid, n = base, 2
    while sid in taken:
        sid, n = f"{base}-{n}", n + 1
    return sid


# --- collecting notes -----------------------------------------------------------------------------------------

def collect_notes(root: Path | None = None) -> list[Note]:
    """The current note on every rated item, from every source. Keystroke logs keep only the last state."""
    root = root or REPO
    fb = root / "work" / "feedback"
    notes: dict[tuple[str, str], Note] = {}

    site = fb / "site_edits_ratings.json"
    if site.exists():
        try:
            data = json.loads(site.read_text())
            for item, v in (data.get("ratings") or {}).items():
                if isinstance(v, dict):
                    notes[("site", item)] = Note("site", item, v.get("r") or "", v.get("note") or "", v.get("t") or "")
        except (OSError, json.JSONDecodeError):
            pass

    log_path = fb / "review_ratings.jsonl"
    if log_path.exists():
        for raw in log_path.read_text(errors="replace").splitlines():
            try:
                rec = json.loads(raw)
            except json.JSONDecodeError:
                continue
            folder = str(rec.get("folder") or "")
            for item, v in (rec.get("ratings") or {}).items():
                if isinstance(v, dict):
                    notes[(f"review:{folder}", item)] = Note(f"review:{folder}", item, v.get("r") or "",
                                                             v.get("note") or "", v.get("t") or "")
    out_dir = root / "output"
    if out_dir.exists():
        for f in out_dir.rglob("ratings.json"):
            try:
                rec = json.loads(f.read_text())
            except (OSError, json.JSONDecodeError):
                continue
            folder = str(rec.get("folder") or f.parent.name)
            for item, v in (rec.get("ratings") or {}).items():
                if not isinstance(v, dict):
                    continue
                key = (f"review:{folder}", item)
                if key in notes and (notes[key].t or "") > (v.get("t") or ""):
                    continue
                notes[key] = Note(key[0], item, v.get("r") or "", v.get("note") or "", v.get("t") or "")

    for f in sorted(fb.glob("*.jsonl")) if fb.exists() else []:
        if f.name == "review_ratings.jsonl":
            continue
        for i, raw in enumerate(f.read_text(errors="replace").splitlines()):
            try:
                d = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(d, dict) and d.get("note"):
                item = str(d.get("favourite") or d.get("job") or f"note {i + 1}")
                notes[(f"job:{f.stem}", f"{item}#{i}")] = Note(f"job:{f.stem}", item, "", d["note"], str(d.get("date", "")))
    return list(notes.values())


# --- sync -----------------------------------------------------------------------------------------------------

def sync(*, fetch: bool = True, root: Path | None = None, path: Path | None = None, quiet: bool = False) -> list[dict]:
    """Scan every note for lines marked for all edits; add, update or retire rules. Returns rules added or changed."""
    path = path or rules_path()
    if path is None:
        return []
    root = root or REPO
    if fetch:
        _pull_site(root, quiet=quiet)
    data = load(path)
    rules: list[dict] = data.setdefault("rules", [])
    taken = {r["id"] for r in rules}
    notes = collect_notes(root)
    seen_items = {(n.source, n.item) for n in notes}
    changed: list[dict] = []
    live: set[int] = set()
    for n in notes:
        for line in marked_lines(n.text):
            mine = [r for r in rules if r.get("source") == n.source and r.get("item") == n.item]
            exact = next((r for r in mine if r.get("quote") == line), None)
            if exact is None and mine:
                best = max(mine, key=lambda r: difflib.SequenceMatcher(None, r.get("quote", ""), line).ratio())
                if id(best) not in live and difflib.SequenceMatcher(None, best.get("quote", ""), line).ratio() >= 0.6:
                    exact = best
                    best["quote"] = line
                    if best.get("curated"):
                        best["review"] = True  # the user changed their words: check the statement still says them
                    else:
                        best["statement"] = plain(line)
                    best["noted"] = n.t
                    changed.append(best)
            if exact is None:
                exact = {"id": _slug(plain(line), taken), "statement": plain(line), "quote": line,
                         "source": n.source, "item": n.item, "verdict": n.verdict, "noted": n.t,
                         "added": date.today().isoformat(), "status": "active", "curated": False}
                taken.add(exact["id"])
                rules.append(exact)
                changed.append(exact)
            elif exact.get("status") == "retired" and not exact.get("merged_into"):
                exact["status"] = "active"  # (a rule merged into another by hand stays retired)
                changed.append(exact)
            live.add(id(exact))
    for r in rules:  # a marked line that is gone from its (still present) note: the user took it back
        if (r.get("source"), r.get("item")) in seen_items and id(r) not in live and r.get("status", "active") == "active" \
                and not r.get("source", "").startswith("chat"):
            r["status"] = "retired"
            changed.append(r)
    if changed or not path.exists():
        save(data, path)
    write_docs(data, root)
    if changed and not quiet:
        for r in changed:
            print(f"user rule {r['status']}: [{r['id']}] {r['statement']}  (on {r['item']})")
    return changed


def _pull_site(root: Path, quiet: bool) -> None:
    from .config import standalone

    if standalone():  # a friend's copy: no edits site there; its own review notes still become rules
        return
    site = root / "work" / "feedback" / "site_edits_ratings.json"
    if site.exists() and time.time() - site.stat().st_mtime < STALE_S:
        return
    try:
        from . import sitegallery

        if root.resolve() != sitegallery.ROOT.resolve():
            return
        import contextlib
        import io

        with contextlib.redirect_stdout(io.StringIO()) if quiet else contextlib.nullcontext():
            sitegallery.pull()
    except Exception as exc:  # noqa: BLE001 - offline is fine: the last pulled notes still count
        log.info("site notes not pulled (%s); using the last copy", exc)


def refresh() -> None:
    """Before a whole job: pick up new notes (here, so the rules ship to the mini with src/). Never blocks a job."""
    if rules_path() is None or os.environ.get("EDIT_ENGINE_ON_MINI") == "1":
        return
    try:
        changed = sync(fetch=True, quiet=True)
    except Exception as exc:  # noqa: BLE001
        log.warning("user rules not refreshed: %s", exc)
        return
    for r in changed:
        print(f"[user rules] {r['status']}: {r['statement']}  (from your note on {r['item']})", file=sys.stderr)


# --- what readers get -----------------------------------------------------------------------------------------

def block(data: dict | None = None) -> str:
    """The prompt text every director / critic call gets ("" when there are no active rules)."""
    act = active(data)
    if not act:
        return ""
    lines = ["## Standing rules from the user (they apply to EVERY edit and outrank the playbook, the brief, "
             "references and your own taste; where one doesn't fit this edit, say how you honoured its intent)"]
    for r in act:
        quote = r.get("quote", "")
        q = f' (the user\'s words, on "{r.get("item", "")}": "{quote[:240]}")' if quote and quote != r.get("statement") else ""
        lines.append(f"- {r['statement']}{q}")
    return "\n".join(lines)


_cache: tuple[float, str] | None = None


def with_rules(prompt: str) -> str:
    """`prompt` with the standing rules appended (once). Read fresh when the rules file changes."""
    global _cache
    path = rules_path()
    if path is None or not path.exists():
        return prompt
    mtime = path.stat().st_mtime
    if _cache is None or _cache[0] != mtime:
        _cache = (mtime, block(load(path)))
    text = _cache[1]
    if not text or text in prompt:
        return prompt
    return f"{prompt.rstrip()}\n\n{text}\n"


def claude_block(data: dict) -> str:
    act = active(data)
    if not act:
        return "(none yet)"
    out = []
    for r in act:
        flag = "" if r.get("curated") and not r.get("review") else "  [uncurated: rewrite with `userrules set`]"
        out.append(f"- **{r['statement']}** (from the note on `{r.get('item', '')}`, {str(r.get('noted', ''))[:10]})"
                   f"{flag}")
    return "\n".join(out)


def write_docs(data: dict, root: Path | None = None) -> None:
    """docs/USER_RULES.md (every rule with the user's words) and the generated block in CLAUDE.md."""
    root = root or REPO
    doc = root / "docs" / "USER_RULES.md"
    if doc.parent.exists():
        rows = ["# Standing rules from the user's notes", "",
                "Generated by `python -m edit_engine.userrules sync` from notes the user marked as meant for all "
                "edits. Active rules go into every Gemini director / critic prompt and the CLAUDE.md block; every "
                "spec written by hand follows them. `statement` is the rule in plain words, `quote` the user's own.",
                ""]
        for status in ("active", "retired"):
            group = [r for r in data.get("rules", []) if r.get("status", "active") == status]
            if not group:
                continue
            rows += [f"## {status.capitalize()}", ""]
            for r in group:
                rows += [f"### {r['id']}", "", f"- Rule: {r['statement']}", f"- The user's words: \"{r.get('quote', '')}\"",
                         f"- From: {r.get('source', '')} / {r.get('item', '')} ({r.get('verdict') or 'no verdict'}), "
                         f"{str(r.get('noted', ''))[:16]}", ""]
        text = "\n".join(rows).rstrip() + "\n"
        if not doc.exists() or doc.read_text() != text:
            doc.write_text(text)
    claude = root / "CLAUDE.md"
    if claude.exists():
        s = claude.read_text()
        a, b = s.find(START), s.find(END)
        if 0 <= a < b:
            new = s[: a + len(START)] + "\n" + claude_block(data) + "\n" + s[b:]
            if new != s:
                claude.write_text(new)


# --- CLI ------------------------------------------------------------------------------------------------------

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m edit_engine.userrules", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd")
    p = sub.add_parser("sync")
    p.add_argument("--no-fetch", action="store_true", help="use the last pulled site notes")
    p = sub.add_parser("add")
    p.add_argument("statement")
    p.add_argument("--quote", default="")
    p.add_argument("--item", default="chat")
    p = sub.add_parser("set")
    p.add_argument("id")
    p.add_argument("statement")
    p.add_argument("--rename", help="a short id that says what the rule is about")
    p = sub.add_parser("retire")
    p.add_argument("id")
    p.add_argument("--into", help="the rule this duplicate is folded into (sync never revives it)")
    sub.add_parser("prompt")
    args = ap.parse_args(argv)
    data = load()
    if args.cmd == "sync":
        changed = sync(fetch=not args.no_fetch)
        print(f"{len(active())} active rules ({len(changed)} changed) -> {rules_path()}")
        return 0
    if args.cmd == "add":
        rules = data.setdefault("rules", [])
        r = {"id": _slug(args.statement, {x["id"] for x in rules}), "statement": args.statement,
             "quote": args.quote or args.statement, "source": "chat", "item": args.item, "verdict": "",
             "noted": date.today().isoformat(), "added": date.today().isoformat(), "status": "active", "curated": True}
        rules.append(r)
        save(data)
        write_docs(data)
        print(f"added [{r['id']}] {r['statement']}")
        return 0
    if args.cmd in ("set", "retire"):
        r = next((x for x in data.get("rules", []) if x["id"] == args.id), None)
        if r is None:
            print(f"no rule {args.id}", file=sys.stderr)
            return 1
        if args.cmd == "set":
            r.update(statement=args.statement, curated=True)
            r.pop("review", None)
            if args.rename:
                r["id"] = _slug(args.rename, {x["id"] for x in data["rules"] if x is not r})
        else:
            r["status"] = "retired"
            if getattr(args, "into", None):  # a duplicate folded into another rule: sync never revives it
                if not any(x["id"] == args.into for x in data["rules"]):
                    print(f"no rule {args.into}", file=sys.stderr)
                    return 1
                r["merged_into"] = args.into
        save(data)
        write_docs(data)
        print(f"{args.cmd}: [{r['id']}] {r['statement']}")
        return 0
    if args.cmd == "prompt":
        print(block() or "(no active rules)")
        return 0
    act = active(data)
    if not act:
        print("No standing rules yet. Write \"(this applies to all edits)\" after a point in any note to add one.")
    for r in act:
        flag = "" if r.get("curated") and not r.get("review") else "  (uncurated)"
        print(f"[{r['id']}] {r['statement']}{flag}\n    the user: \"{r.get('quote', '')}\"  on {r.get('item', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
