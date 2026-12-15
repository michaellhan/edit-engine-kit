"""Music catalog: pair the music type with the edit type.

User rule (2026-11-28): "pair music type w edit type". Sad cinematic and hardtekk are fine with the right kind of
edit. `music_catalog.json` tags every edit song we have (lane, moods, energy, vocals, the edit types it fits) and
carries the user's by-ear rating. Ratings were heard ALONE, so a "no" usually means "nothing fits this out of
context": it ranks a song lower, it never bans it.

    python -m edit_engine.musiccatalog types                    # the edit types and the music lanes that fit them
    python -m edit_engine.musiccatalog suggest "Kobe tribute"   # ranked songs for an edit (topic, brief or type)
    python -m edit_engine.musiccatalog suggest --type rage -n 5
    python -m edit_engine.musiccatalog show phantom_esdeekid_rico_ace
    python -m edit_engine.musiccatalog use 4_raws_esdeekid gojo  # mark a song as used by an edit (suggest --fresh skips it unless loved)
    python -m edit_engine.musiccatalog use STEM TOPIC --scene "the Joker stairs dance"   # a hard-no song heard IN that scene
    python -m edit_engine.musiccatalog hardno                   # the hard-no genres and how many songs each holds
    python -m edit_engine.musiccatalog refresh                  # pull ratings from output/music-taste*/ and
                                                                #   the pairing verdicts from output/music-pairing/
    python -m edit_engine.musiccatalog check                    # songs on disk that the catalog doesn't know yet;
                                                                #   exits 1 on any off-schema tag (e.g. vocals "male")

`create` shows the director each offered track's catalog line (`describe`) and the pairing guide, so concepts pick
music by fit; sessions pick a project's songs with `suggest`.

Trending TikTok audios only (user rule `trending-tiktok-audio-only`, 2026-12-02: "your song selection is mostly
atrocious stick to trending tiktok audios ... some genres are hard nos"). Most of 60 edits came back "wrong song":
title puns (Summer of '69 for Summer McIntosh, Jessica for Jessica Ennis-Hill), classic rock, oldies, national songs.
So every song has a TikTok tier (`tiktok_tier`): "trending" (edit accounts post with it now: `trending.py`'s
measured scan), "liked" (the user liked it inside an edit: `songverdict.py`), "edit_audio" (phonk / funk / hardtekk
/ slowed edit uploads), or none. `suggest` offers only tiered songs unless `--any`, best tier first, and never a
hard-no song (`hard_no`: the catalog's `hard_no_lanes`, or a song's own `hard_no`). A song the user rejected inside
an edit ("Wrong song") ranks far lower.

No experimental picks (the user, 2026-12-02: "make sure the songs are good for next batches just use what's trending
on tiktok no need to be experimental there"). "trending" means at least TREND_MIN_ACCOUNTS edit accounts posted with
the sound in the scan window (45 days); one account is "seen", not a trend. A new edit may only use a song in
OK_TIERS (trending, or liked by the user inside an edit): `suggest` offers nothing else without `--any`, and
`song_guard` refuses the rest (and uncatalogued songs) unless the spec's song is the one heard in the scene, the user
asked for it (`song.asked`, their words), or the edit was already rendered with it (a rerender keeps its song). `use` refuses a hard-no song or a song whose title puns on the topic unless
`--scene` says it is the song actually heard in that scene; story specs do the same with `song.scene`
(`song_guard`).
"""

from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

