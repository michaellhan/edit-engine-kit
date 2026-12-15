// Pure, frame-deterministic math for designed cards (Cards.tsx): the homa_dsp motivation card montage
// (definition, toggle, branch, highlight, stack, chat, pin, statement, sketch pop) and the isaac3or overlays
// (dictionary panel, symbol stamp, evidence snippet). Every value is a function of the card-local frame.

export const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
export const easeOut = (p: number) => 1 - Math.pow(1 - clamp01(p), 3);
export const easeIn = (p: number) => Math.pow(clamp01(p), 3);
export const easeInOut = (p: number) => {
  const x = clamp01(p);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};
/** Overshoots a little past 1 before settling (a pop). */
export const backOut = (p: number, k = 1.6) => {
  const x = clamp01(p) - 1;
  return 1 + (k + 1) * x * x * x + k * x * x;
};

export type CardEnter = 'blur' | 'pop' | 'fade' | 'none';
export type CardExit = 'zoom' | 'blur' | 'fade' | 'none';
export type Motion = {scale: number; blur: number; opacity: number};

export const NEUTRAL: Motion = {scale: 1, blur: 0, opacity: 1};

/** Entrance over the first frames: 'blur' = a rack-focus settle (1.18x, 16 px blur -> sharp), the homa cards;
 * 'pop' = a small overshooting pop; 'fade' = opacity only. */
export function enterMotion(kind: CardEnter, t: number): Motion {
  if (kind === 'blur') {
    const p = easeOut(t / 7);
    return {scale: 1.18 - 0.18 * p, blur: 16 * (1 - p), opacity: clamp01((t + 1) / 4)};
  }
  if (kind === 'pop') {
    const p = clamp01(t / 8);
    return {scale: 0.55 + 0.45 * backOut(p), blur: 0, opacity: clamp01((t + 1) / 3)};
  }
  if (kind === 'fade') return {scale: 1, blur: 0, opacity: clamp01((t + 1) / 6)};
  return NEUTRAL;
}

/** Exit over the last frames (`left` = frames until the card ends, 1 on its last frame): 'zoom' = the
 * zoom-through whoosh into the next card (scale up, motion blur, fade). */
export function exitMotion(kind: CardExit, left: number): Motion {
  const n = kind === 'zoom' ? 5 : 6;
  const q = clamp01((n - left + 1) / n);
  if (kind === 'none' || q <= 0) return NEUTRAL;
  if (kind === 'zoom') return {scale: 1 + 0.9 * easeIn(q), blur: 22 * q, opacity: 1 - 0.85 * q};
  if (kind === 'blur') return {scale: 1, blur: 18 * q, opacity: 1 - q};
  return {scale: 1, blur: 0, opacity: 1 - q};
}

/** Combined motion of a card at local frame t of d (enter, exit, and a slow push of `drift` over its life). */
export function cardMotion(enter: CardEnter, exit: CardExit, t: number, d: number, drift = 0.05): Motion {
  const a = enterMotion(enter, t);
  const b = exitMotion(exit, d - t);
  const push = 1 + drift * clamp01(t / Math.max(1, d));
  return {scale: a.scale * b.scale * push, blur: a.blur + b.blur, opacity: a.opacity * b.opacity};
}

/** 0..1 progress of a step that starts at frame `start` and takes `len` frames. */
export const step = (t: number, start: number, len: number) => clamp01((t - start) / Math.max(1, len));

/** How many of n items (words, lines, repeats) are shown at local frame t: the first at `first`, then one every
 * `every` frames. */
export function revealCount(n: number, t: number, first: number, every: number): number {
  if (t < first) return 0;
  return Math.min(n, 1 + Math.floor((t - first) / Math.max(1, every)));
}

/** Toggle switch position 0 (off) .. 1 (on) for a switch that goes from `from` to `to` at fraction `flipAt` of
 * the card, sliding over 5 frames. */
export function togglePos(from: boolean, to: boolean, t: number, d: number, flipAt = 0.4): number {
  const p = easeInOut(step(t, Math.round(flipAt * d), 5));
  const a = from ? 1 : 0;
  const b = to ? 1 : 0;
  return a + (b - a) * p;
}

/** Mix two #rrggbb colours (p = 0 -> a, 1 -> b). */
export function mixHex(a: string, b: string, p: number): string {
  const pa = parseInt(a.slice(1), 16);
  const pb = parseInt(b.slice(1), 16);
  const ch = (v: number, s: number) => (v >> s) & 255;
  const m = (s: number) => Math.round(ch(pa, s) + (ch(pb, s) - ch(pa, s)) * clamp01(p));
  return `#${((m(16) << 16) | (m(8) << 8) | m(0)).toString(16).padStart(6, '0')}`;
}

/** The sketch / image pop: a small card (s0) that holds, then grows to s1 starting at fraction growAt over
 * 8 frames (homa: the pencil Sisyphus appears small over the hook, then fills the screen). */
export function popScale(t: number, d: number, s0 = 0.34, s1 = 1, growAt = 0.4): number {
  const appear = 0.6 + 0.4 * backOut(clamp01(t / 6));
  const g = easeOut(step(t, Math.round(growAt * d), 8));
  return (s0 + (s1 - s0) * g) * (t < 6 ? appear : 1);
}

/** Flash card opacity: fully opaque for `hold` frames, then a tint that fades from `tail` to 0. With `rise` it runs
 * the other way: the colour floods in over `rise` frames and stays to the cut (the white-out that ends a scene). */
export function flashOpacity(t: number, d: number, hold = 2, tail = 0.45, rise = 0): number {
  if (rise > 0) return clamp01((t + 1) / rise) ** 2;
  if (t < hold) return 1;
  return tail * (1 - clamp01((t - hold) / Math.max(1, d - hold)));
}

/** Branch card phases: the tree draws in three stages over the first `drawShare` of the card, then the camera
 * pushes into the chosen leaf. Returns [rootLine, midLines, leafLines, push] each 0..1. */
export function branchPhases(t: number, d: number, drawShare = 0.7): [number, number, number, number] {
  const D = Math.max(3, Math.round(d * drawShare));
  const s = D / 3;
  return [easeOut(step(t, 0, s)), easeOut(step(t, s, s)), easeOut(step(t, 2 * s, s)), easeInOut(step(t, D, d - D))];
}

/** Font size (px) so the widest of `widths100` (each measured at 100 px) fits `maxWidth`, within [minPx, maxPx]. */
export function fitPx(widths100: number[], maxWidth: number, minPx: number, maxPx: number): number {
  const w = Math.max(1, ...widths100);
  return Math.max(minPx, Math.min(maxPx, (100 * maxWidth) / w));
}

export type RankBeat = {k: number; big: boolean; lit: boolean; push: number};

/** A red ranking card's beat: which beat k of the card frame t is on, its size step (small on even beats, big on
 * odd ones, pushing in a little through each), and whether the portrait is lit or a silhouette on it (`lit`, one
 * character a beat, repeated). */
export function rankBeat(t: number, d: number, beats: number, lit = '1'): RankBeat {
  const n = Math.max(1, Math.round(beats));
  const x = (clamp01(t / Math.max(1, d)) * n) % n;
  const k = Math.min(n - 1, Math.floor(x + 1e-6));
  const pat = lit || '1';
  return {k, big: k % 2 === 1, lit: pat[k % pat.length] !== '0', push: 1 + 0.035 * easeOut(x - k)};
}
