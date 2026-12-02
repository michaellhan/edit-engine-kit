// Transition windows and per-frame transition looks (EditPlan v3 `clip.transitionIn`).
// A transition into clip i is centred on its cut C = clips[i].fromFrame and spans [C - half, C + half).
// Pure and frame-deterministic; unit tested in transitions.test.ts.
import {random} from 'remotion';
import {clamp01, ease} from './tracks';
import type {Clip, Transition, TransitionKind} from './types';

export const CUT: Transition = {kind: 'cut', frames: 0, direction: 'left', intensity: 1};

/** Kinds that show both clips at once (need preRoll on the incoming and postRoll on the outgoing clip). */
export const OVERLAP_KINDS: ReadonlySet<TransitionKind> = new Set(['whip', 'zoomThrough', 'glitch', 'blur', 'match']);

export type CutWindow = {
  index: number; // incoming clip index
  cut: number; // timeline frame of the cut (incoming clip's fromFrame)
  half: number; // window = [cut - half, cut + half); 0 = plain cut
  overlap: boolean; // both clips mounted inside the window
  t: Transition;
};

/** One window per clip (index i = transition into clip i). Half-widths are clamped so windows never overlap
 *  each other (each takes at most half of either neighbouring clip) and, for overlapping kinds, never need
 *  more proxy material than preRoll / postRoll provide. Clip 0 only supports flash / dipBlack (from black). */
export function cutWindows(clips: Clip[]): CutWindow[] {
  return clips.map((clip, i) => {
    const t = clip.transitionIn ?? CUT;
    const none: CutWindow = {index: i, cut: clip.fromFrame, half: 0, overlap: false, t: CUT};
    if (t.kind === 'cut' || !(t.frames >= 2)) return none;
    let half = Math.floor(t.frames / 2);
    half = Math.min(half, Math.floor(clip.durationFrames / 2));
    if (i === 0) {
      if (t.kind !== 'flash' && t.kind !== 'dipBlack') return none;
      return half > 0 ? {index: i, cut: clip.fromFrame, half, overlap: false, t} : none;
    }
    const prev = clips[i - 1];
    half = Math.min(half, Math.floor(prev.durationFrames / 2));
    const overlap = OVERLAP_KINDS.has(t.kind);
    if (overlap) half = Math.min(half, clip.preRoll ?? 0, prev.postRoll ?? 0);
    if (half <= 0) return none;
    return {index: i, cut: clip.fromFrame, half, overlap, t};
  });
}

/** Timeline range [start, end) in which clip i is mounted (decoded). */
export function layerRange(clips: Clip[], windows: CutWindow[], i: number): [number, number] {
  const c = clips[i];
  const w = windows[i];
  const next = windows[i + 1];
  const start = c.fromFrame - (w && w.overlap ? w.half : 0);
  const end = c.fromFrame + c.durationFrames + (next && next.overlap ? next.half : 0);
  return [start, end];
}

export type ActiveTransition = {w: CutWindow; p: number};

/** The transition window containing `frame` (at most one) and progress p in (0, 1); p crosses 0.5 at the cut. */
export function transitionAt(windows: CutWindow[], frame: number): ActiveTransition | null {
  for (const w of windows) {
    if (w.half <= 0) continue;
    const start = w.cut - w.half;
    if (frame >= start && frame < w.cut + w.half) return {w, p: (frame - start + 0.5) / (2 * w.half)};
  }
  return null;
}

export type LayerFx = {x: number; y: number; scale: number; opacity: number};
export type GlobalFx = {
  blurX: number; // px, directional/gaussian blur on the picture container
  blurY: number;
  rgbSplit: number; // px channel offset
  glitch: number; // 0..1 slice displacement
  jitterX: number;
  jitterY: number;
  brightness: number; // multiplier
  scale: number; // multiplier (hides blurred / displaced edges)
};
export type TransitionLook = {
  out: LayerFx;
  in: LayerFx;
  global: GlobalFx;
  overlay: {color: string; opacity: number} | null;
};

export const NEUTRAL_LAYER: Readonly<LayerFx> = {x: 0, y: 0, scale: 1, opacity: 1};
export const NEUTRAL_GLOBAL: Readonly<GlobalFx> = {
  blurX: 0, blurY: 0, rgbSplit: 0, glitch: 0, jitterX: 0, jitterY: 0, brightness: 1, scale: 1,
};

const DIRS = {left: [-1, 0], right: [1, 0], up: [0, -1], down: [0, 1]} as const;