CATALOG = Path(__file__).with_name("music_catalog.json")
ASSETS = Path("assets")
TASTE_PAGES = ("output/music-taste", "output/music-taste-2")
PAIRING_PAGE = "output/music-pairing"
RATING_WEIGHT = {"love": 1.0, "ok": 0.7, "": 0.6, "no": 0.35}
# the user's verdict on a song IN a kind of edit (the pairing page) outranks the songs-alone rating
PAIR_WEIGHT = {"fits": 1.3, "maybe": 0.85, "no": 0.2}
FIT_WEIGHT = (1.0, 0.85, 0.7, 0.6)
# a song's "vocals" tag: ONE of these, the voice that carries the song. A mix takes the main one (folk-rap -> rap,
# R&B with a guest verse -> sung), a crooner / choir / "male" singer is sung, an instrumental is none; anything finer
# ("no vocal before the drop", "wordless choir") goes in the note. `check` lists off-schema tags, `use` refuses them.
VOCALS = ("rap", "sung", "chant", "vocoder", "none")
# trending TikTok audios first (user rule trending-tiktok-audio-only): a tier's weight on a song's score
# "loved" first: the user, 2026-12-15, "all the edits I've liked, make sure it frequently uses the songs in them"
TREND_WEIGHT = {"loved": 2.0, "trending": 1.6, "liked": 1.3, "seen": 0.9, "edit_audio": 0.85, "": 0.3}
# a sound counts as trending once this many TikTok edit accounts posted with it in the scan window: one account in
# 45 days is a pick of theirs, not a trend (user, 2026-12-02: "just use what's trending on tiktok no need to be
# experimental there")
TREND_MIN_ACCOUNTS = 2
# the tiers a NEW edit may use; "seen" (one account), "edit_audio" (a lane guess) and untiered songs are experiments
OK_TIERS = ("loved", "trending", "liked")
RECENT_WEIGHT = 0.5  # a song one of the last few edits used steps back, so loved songs rotate
NOT_EXPERIMENTAL = "just use what's trending on tiktok no need to be experimental there"
# tests only (conftest sets it "off" so synthetic songs pass; the gate tests turn it "on"); it never reaches a whole
# job on the mini, which does not inherit this Mac's environment
GATE_ENV = "EDIT_ENGINE_TRENDING_GATE"
# lanes whose songs are TikTok edit uploads by nature (slowed / sped / montagem / phonk versions)
EDIT_AUDIO_LANES = ("phonk", "funk", "hardtekk", "slowed_rap", "hyperpop")
EDIT_AUDIO_WORDS = ("slowed", "sped up", "super slowed", "montagem", "reverb", "nightcore", "phonk")
REJECTED_WEIGHT = 0.35  # per edit the user said "wrong song" / "song doesn't fit" for (compounding)
RULE = "trending-tiktok-audio-only"


@lru_cache(maxsize=1)
def load() -> dict:
    return json.loads(CATALOG.read_text())


def songs() -> list[dict]:
    return load()["songs"]


def edit_types() -> dict[str, dict]:
    return load()["edit_types"]


def _base(stem: str) -> str:
    return stem.split("@", 1)[0]


def song(stem: str) -> dict | None:
    b = _base(stem)
    return next((s for s in songs() if s["stem"] == b), None)


def hard_no(s: dict) -> str:
    """Why the user never wants this song ('' = allowed): its own `hard_no`, else its lane's (`hard_no_lanes`)."""
    return s.get("hard_no") or (load().get("hard_no_lanes") or {}).get(s.get("lane", ""), "")


def verdicts(stem: str) -> dict:
    """{"bad": [edit ids], "good": [...], "notes": {...}}: what the user said about this song inside edits."""
    from .songverdict import load as _load

    return _load().get(_base(stem)) or {"bad": [], "good": [], "notes": {}}


def trending_info(s: dict) -> dict | None:
    """The measured trending sound this song is (edit accounts posting with it now), or None."""
    try:
        from .trending import trending_rank
    except ImportError:
        return None
    try:
        return trending_rank(s.get("title", ""), s.get("artist", ""))
    except Exception:  # noqa: BLE001 - a broken scan file must never block a pick
        return None


def tiktok_tier(s: dict) -> tuple[str, str]:
    """(tier, evidence): "loved" (it runs under an edit the user rated love) > "trending" (TREND_MIN_ACCOUNTS+ edit accounts post with it now) > "liked" (the user liked
    it inside an edit) > "seen" (one edit account used it) > "edit_audio" (an edit-audio lane, by its tags) > ""
    (not a TikTok sound we can vouch for). Only OK_TIERS go under a new edit."""
    v = verdicts(s["stem"])
    if v.get("loved"):
        return "loved", f"from an edit the user loved ({', '.join(v['loved'][:2])}): use it often where it fits"
    t = trending_info(s)
    n = 0
    if t:
        n = t.get("accounts") if not isinstance(t.get("accounts"), dict) else t["accounts"].get("count")
        n = int(n or 0)
        if n >= TREND_MIN_ACCOUNTS:
            return "trending", f"trending on TikTok: {n} edit accounts"
    if v["good"] and not v["bad"]:
        return "liked", f"the user liked it in {', '.join(v['good'][:2])}"
    if t:
        return "seen", ("only one TikTok edit account used it in the last 45 days: not a trend"
                        if n <= 1 else f"{n} edit accounts")
    words = f"{s.get('title', '')} {s.get('artist', '')} {s.get('stem', '')}".lower().replace("_", " ")
    if s.get("lane") in EDIT_AUDIO_LANES or any(w in words for w in EDIT_AUDIO_WORDS):
        return "edit_audio", "a TikTok edit-audio version"
    return "", "not a trending TikTok sound"


