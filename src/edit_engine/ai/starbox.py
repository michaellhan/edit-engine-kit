"""Where is the star in this shot? One frame per planned star shot, batched, cached, budgeted.

The footage tagger's subject box is the frame's main subject by Gemini's judgement, which in sports footage is
often another player (critic, NBA: "9:16 fill-crops show empty court, referees, opposing players, or teammates'
hair instead of Wemby"). For the shots a plan actually uses, this asks for the named star's box, and the crop
tracker centres on it. The model only locates a person in a still; it never touches timing.
"""

from __future__ import annotations

import json
import logging
import tempfile
from pathlib import Path

from pydantic import BaseModel, Field

from ..media import ffmpeg
from .gemini import GeminiClient, GeminiUnavailable, Image

log = logging.getLogger(__name__)

BATCH = 12
FRAME_W = 512


class StarBox(BaseModel):
    id: str
    visible: bool = False
    box_2d: list[float] | None = Field(default=None, description="[ymin, xmin, ymax, xmax] of the person, 0-1000")


class StarBoxes(BaseModel):
    boxes: list[StarBox]


PROMPT = """Each image below is one frame from a video about {star}, labelled with an id and what the footage
tagger saw in that shot. In each, find {star}.
- visible: true if {star} is in the frame. Identify them by face, or by jersey number, team uniform, build, hair
  or context (e.g. the tallest player in their team's colours) - broadcast frames rarely show faces clearly.
  false only if they are not in this frame.
- box_2d: {star}'s bounding box (head to feet as far as visible) as [ymin, xmin, ymax, xmax], normalized to 0-1000.
Use exactly the ids given; one entry per image.
"""


def frame_jpeg(path: str, t: float, width: int = FRAME_W) -> bytes:
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "f.jpg"
        ffmpeg(["-ss", f"{max(0.0, t):.3f}", "-i", path, "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "4",
                str(out)])
        return out.read_bytes()


def _ident(path: str) -> tuple[int, int]:
    try:
        st = Path(path).stat()
        return st.st_size, int(st.st_mtime)
    except OSError:
        return 0, 0


def valid_box(box, aspect: float = 16 / 9) -> list[float] | None:
    """[x0, y0, x1, y1] (0-1) or None. A person is not much wider than tall: a box whose pixel width exceeds
    1.4x its height is a misread (the model mixed up its axes: NBA boxes came back as flat strips across the
    court), and a box spanning the whole width says nothing about where to crop."""
    if not box or len(box) != 4:
        return None
    x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
    w, h = x1 - x0, y1 - y0
    if w < 0.01 or h < 0.01 or w > 0.95 or w * aspect > 1.4 * h:
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def from_box_2d(b) -> list[float] | None:
    """Gemini's native detection box [ymin, xmin, ymax, xmax] in 0-1000 -> [x0, y0, x1, y1] in 0-1."""
    if not b or len(b) != 4:
        return None
    y0, x0, y1, x1 = (float(v) / 1000.0 for v in b)
    return [x0, y0, x1, y1]


def star_boxes(client: GeminiClient | None, items: list[tuple], star: str,
               batch: int = BATCH) -> dict[str, list[float]]:
    """items: (segment id, source path, source time[, width / height[, tagger description]]) -> {segment id: star box [x0, y0, x1,
    y1]} for frames where the star is visible. Empty without a client, past the budget or on any failure (the
    tracker keeps its own subject)."""
    if client is None or not client.available or not items or not star:
        return {}
    out: dict[str, list[float]] = {}
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]

        def images(chunk=chunk) -> list[Image]:
            return [Image(data=frame_jpeg(it[1], it[2]), label=f"id {it[0]}" + (f" ({it[4][:160]})" if len(it) > 4
                                                                                   and it[4] else "") + ":")
                    for it in chunk]

        key = json.dumps(["box_2d+desc", star, FRAME_W,
                          *[(it[0], it[1], *_ident(it[1]), round(it[2], 3), *it[4:5]) for it in chunk]])
        try:
            res = client.generate("analysis", PROMPT.format(star=star), StarBoxes, images=images, images_key=key,
                                  temperature=0.1)
        except (GeminiUnavailable, OSError, RuntimeError) as exc:
            log.info("star boxes skipped: %s", exc)
            break
        aspect = {it[0]: (it[3] if len(it) > 3 and it[3] else 16 / 9) for it in chunk}
        for b in res.boxes:
            box = valid_box(from_box_2d(b.box_2d), aspect[b.id]) if b.visible and b.id in aspect else None
            if box:
                out[b.id] = box
    return out


SUBJECT_PROMPT = """Each image below is one frame of a shot used in a vertical (9:16) short-form edit, labelled
with an id and what the footage tagger saw in that shot. For each, box the essential subject: what a viewer must
see to understand the shot (e.g. the operator and the map screen he works on, the jet, the truck, the speaker,
the robot) - tight around it, not the whole scene and not empty background.
- box_2d: [ymin, xmin, ymax, xmax], normalized to 0-1000.
- visible: false only if the frame shows nothing identifiable (pure texture, blur, black).
Use exactly the ids given; one entry per image.
"""


