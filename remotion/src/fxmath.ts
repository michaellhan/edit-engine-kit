// Pure, frame-deterministic math for the avant techniques (EditPlan `fx`, rendered by Avant.tsx).
// Unit tested in fxmath.test.ts. Python (src/edit_engine/avant) computes every frame; this only looks up and
// shapes geometry.
import {clamp01, ease} from './tracks';
import type {FxBox, FxEvent, FxKind, FxLayer, FxStep, Word} from './types';

export const PICTURE_KINDS: ReadonlySet<FxKind> = new Set(['remap', 'panels', 'mirror', 'portal', 'scan']);

/** Events active at `frame`, in plan order (later events draw on top). */
export function activeFx(fx: FxEvent[] | undefined, frame: number, picture: boolean): FxEvent[] {
  return (fx ?? []).filter(
    (e) => frame >= e.fromFrame && frame < e.fromFrame + e.durationFrames && PICTURE_KINDS.has(e.kind) === picture,
  );
}

/** Proxy frame of `layer` at local index i (holds the last entry; 0 when empty). */
export function layerFrame(layer: FxLayer | undefined, i: number): number {
  const f = layer?.frames ?? [];
  if (f.length === 0) return 0;
  return f[Math.max(0, Math.min(f.length - 1, Math.floor(i)))];
}

/** Progress in [0, 1] through an event: 0 on its first frame, 1 on its last. */
export function eventProgress(e: FxEvent, frame: number): number {
  return e.durationFrames <= 1 ? 1 : clamp01((frame - e.fromFrame) / (e.durationFrames - 1));
}

export const num = (e: FxEvent, key: string, dflt: number): number => {
  const v = e.params?.[key];
  return typeof v === 'number' && Number.isFinite(v) ? v : dflt;
};
export const str = (e: FxEvent, key: string, dflt: string): string => {
  const v = e.params?.[key];
  return typeof v === 'string' && v !== '' ? v : dflt;
};

/** The panels step showing at `frame` (last step starting at or before it) and the local index into it. */
export function stepAt(steps: FxStep[], frame: number): {step: FxStep; i: number; index: number} | null {
  let best = -1;
  for (let k = 0; k < steps.length; k++) if (steps[k].frame <= frame && (best < 0 || steps[k].frame >= steps[best].frame)) best = k;
  return best < 0 ? null : {step: steps[best], i: frame - steps[best].frame, index: best};
}

/** Word on screen at `frame`: the last word whose frame has come (null before the first). */
export function activeWord(words: Word[], frame: number): {word: Word; index: number} | null {
  let idx = -1;
  for (let k = 0; k < words.length; k++) if (words[k].frame <= frame) idx = k;
  return idx < 0 ? null : {word: words[idx], index: idx};
}

// --- portal: fly into a window of the held outer picture -------------------------------------------------

export type PortalGeometry = {zoom: number; fx: number; fy: number; rect: {x: number; y: number; w: number; h: number}};

/** The outer picture scales by `zoom` about (fx, fy); the inner shot fills `rect`. At p = 0 the inner shot is
 *  an s0-sized window centred on (px, py) (clamped inside the frame); at p = 1 it fills the screen exactly.
 *  The zoom is exponential in eased progress, so the dive reads as constant depth speed. */
export function portalGeometry(p: number, px: number, py: number, s0: number, W: number, H: number): PortalGeometry {
  const s = Math.min(0.9, Math.max(0.01, s0));
  const cx = Math.min(W - (s * W) / 2, Math.max((s * W) / 2, px));
  const cy = Math.min(H - (s * H) / 2, Math.max((s * H) / 2, py));
  const zoom = Math.pow(1 / s, ease('easeInOut', clamp01(p)));
  // fixed point F with F + (1/s)(P - F) = C
  const k = 1 / s;
  const fx = (k * cx - W / 2) / (k - 1);
  const fy = (k * cy - H / 2) / (k - 1);
  const w = s * zoom * W;
  const h = s * zoom * H;
  const rcx = fx + zoom * (cx - fx);
  const rcy = fy + zoom * (cy - fy);
  return {zoom, fx, fy, rect: {x: rcx - w / 2, y: rcy - h / 2, w, h}};
}