_PUN_SKIP = {"the", "and", "you", "your", "for", "with", "this", "that", "from", "what", "love", "life", "time",
             "man", "one", "all", "get", "got", "inst", "lead", "feat", "remix", "slowed", "version", "theme",
             "main", "title", "song", "edit", "part"}


def title_pun(s: dict, topic: str) -> str:
    """The word the song's title shares with the edit's topic (its subject), '' when none: a title pun (Jessica for
    Jessica Ennis-Hill, Summer of '69 for Summer McIntosh) is never a reason to pick a song."""
    topic_words = set(re.findall(r"[a-z0-9]+", topic.lower()))
    for w in re.findall(r"[a-z0-9]+", re.sub(r"\(.*?\)", "", s.get("title", "")).lower()):
        if w in topic_words and w not in _PUN_SKIP and (len(w) >= 4 or w.isdigit()):
            return w
    return ""


def rendered_before(name: str, root: Path = Path("output")) -> bool:
    """A render named `name` exists (output/**/<name>.mp4, or listed as moved to the mini by renderclean): the
    edit was made with this song already, so a rerender keeps it."""
    if not name or not root.is_dir():
        return False
    if any(root.glob(f"**/{name}.mp4")):
        return True
    try:
        moved = (root / ".offloaded" / "macbook.json").read_text()
    except OSError:
        return False
    return f"/{name}.mp4" in moved or f'"{name}.mp4' in moved


def song_guard(path: str, *, scene: str = "", topic: str = "", name: str = "",
               asked: str = "") -> tuple[list[str], list[str]]:
    """(refusals, notes) for the song a spec puts under an edit. Refused: a hard-no song or a title pun on the
    topic, unless `scene` names the scene / event the song is actually heard in; and, for a new edit, a song that
    is not a trending TikTok sound (OK_TIERS) or not in the catalog, unless `scene`, `asked` (the user's words
    asking for this song) or a render of `name` already exists (a rerender keeps its song). Notes: its TikTok
    tier and what the user said about it in other edits."""
    s = song(Path(path).stem)
    exempt = (f"heard in the scene ({scene})" if scene else f"the user asked for it ({asked})" if asked
              else "a rerender of an edit already made with it" if rendered_before(name)
              else f"{GATE_ENV}=off" if os.environ.get(GATE_ENV) == "off" else "")
    if s is None:
        msg = (f"song {Path(path).stem} is not in the music catalog, so it can't be checked against the trending "
               f"scan: tag it (title, artist, lane, moods, fits; `python -m edit_engine.trendlib tag` for a fetched "
               f"trending sound) or pick a catalogued one ({RULE})")
        return ([], [f"{msg}; allowed: {exempt}"]) if exempt else ([msg], [])
    refuse, notes = [], []
    why = hard_no(s)
    pun = title_pun(s, topic) if topic else ""
    if scene:
        if why or pun:
            notes.append(f"song {s['title']}: allowed as the song heard in the scene ({scene})")
    else:
        if why:
            refuse.append(f"{s['title']} ({s.get('artist', '')}) is a hard no: {why}. User rule {RULE}: use a "
                          "trending TikTok sound for the edit's emotion (`python -m edit_engine.musiccatalog suggest "
                          "\"<brief>\"`). Only if this song is actually heard in the scene, set song.scene.")
        if pun:
            refuse.append(f"{s['title']} puns on the topic ('{pun}'): never pick a song for its title ({RULE}). "
                          "Only if it is the song actually heard in the scene, set song.scene.")
    tier, ev = tiktok_tier(s)
    if tier not in OK_TIERS:
        if exempt:
            notes.append(f"song {s['title']}: not a trending TikTok sound ({ev}); allowed: {exempt}")
        else:
            refuse.append(f"{s['title']} ({s.get('artist', '')}) is not a trending TikTok sound: {ev}. The user, "
                          f"2026-12-02: \"{NOT_EXPERIMENTAL}\". Use a song {TREND_MIN_ACCOUNTS}+ TikTok edit accounts "
                          "post with now or one the user liked in an edit: `python -m edit_engine.musiccatalog "
                          "suggest \"<brief>\"` (`python -m edit_engine.trending list` for the scan). Only a song the "
                          "user asked for by name may go in anyway: set song.asked to their words.")
    notes.append(f"song {s['title']}: {ev}")
    v = verdicts(s["stem"])
    if v["bad"]:
        notes.append(f"song {s['title']}: the user said it was the wrong song in {', '.join(v['bad'][:3])}")
    return refuse, notes


