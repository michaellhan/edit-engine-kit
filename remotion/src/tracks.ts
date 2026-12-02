// Keyframed property tracks (EditPlan v3 `tracks`): easing curves, interpolation, per-target state.
// Pure and frame-deterministic; unit tested in tracks.test.ts.
import {random} from 'remotion';
import type {Easing, Keyframe, Track, TrackProp} from './types';

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));

const EXPO0 = Math.pow(2, -10);

/** Easing curve on t in [0, 1] (clamped). Endpoints are exact: ease(e, 0) = 0, ease(e, 1) = 1. */
export function ease(name: Easing, t: number): number {
  const x = clamp01(t);
  switch (name) {
    case 'linear':
      return x;
    case 'easeIn':
      return x * x * x;
    case 'easeOut':
      return 1 - Math.pow(1 - x, 3);
    case 'easeInOut':
      return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
    case 'easeInExpo':
      // normalised so f(0) = 0 exactly
      return x <= 0 ? 0 : x >= 1 ? 1 : (Math.pow(2, 10 * x - 10) - EXPO0) / (1 - EXPO0);
    case 'easeOutExpo':
      return x <= 0 ? 0 : x >= 1 ? 1 : (1 - Math.pow(2, -10 * x)) / (1 - EXPO0);
    case 'hold':
      return x < 1 ? 0 : 1;
    default:
      return x;
  }
}

/** Value of a keyframed curve at `frame`. Holds before the first / after the last keyframe; the easing of
 *  keyframe k shapes the segment ending at k. Keyframes sharing a frame: the later one wins from that frame. */
export function keyframeValue(kfs: Keyframe[], frame: number, neutral: number): number {
  if (!kfs || kfs.length === 0) return neutral;
  let k = kfs;
  for (let i = 1; i < k.length; i++) {
    if (k[i].frame < k[i - 1].frame) {
      k = [...kfs].sort((a, b) => a.frame - b.frame);
      break;
    }
  }
  if (frame < k[0].frame) return k[0].value;
  const last = k[k.length - 1];
  if (frame >= last.frame) return last.value;
  // last index with k[i].frame <= frame
  let lo = 0;
  let hi = k.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (k[mid].frame <= frame) lo = mid;
    else hi = mid - 1;
  }
  const a = k[lo];
  const b = k[lo + 1];
  const t = (frame - a.frame) / (b.frame - a.frame);
  return a.value + (b.value - a.value) * ease(b.easing ?? 'easeInOut', t);
}

export type TrackState = Record<TrackProp, number>;

const MULTIPLIERS: ReadonlySet<TrackProp> = new Set(['scale', 'brightness', 'contrast', 'saturate', 'opacity']);

export const NEUTRAL: Readonly<TrackState> = {
  scale: 1,
  x: 0,
  y: 0,
  rotation: 0,
  blur: 0,
  rgbSplit: 0,
  brightness: 1,
  contrast: 1,
  saturate: 1,
  shake: 0,
  opacity: 1,
  glitch: 0,
};

export const neutralOf = (prop: TrackProp): number => NEUTRAL[prop] ?? 0;

/** Group tracks by target ('global' or a clip id). */
export function tracksByTarget(tracks: Track[] | undefined): Map<string, Track[]> {
  const m = new Map<string, Track[]>();
  for (const t of tracks ?? []) {
    const key = t.target || 'global';
    const list = m.get(key);
    if (list) list.push(t);
    else m.set(key, [t]);
  }
  return m;
}

/** Combined property state of `tracks` at `frame`: several tracks on one prop multiply (multipliers) or add
 *  (offsets). Returns neutral values for props without tracks. */
export function trackState(tracks: Track[] | undefined, frame: number): TrackState {
  const s: TrackState = {...NEUTRAL};
  for (const t of tracks ?? []) {
    if (!(t.prop in NEUTRAL)) continue;
    const v = keyframeValue(t.keyframes, frame, neutralOf(t.prop));
    if (MULTIPLIERS.has(t.prop)) s[t.prop] *= v;
    else s[t.prop] += v;
  }
  return s;
}

/** Deterministic per-frame jitter of amplitude `amp` px. */
export function shakeOffset(amp: number, frame: number, key: string): {x: number; y: number} {
  if (amp <= 0) return {x: 0, y: 0};
  return {
    x: (random(`tsx-${key}-${frame}`) - 0.5) * 2 * amp,
    y: (random(`tsy-${key}-${frame}`) - 0.5) * 2 * amp,
  };
}

/** Extra scale so a w x h layer rotated by `rotDeg` and offset by (x, y) still covers the w x h frame. */
export function coverScale(w: number, h: number, x: number, y: number, rotDeg: number): number {
  const r = (Math.abs(rotDeg) * Math.PI) / 180;
  const c = Math.cos(r);
  const s = Math.sin(r);
  const rot = rotDeg === 0 ? 1 : Math.max(c + (h / w) * s, c + (w / h) * s);
  return rot + (2 * Math.abs(x)) / w + (2 * Math.abs(y)) / h;
}