// --- scan: a line wipes the old picture away -------------------------------------------------------------

export type ScanDir = 'down' | 'up' | 'left' | 'right';

/** Position of the scan line (px along its axis) and the CSS inset() that keeps the not-yet-scanned part of
 *  the old picture. Linear: the scanner is a metronome. */
export function scanState(p: number, dir: ScanDir, W: number, H: number): {pos: number; inset: string; vertical: boolean} {
  const t = clamp01(p);
  switch (dir) {
    case 'up': {
      const pos = (1 - t) * H;
      return {pos, inset: `inset(0px 0px ${(H - pos).toFixed(1)}px 0px)`, vertical: false};
    }
    case 'left': {
      const pos = (1 - t) * W;
      return {pos, inset: `inset(0px ${(W - pos).toFixed(1)}px 0px 0px)`, vertical: true};
    }
    case 'right': {
      const pos = t * W;
      return {pos, inset: `inset(0px 0px 0px ${pos.toFixed(1)}px)`, vertical: true};
    }
    default: {
      const pos = t * H;
      return {pos, inset: `inset(${pos.toFixed(1)}px 0px 0px 0px)`, vertical: false};
    }
  }
}

// --- mirror: radial kaleidoscope -------------------------------------------------------------------------

export type Wedge = {clip: string; transform: string};

/** `segments` wedges around the centre (even count, >= 4). Wedge i shows the source wedge [90deg, 90deg + th)
 *  (pointing down, where a 9:16 frame is longest), rotated (even i) or reflected (odd i) into place, so
 *  neighbours mirror each other. Angles are clockwise in screen space, like CSS rotate(). */
export function wedges(segments: number, W: number, H: number): Wedge[] {
  const n = Math.max(4, Math.round(segments / 2) * 2);
  const th = 360 / n;
  const R = 2 * Math.hypot(W, H);
  const cx = W / 2;
  const cy = H / 2;
  const pt = (deg: number) => {
    const r = (deg * Math.PI) / 180;
    return `${(cx + R * Math.cos(r)).toFixed(1)}px ${(cy + R * Math.sin(r)).toFixed(1)}px`;
  };
  const out: Wedge[] = [];
  for (let i = 0; i < n; i++) {
    const a0 = i * th;
    // half-step overlap hides hairline seams between wedges
    const clip = `polygon(${cx}px ${cy}px, ${pt(a0 - 0.15)}, ${pt(a0 + th + 0.15)})`;
    // source wedge starts at 90deg: rotate it to 0 first, then into wedge i
    const transform =
      i % 2 === 0 ? `rotate(${a0}deg) rotate(-90deg)` : `rotate(${a0}deg) scaleY(-1) rotate(${-th}deg) rotate(-90deg)`;
    out.push({clip, transform});
  }
  return out;
}

/** Scale the source needs so the downward source wedge reaches every screen corner without showing edges. */
export function mirrorScale(segments: number, W: number, H: number): number {
  const n = Math.max(4, Math.round(segments / 2) * 2);
  const th = (2 * Math.PI) / n;
  const halfDiag = Math.hypot(W, H) / 2;
  return 1.02 * Math.max(halfDiag / (H / 2), (halfDiag * Math.sin(th)) / (W / 2), 1);
}

/** Rotation (deg) of the whole kaleidoscope: it snaps by `step` degrees at each snap frame (eased over `ease`
 *  frames) and drifts `spin` degrees per frame. */
export function mirrorRotation(snaps: number[], frame: number, step: number, easeFrames: number, spin: number, from: number): number {
  let rot = spin * (frame - from);
  for (const s of snaps) {
    if (frame < s) continue;
    rot += step * ease('easeOutExpo', easeFrames <= 0 ? 1 : (frame - s) / easeFrames);
  }
  return rot;
}

// --- boxes (redact / hud) --------------------------------------------------------------------------------

/** Whether `box` shows at `frame`, and its entrance progress (0..1 over `grow` frames). */
export function boxState(box: FxBox, frame: number, grow: number): {on: boolean; t: number} {
  const age = frame - box.fromFrame;
  if (age < 0 || age >= box.durationFrames) return {on: false, t: 0};
  return {on: true, t: grow <= 0 ? 1 : clamp01((age + 1) / grow)};
}