def find_file(stem: str, root: Path = ASSETS) -> Path | None:
    """The song's audio under assets/*/music (first match), or None."""
    for p in sorted(root.glob(f"*/music/{_base(stem)}.*")):
        if p.suffix.lower() in {".m4a", ".wav", ".mp3", ".ogg", ".flac", ".webm", ".opus"}:
            return p
    return None


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", text.lower()) + " "


def types_for(text: str, k: int = 2) -> list[tuple[str, float]]:
    """Edit types a topic / brief reads as, strongest first, weights 1.0 then relative. An exact type id wins."""
    t = text.strip().lower()
    if t in edit_types():
        return [(t, 1.0)]
    w = _words(text)
    scores = {}
    for tid, et in edit_types().items():
        hits = sum(w.count(_words(x)) for x in et["words"]) + 2 * w.count(_words(tid))
        if hits:
            scores[tid] = hits
    if not scores:
        return []
    top = max(scores.values())
    ranked = sorted(scores, key=lambda x: -scores[x])[:k]
    return [(x, scores[x] / top) for x in ranked if scores[x] / top >= 0.5]


@dataclass
class Pick:
    stem: str
    score: float
    song: dict
    edit_type: str
    file: Path | None

    def line(self) -> str:
        s = self.song
        r = s.get("rating") or "unrated"
        note = f' "{s["note"]}"' if s.get("note") else ""
        who = f' by {s["artist"]}' if s.get("artist") else ""
        where = str(self.file) if self.file else "(not on disk)"
        used = f"  USED BY {', '.join(s['used_by'])}" if s.get("used_by") else ""
        tier, ev = tiktok_tier(s)
        bad = verdicts(s["stem"])["bad"]
        said = f"  WRONG SONG in {', '.join(bad[:3])}" if bad else ""
        return (f"{self.score:4.2f}  {s['title']}{who}  [{s['lane']}; {', '.join(s['moods'])}; energy {s['energy']}]"
                f"  {(tier or 'NOT TRENDING').upper()}: {ev}{said}  user: {r}{note}{used}\n"
                f"      fits {', '.join(s['fits'])} -> {where}")


def score(s: dict, wanted: list[tuple[str, float]]) -> tuple[float, str]:
    """(fit x the user's verdict, the edit type it fits best). 0 when it fits none of the wanted types.

    The verdict is the user's pairing rating for that edit type when there is one ("fits" also makes a song fit a
    type its tags missed), else their rating of the song heard alone."""
    best, best_t = 0.0, ""
    pairs = s.get("pairs") or {}
    for tid, w in wanted:
        pair = pairs.get(tid, "")
        if tid in s["fits"]:
            v = FIT_WEIGHT[min(s["fits"].index(tid), len(FIT_WEIGHT) - 1)]
        elif pair == "fits":
            v = FIT_WEIGHT[0]
        else:
            continue
        et = edit_types()[tid]
        if s["lane"] in et["lanes"]:
            v += 0.15 * (1 - et["lanes"].index(s["lane"]) / len(et["lanes"]))
        v += 0.05 * len(set(s["moods"]) & set(et["moods"]))
        v *= PAIR_WEIGHT[pair] if pair in PAIR_WEIGHT else RATING_WEIGHT.get(s.get("rating", ""), 0.6)
        if v * w > best:
            best, best_t = v * w, tid
    return best, best_t