const smoothstep = (a: number, b: number, x: number) => {
  const t = clamp01((x - a) / (b - a));
  return t * t * (3 - 2 * t);
};

/** Triangle peaking at the cut (p = 0.5): 0 at the window edges, 1 at the centre. */
export const tri = (p: number) => clamp01(1 - Math.abs(2 * p - 1));

/** How the outgoing / incoming layers, the picture container and overlays look at progress p. Before the cut
 *  (p < 0.5) hard-switch kinds show only the outgoing clip, after it only the incoming clip. */
export function transitionLook(
  w: CutWindow,
  p: number,
  frame: number,
  width: number,
  height: number,
  flashColor = '#ffffff',
): TransitionLook {
  const k = Math.max(0, w.t.intensity ?? 1);
  const before = p < 0.5;
  const out: LayerFx = {...NEUTRAL_LAYER, opacity: before ? 1 : 0};
  const inn: LayerFx = {...NEUTRAL_LAYER, opacity: before ? 0 : 1};
  const g: GlobalFx = {...NEUTRAL_GLOBAL};
  let overlay: TransitionLook['overlay'] = null;
  const tp = tri(p);

  switch (w.t.kind) {
    case 'whip': {
      // Both clips slide together like one fast pan; blur follows the (normalised) velocity.
      const [dx, dy] = DIRS[w.t.direction] ?? DIRS.left;
      const e = ease('easeInOut', p);
      const vel = p < 0.5 ? 4 * p * p : 4 * (1 - p) * (1 - p); // easeInOut' / max
      const v = Math.pow(vel, 0.55);
      out.x = dx * width * e;
      out.y = dy * height * e;
      inn.x = -dx * width * (1 - e);
      inn.y = -dy * height * (1 - e);
      out.opacity = 1;
      inn.opacity = 1;
      const blur = 85 * k * v;
      g.blurX = dx !== 0 ? blur : 4 * v;
      g.blurY = dy !== 0 ? blur : 4 * v;
      g.scale = 1 + 0.1 * k * v;
      g.rgbSplit = 7 * k * v;
      break;
    }
    case 'zoomThrough': {
      const q = clamp01(p * 2);
      const r = clamp01(p * 2 - 1);
      out.scale = 1 + 1.6 * k * (0.35 * ease('easeIn', q) + 0.65 * ease('easeInExpo', q));
      inn.scale = 1 + 1.6 * k * (1 - ease('easeOutExpo', r));
      out.opacity = 1;
      inn.opacity = smoothstep(0.4, 0.6, p);
      g.blurX = g.blurY = 26 * k * Math.pow(tp, 1.4);
      g.brightness = 1 + 0.35 * k * tp * tp;
      g.rgbSplit = 5 * k * tp;
      break;
    }
    case 'glitch': {
      // Hard switch with flicker frames of the other clip, RGB split, slice displacement and jitter.
      const r = random(`glf-${w.cut}-${frame}`);
      const swap = r < 0.45 * tp;
      out.opacity = before !== swap ? 1 : 0;
      inn.opacity = out.opacity ? 0 : 1;
      const amt = k * Math.max(0.25, Math.pow(tp, 0.8));
      g.rgbSplit = 34 * amt;
      g.glitch = Math.min(1, amt);
      g.jitterX = (random(`glx-${w.cut}-${frame}`) - 0.5) * 2 * 26 * amt;
      g.jitterY = (random(`gly-${w.cut}-${frame}`) - 0.5) * 2 * 8 * amt;
      g.scale = 1 + 0.05 * amt;
      break;
    }
    case 'flash': {
      overlay = {color: flashColor, opacity: clamp01(k * Math.pow(tp, 1.6) * 1.15)};
      g.brightness = 1 + 0.9 * k * tp * tp;
      g.scale = 1 + 0.04 * k * tp;
      break;
    }
    case 'dipBlack': {
      overlay = {color: '#000000', opacity: ease('easeInOut', clamp01(tp * 1.35))};
      break;
    }
    case 'blur': {
      out.opacity = 1;
      inn.opacity = smoothstep(0.3, 0.7, p);
      out.scale = 1 + 0.06 * k * ease('easeIn', clamp01(p * 2));
      inn.scale = 1 + 0.06 * k * (1 - ease('easeOut', clamp01(p * 2 - 1)));
      g.blurX = g.blurY = 30 * k * Math.pow(tp, 1.2);
      break;
    }
    case 'match': {
      out.opacity = 1;
      inn.opacity = ease('easeInOut', p);
      break;
    }
    default:
      break;
  }
  return {out, in: inn, global: g, overlay};
}