def subject_box(box) -> list[float] | None:
    """[x0, y0, x1, y1] (0-1) of a located shot subject, or None for a degenerate or whole-frame box (says
    nothing about where to crop). Unlike a person, a subject may be wide (a truck, a row of screens)."""
    if not box or len(box) != 4:
        return None
    x0, y0, x1, y1 = (min(1.0, max(0.0, float(v))) for v in box)
    w, h = x1 - x0, y1 - y0
    if w < 0.02 or h < 0.02 or (w > 0.95 and h > 0.95):
        return None
    return [round(x0, 4), round(y0, 4), round(x1, 4), round(y1, 4)]


def subject_boxes(client: GeminiClient | None, items: list[tuple], batch: int = BATCH) -> dict[str, list[float]]:
    """items: (segment id, source path, source time[, width / height[, tagger description]]) -> {segment id:
    subject box [x0, y0, x1, y1]}. The footage tagger's own subject box comes back as a full-height strip that
    lands between the things that matter (Palantir: between the operator and his map screens, between a woman
    and her laptop), so crops of b-roll missed their subject in every topic. Empty without a client, past the
    budget or on any failure."""
    if client is None or not client.available or not items:
        return {}
    out: dict[str, list[float]] = {}
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]

        def images(chunk=chunk) -> list[Image]:
            return [Image(data=frame_jpeg(it[1], it[2]), label=f"id {it[0]}" + (f" ({it[4][:160]})" if len(it) > 4
                                                                                   and it[4] else "") + ":")
                    for it in chunk]

        key = json.dumps(["subject box_2d", FRAME_W,
                          *[(it[0], it[1], *_ident(it[1]), round(it[2], 3), *it[4:5]) for it in chunk]])
        try:
            res = client.generate("analysis", SUBJECT_PROMPT, StarBoxes, images=images, images_key=key,
                                  temperature=0.1)
        except (GeminiUnavailable, OSError, RuntimeError) as exc:
            log.info("subject boxes skipped: %s", exc)
            break
        ids = {it[0] for it in chunk}
        for b in res.boxes:
            box = subject_box(from_box_2d(b.box_2d)) if b.visible and b.id in ids else None
            if box:
                out[b.id] = box
    return out


ACTION_PROMPT = """Each image below is one frame of a landscape shot that will be cropped to a vertical 9:16 frame
for a short-form edit, labelled with an id and what the footage tagger saw in that shot. For each, box the ACTION:
the smallest region a viewer must see to get the moment - e.g. the player with the ball and the rim he attacks,
the shooter and the defender blocking him, the dunk at the rim, the player celebrating, the jet, the speaker, the
screen being pointed at.{star_line} Leave out crowds, benches, scoreboards, ads and empty floor unless they are
the point of the shot.
- box_2d: [ymin, xmin, ymax, xmax], normalized to 0-1000.
- visible: false if the frame shows no clear action or subject (a crowd wide, blur, black, a graphic wipe).
Use exactly the ids given; one entry per image.
"""


def action_boxes(client: GeminiClient | None, items: list[tuple], star: str = "",
                 batch: int = BATCH) -> dict[str, list[float]]:
    """items: (frame id, source path, source time[, width / height[, tagger description]]) -> {frame id: action
    box [x0, y0, x1, y1]}: where the moment happens at that instant (the crop follows it). Frames are taken
    inside the span a clip really plays, unlike star/subject boxes (one frame at the segment midpoint). Empty
    without a client, past the budget or on any failure."""
    if client is None or not client.available or not items:
        return {}
    star_line = (f" If {star} is in the frame and part of the moment, the box includes {star}." if star else "")
    out: dict[str, list[float]] = {}
    for i in range(0, len(items), batch):
        chunk = items[i:i + batch]

        def images(chunk=chunk) -> list[Image]:
            return [Image(data=frame_jpeg(it[1], it[2]), label=f"id {it[0]}" + (f" ({it[4][:160]})" if len(it) > 4
                                                                                   and it[4] else "") + ":")
                    for it in chunk]

        key = json.dumps(["action box_2d", star, FRAME_W,
                          *[(it[0], it[1], *_ident(it[1]), round(it[2], 3), *it[4:5]) for it in chunk]])
        try:
            res = client.generate("analysis", ACTION_PROMPT.format(star_line=star_line), StarBoxes, images=images,
                                  images_key=key, temperature=0.1)
        except (GeminiUnavailable, OSError, RuntimeError) as exc:
            log.info("action boxes skipped: %s", exc)
            break
        ids = {it[0] for it in chunk}
        for b in res.boxes:
            box = subject_box(from_box_2d(b.box_2d)) if b.visible and b.id in ids else None
            if box:
                out[b.id] = box
    return out