LANE_FAIR_SHARE = 0.15  # a lane under this share of all the songs placed under edits is never held back
LANE_TIRE = 1.5  # each point of share above it takes this much off its songs' scores ...
LANE_TIRE_FLOOR = 0.6  # ... down to this factor


def lane_tiredness() -> dict[str, float]:
    """Score factor per lane from how much of the gallery already runs on it (`used_by`): the user, 2026-11-30, on
    edwards-dont-know-his-name: "too much uk drill applies for all edits fix more niche songs" (UK rap was 49 of
    136 placed songs, 36%; it ranked first everywhere because it is their best-rated lane)."""
    uses: dict[str, int] = {}
    for s in songs():
        uses[s["lane"]] = uses.get(s["lane"], 0) + len(s.get("used_by") or [])
    total = sum(uses.values())
    if total < 20:
        return {}
    return {lane: max(LANE_TIRE_FLOOR, 1.0 - LANE_TIRE * (k / total - LANE_FAIR_SHARE))
            for lane, k in uses.items() if k / total > LANE_FAIR_SHARE}


def suggest(text: str = "", *, edit_type: str | None = None, n: int = 8, on_disk: bool = True,
            exclude: tuple[str, ...] = (), fresh: bool = False, any_song: bool = False) -> list[Pick]:
    """Songs for an edit, best first: they fit the edit type (from `edit_type` or read from `text`), weighted by
    the user's rating, their TikTok tier and what the user said about them inside other edits. Never a hard-no
    song; only loved / trending / liked songs (OK_TIERS) unless `any_song`. `exclude`: stems to leave out; `fresh`: also leave out
    songs another edit uses (`used_by`), except songs from edits the user loved, which are meant to come back."""
    from .songverdict import recent_songs
    wanted = [(edit_type, 1.0)] if edit_type else types_for(text)
    if not wanted:
        return []
    out = []
    tired = lane_tiredness()
    for s in songs():
        loved = bool(verdicts(s["stem"]).get("loved"))
        if s["stem"] in exclude or (fresh and s.get("used_by") and not loved) or hard_no(s):
            continue
        v, t = score(s, wanted)
        if v <= 0:
            continue
        tier, _ = tiktok_tier(s)
        if tier not in OK_TIERS and not any_song:
            continue  # no experimental picks: trending or liked only (NOT_EXPERIMENTAL)
        v *= TREND_WEIGHT[tier]  # trending TikTok audios first (user rule trending-tiktok-audio-only)
        v *= REJECTED_WEIGHT ** len(verdicts(s["stem"])["bad"])  # "wrong song" inside an edit
        v *= RECENT_WEIGHT if s["stem"] in recent_songs() else 1.0
        v *= tired.get(s["lane"], 1.0)  # an over-used lane (UK drill) gives way to other songs that fit
        f = find_file(s["stem"])
        if v > 0 and (f or not on_disk):
            out.append(Pick(s["stem"], round(v, 3), s, t, f))
    return sorted(out, key=lambda p: -p.score)[:n]


def describe(stem: str) -> str:
    """One line for the director about a track: what it is, which edits it fits, the user's verdict."""
    s = song(stem)
    if not s:
        return ""
    who = f' by {s["artist"]}' if s.get("artist") else ""
    r = s.get("rating") or ""
    verdict = {"love": "LOVED it", "ok": "ok with it", "no": "said no when heard alone", "": "hasn't rated it"}[r]
    note = f' ("{s["note"]}")' if s.get("note") else ""
    pairs = s.get("pairs") or {}
    said = {"fits": "fits", "maybe": "maybe for", "no": "does NOT fit"}
    heard = "; ".join(f'{said[r]} {edit_types()[t]["label"]} edits'
                      + (f' ("{s["pair_notes"][t]}")' if (s.get("pair_notes") or {}).get(t) else "")
                      for t, r in pairs.items() if r in said and t in edit_types())
    why = hard_no(s)
    if why:
        return (f'catalog: "{s["title"]}"{who}: HARD NO, never use it ({why}; user rule {RULE}: use a trending '
                f"TikTok sound)" + (f"; allowed only as the song heard in {s['scene']}" if s.get("scene") else ""))
    tier, ev = tiktok_tier(s)
    if tier not in OK_TIERS:
        ev = f"NOT a trending TikTok sound ({ev}): don't pick it for a new edit"
    bad = verdicts(stem)["bad"]
    return (f'catalog: "{s["title"]}"{who}; {s["lane"].replace("_", " ")}, {", ".join(s["moods"])}, energy '
            f'{s["energy"]}/5; fits {", ".join(edit_types()[t]["label"] for t in s["fits"])} edits; {ev}; the user '
            f"{verdict}{note}" + (f"; heard in an edit, the user said it {heard}" if heard else "")
            + (f"; the user said it was the WRONG SONG in {', '.join(bad[:3])}" if bad else ""))