// --- typeMask --------------------------------------------------------------------------------------------

/** Exponential dive scale over the last `dive` frames of a word's window (1 before). */
export function diveScale(frame: number, end: number, dive: number, maxZoom: number): number {
  if (dive <= 0 || frame < end - dive) return 1;
  const p = clamp01((frame - (end - dive) + 1) / dive);
  return Math.pow(Math.max(1, maxZoom), ease('easeInExpo', p));
}

/** The inked pixel deepest inside the glyphs (two-pass chamfer distance), ties broken toward the centre.
 *  `mask[y * w + x]` is true where ink is. Returns null for an empty mask. */
export function deepestInk(mask: ArrayLike<boolean | number>, w: number, h: number): {x: number; y: number} | null {
  const INF = 1e9;
  const d = new Float64Array(w * h);
  for (let i = 0; i < w * h; i++) d[i] = mask[i] ? INF : 0;
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      if (d[i] === 0) continue;
      let v = d[i];
      v = Math.min(v, (x > 0 ? d[i - 1] : 0) + 1, (y > 0 ? d[i - w] : 0) + 1);
      v = Math.min(v, (x > 0 && y > 0 ? d[i - w - 1] : 0) + 1.414, (x < w - 1 && y > 0 ? d[i - w + 1] : 0) + 1.414);
      d[i] = v;
    }
  for (let y = h - 1; y >= 0; y--)
    for (let x = w - 1; x >= 0; x--) {
      const i = y * w + x;
      if (d[i] === 0) continue;
      let v = d[i];
      v = Math.min(v, (x < w - 1 ? d[i + 1] : 0) + 1, (y < h - 1 ? d[i + w] : 0) + 1);
      v = Math.min(v, (x < w - 1 && y < h - 1 ? d[i + w + 1] : 0) + 1.414, (x > 0 && y < h - 1 ? d[i + w - 1] : 0) + 1.414);
      d[i] = v;
    }
  let best: {x: number; y: number} | null = null;
  let bd = 0;
  let bc = INF;
  for (let y = 0; y < h; y++)
    for (let x = 0; x < w; x++) {
      const v = d[y * w + x];
      if (v <= 0) continue;
      const c = Math.hypot(x - w / 2, y - h / 2);
      if (v > bd + 1e-9 || (Math.abs(v - bd) <= 1e-9 && c < bc)) {
        best = {x, y};
        bd = v;
        bc = c;
      }
    }
  return best;
}

// --- consent / hud helpers -------------------------------------------------------------------------------

/** HH:MM:SS:FF surveillance timecode for a frame count. */
export function timecode(frames: number, fps: number): string {
  const f = Math.max(0, Math.floor(frames));
  const ff = f % fps;
  const s = Math.floor(f / fps);
  const p2 = (x: number) => String(x).padStart(2, '0');
  return `${p2(Math.floor(s / 3600) % 24)}:${p2(Math.floor(s / 60) % 60)}:${p2(s % 60)}:${p2(ff)}`;
}

// --- timeline (the edit showing its own EDL) ---

/** x (px) of timeline frame f in a scrolling NLE view: the playhead sits at `anchor` of the width and the
 *  view spans `windowFrames`. */
export function timelineX(f: number, playhead: number, W: number, windowFrames: number, anchor = 0.36): number {
  return anchor * W + ((f - playhead) / Math.max(1, windowFrames)) * W;
}

/** 0..1 progress of a clip block being dragged into place; it starts `lead` frames before its first frame
 *  and lands exactly on it (the cut). */
export function dragIn(frame: number, from: number, lead: number): number {
  if (lead <= 0) return 1;
  return clamp01((frame - (from - lead)) / lead);
}

/** Waveform level 0..1 at timeline frame f from the planner's char-coded energy string ('!' = 0, '~' = 1). */
export function waveAt(wave: string, f: number): number {
  if (!wave) return 0;
  const i = Math.min(Math.max(Math.round(f), 0), wave.length - 1);
  return clamp01((wave.charCodeAt(i) - 33) / 93);
}
