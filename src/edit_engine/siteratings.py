"""The user's own ratings from the site gallery (www.michael-han.com/edits), as `sitegallery pull` saved them.

The gallery is open to everyone, so a stranger's rating must not count as the user's verdict. Each browser sends
a random id (localStorage "edits-device" on that browser), and the ratings worker keeps each browser's ratings
apart (`byDevice` in work/feedback/site_edits_ratings.json). Only the browsers listed in ~/.edits/devices (one id
per line, # comments allowed) feed the taste model and take edits off the review queue.
"""

from __future__ import annotations

import sys
from pathlib import Path

DEVICES = Path.home() / ".edits" / "devices"


def owner_devices(path: Path | None = None) -> set[str]:
    try:
        lines = (path or DEVICES).read_text().splitlines()
    except OSError:
        return set()
    return {line.split("#", 1)[0].strip() for line in lines} - {""}


def owner_ratings(data: dict, devices: set[str] | None = None) -> dict[str, dict]:
    """{edit id: rating} from the user's browsers only, newest per edit."""
    devices = owner_devices() if devices is None else devices
    if not devices and (data.get("ratings") or data.get("byDevice")):
        print(f"(site ratings skipped: no browser of yours is listed in {DEVICES})", file=sys.stderr)
    by_device = data.get("byDevice")
    if not isinstance(by_device, dict):
        # Pulled before the worker kept browsers apart: each rating carries the browser that wrote it last.
        return {k: v for k, v in (data.get("ratings") or {}).items() if isinstance(v, dict) and v.get("d") in devices}
    out: dict[str, dict] = {}
    for d in devices:
        for k, v in (by_device.get(d) or {}).items():
            if isinstance(v, dict) and (k not in out or str(v.get("t", "")) > str(out[k].get("t", ""))):
                out[k] = v
    return out