def pairing_guide() -> str:
    """Edit type -> music lanes, for prompts."""
    lines = ["PAIR THE MUSIC TYPE WITH THE EDIT TYPE (user rule). Pick the track whose catalog line fits this edit's "
             "type; a song the user loves in the wrong edit still fails, and a slow or sad song is right for a sad "
             "or tribute edit.",
             "TRENDING TIKTOK AUDIOS ONLY (user rule, 2026-12-02: \"just use what's trending on tiktok no need to "
             "be experimental there\"): pick only a track whose line says it is trending on TikTok (edit accounts "
             "post with it now) or that the user liked in an edit; no experimental picks, never a HARD NO track "
             "(classic rock, oldies, novelty or stadium songs, national songs, a film's own main theme) and never a "
             "song picked for its title."]
    for et in edit_types().values():
        lines.append(f"- {et['label']}: {', '.join(x.replace('_', ' ') for x in et['lanes'])}")
    return "\n".join(lines)


def _taste_ratings() -> dict[str, dict]:
    from .musictaste import _key

    out: dict[str, dict] = {}
    for d in TASTE_PAGES:
        f = Path(d) / "ratings.json"
        if not f.exists():
            continue
        for k, v in (json.loads(f.read_text()).get("ratings") or {}).items():
            out[k] = v
    by_stem = {}
    for s in songs():
        v = out.get(f"clips/{_key(s['stem'])}.m4a")
        if v:
            by_stem[s["stem"]] = v
    return by_stem


def _pairing_ratings(page: str | None = None) -> dict[str, dict[str, dict]]:
    """stem -> edit type -> {r: fits|maybe|no, note} from the pairing page (keys '<type>/<stem>')."""
    f = Path(page or PAIRING_PAGE) / "ratings.json"
    if not f.exists():
        return {}
    out: dict[str, dict[str, dict]] = {}
    for k, v in (json.loads(f.read_text()).get("ratings") or {}).items():
        tid, _, stem = k.partition("/")
        if stem and (v.get("r") or (v.get("note") or "").strip()):
            out.setdefault(stem, {})[tid] = v
    return out


def refresh() -> int:
    """Copy the user's ratings (and notes) from the taste pages, and their per-edit-type verdicts from the pairing
    page, into the catalog. Returns songs updated."""
    data = json.loads(CATALOG.read_text())
    got = _taste_ratings()
    paired = _pairing_ratings()
    n = 0
    for s in data["songs"]:
        before = json.dumps(s, sort_keys=True)
        if "rating" in s and s["rating"] is None:  # a cleared rating is "", never null (RATING_WEIGHT keys)
            s["rating"] = ""
        v = got.get(s["stem"])
        if v:
            r, note = v.get("r") or "", (v.get("note") or "").strip()
            s["rating"] = r
            if note:
                s["note"] = note
            else:
                s.pop("note", None)
        if s["stem"] in paired:
            p = paired[s["stem"]]
            s["pairs"] = {t: x["r"] for t, x in sorted(p.items()) if x.get("r")}
            s["pair_notes"] = {t: x["note"].strip() for t, x in sorted(p.items()) if (x.get("note") or "").strip()}
            for k in ("pairs", "pair_notes"):
                if not s[k]:
                    s.pop(k)
        n += json.dumps(s, sort_keys=True) != before
    CATALOG.write_text(_dump(data))
    load.cache_clear()
    return n


def _dump(data: dict) -> str:
    """One song / edit type per line, like the hand-written file."""
    head = {k: v for k, v in data.items() if k not in ("edit_types", "lanes", "songs")}
    parts = ["{"] + [f" {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in head.items()]
    for key in ("edit_types", "lanes"):
        items = list(data[key].items())
        parts.append(f' "{key}": {{')
        parts += [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" + ("," if i < len(items) - 1 else "")
                  for i, (k, v) in enumerate(items)]
        parts.append(" },")
    parts.append(' "songs": [')
    parts += [f"  {json.dumps(s, ensure_ascii=False)}" + ("," if i < len(data["songs"]) - 1 else "")
              for i, s in enumerate(data["songs"])]
    parts += [" ]", "}"]
    return "\n".join(parts) + "\n"


def use(stem: str, edit: str, *, scene: str = "") -> list[str]:
    """Record that `edit` (a topic name, e.g. 'gojo') uses this song, so other edits can pick something fresh.
    Refuses a hard-no song or a title pun on the topic unless `scene` names the scene the song is heard in."""
    data = json.loads(CATALOG.read_text())
    s = next((x for x in data["songs"] if x["stem"] == _base(stem)), None)
    if s is None:
        raise KeyError(f"{stem}: not in the catalog")
    if bad := problems(s, data):  # the song a session just tagged gets checked the moment it goes under an edit
        raise ValueError(f"{s['stem']}: fix its catalog tags first: " + "; ".join(bad))
    why = s.get("hard_no") or (data.get("hard_no_lanes") or {}).get(s.get("lane", ""), "")
    pun = title_pun(s, edit)
    if (why or pun) and not scene:
        raise ValueError(f"{s['stem']}: " + (f"a hard no ({why})" if why else f"a title pun on '{pun}'")
                         + f". User rule {RULE}: put a trending TikTok sound under {edit} (`suggest`). Only if this "
                         "song is actually heard in that scene: use --scene \"<the scene>\".")
    if scene:
        s.setdefault("scenes", {})[edit] = scene
    if edit not in s.setdefault("used_by", []):
        s["used_by"].append(edit)
    CATALOG.write_text(_dump(data))
    load.cache_clear()
    return s["used_by"]


def problems(s: dict, data: dict | None = None) -> list[str]:
    """What is off-schema in one song's tags ([] = fine): the values suggest(), describe() and the tests rely on."""
    data = data or load()
    lanes, types = data["lanes"], data["edit_types"]
    out = []
    for k in ("stem", "title"):
        if not isinstance(s.get(k), str) or not s[k]:
            out.append(f"{k} missing")
    if s.get("lane") not in lanes:
        out.append(f"lane {s.get('lane')!r} is not a catalog lane ({', '.join(lanes)})")
    moods = s.get("moods")
    if not isinstance(moods, list) or not moods or not all(isinstance(m, str) and m for m in moods):
        out.append(f"moods {moods!r} must be a non-empty list of words")
    e = s.get("energy")
    if isinstance(e, bool) or not isinstance(e, int) or not 1 <= e <= 5:
        out.append(f"energy {e!r} must be a whole number 1-5")
    if s.get("vocals") not in VOCALS:
        out.append(f"vocals {s.get('vocals')!r} must be one of {', '.join(VOCALS)} (the main voice: a crooner or "
                   "'male' singer is sung, an instrumental is none; put details in the note)")
    fits = s.get("fits")
    if not isinstance(fits, list) or not fits or not set(fits) <= set(types):
        out.append(f"fits {fits!r} must be a non-empty list of edit types ({', '.join(types)})")
    if s.get("rating", "") not in RATING_WEIGHT:
        out.append(f"rating {s.get('rating')!r} must be one of {', '.join(repr(r) for r in RATING_WEIGHT)}")
    pairs = s.get("pairs") or {}
    if not isinstance(pairs, dict) or not set(pairs) <= set(types) or not set(pairs.values()) <= set(PAIR_WEIGHT):
        out.append(f"pairs {pairs!r} must map edit types to {', '.join(PAIR_WEIGHT)}")
    return out


def invalid(data: dict | None = None) -> list[str]:
    """'stem: problem' for every off-schema tag in the catalog, duplicate stems included."""
    data = data or load()
    out, seen = [], set()
    for i, s in enumerate(data["songs"]):
        name = s.get("stem") or f"song #{i}"
        if name in seen:
            out.append(f"{name}: stem used twice")
        seen.add(name)
        out += [f"{name}: {p}" for p in problems(s, data)]
    return out


def check(root: Path = ASSETS) -> list[Path]:
    """Song files under assets/*/music that the catalog has no entry for (tag them so they can be paired)."""
    from .musictaste import find_songs

    known = {s["stem"] for s in songs()}
    have = find_songs(root) + find_songs(root, only="music-taste")
    return [p for p in have if p.stem not in known]


def main(argv: list[str]) -> int:
    import argparse

    ap = argparse.ArgumentParser(prog="python -m edit_engine.musiccatalog")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("types")
    sp = sub.add_parser("suggest")
    sp.add_argument("text", nargs="?", default="")
    sp.add_argument("--type", dest="edit_type", choices=sorted(edit_types()))
    sp.add_argument("-n", type=int, default=8)
    sp.add_argument("--all", action="store_true", help="include catalogued songs that aren't on disk")
    sp.add_argument("--fresh", action="store_true", help="leave out songs another edit already uses")
    sp.add_argument("--any", action="store_true", help="also songs that are not trending TikTok sounds (last resort)")
    us = sub.add_parser("use")
    us.add_argument("stem")
    us.add_argument("edit", help="the edit's topic name, e.g. gojo")
    us.add_argument("--scene", default="", help="a hard-no song allowed because it is heard in this very scene")
    sub.add_parser("hardno")
    sh = sub.add_parser("show")
    sh.add_argument("stem")
    sub.add_parser("refresh")
    sub.add_parser("check")
    a = ap.parse_args(argv)
    if a.cmd == "types":
        for tid, et in edit_types().items():
            print(f"{tid:10s} {et['label']}: {et['about']}\n           music: {', '.join(et['lanes'])}")
    elif a.cmd == "suggest":
        wanted = [(a.edit_type, 1.0)] if a.edit_type else types_for(a.text)
        if not wanted:
            print("no edit type recognised; pass --type (see `types`)", file=sys.stderr)
            return 1
        print("edit type: " + ", ".join(f"{t} ({w:.1f})" for t, w in wanted))
        picks = suggest(a.text, edit_type=a.edit_type, n=a.n, on_disk=not a.all, fresh=a.fresh, any_song=a.any)
        for p in picks:
            print(p.line())
        if len(picks) < a.n and not a.any:
            print(f"(only {len(picks)} trending / liked songs fit. Fetch a trending sound: "
                  "`python -m edit_engine.trending list` then `trendlib fetch` / `trendlib tag`; `--any` shows the "
                  "rest, but a new edit refuses them)")
    elif a.cmd == "show":
        print(describe(a.stem) or f"{a.stem}: not in the catalog")
        f = find_file(a.stem)
        print(f"file: {f}" if f else "file: not on disk")
    elif a.cmd == "use":
        try:
            users = use(a.stem, a.edit, scene=a.scene)
        except ValueError as e:
            print(str(e), file=sys.stderr)
            return 1
        print(f"{a.stem}: used by {', '.join(users)}")
        s = song(a.stem)
        if s and tiktok_tier(s)[0] not in OK_TIERS:
            print(f"warning: {s['title']} is not a trending TikTok sound ({tiktok_tier(s)[1]}); a new edit's story "
                  f"spec refuses it (user rule {RULE})", file=sys.stderr)
    elif a.cmd == "hardno":
        counts: dict[str, int] = {}
        for s in songs():
            if w := hard_no(s):
                counts[w] = counts.get(w, 0) + 1
        for w, k in sorted(counts.items(), key=lambda x: -x[1]):
            print(f"{k:4d}  {w}")
    elif a.cmd == "refresh":
        print(f"{refresh()} songs updated from {', '.join(TASTE_PAGES + (PAIRING_PAGE,))}")
    elif a.cmd == "check":
        bad = invalid()
        if bad:
            print(f"{len(bad)} off-schema tag(s) in {CATALOG.name}:\n  " + "\n  ".join(bad), file=sys.stderr)
        miss = check()
        print("\n".join(str(p) for p in miss) or "every song on disk is catalogued")
        return 1 if bad else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
