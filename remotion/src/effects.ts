// Pure, frame-deterministic effect math (unit-tested in effects.test.ts).
import {random} from 'remotion';
import type {Clip, Grade, Impact, Look} from './types';

const clamp01 = (x: number) => Math.min(1, Math.max(0, x));
const easeOutCubic = (t: number) => 1 - Math.pow(1 - t, 3);
const easeInOutSine = (t: number) => -(Math.cos(Math.PI * t) - 1) / 2;

/** Slow Ken Burns scale for a clip at a timeline frame. */
export function clipZoom(clip: Clip, frame: number): number {
  const p = clamp01((frame - clip.fromFrame) / Math.max(1, clip.durationFrames - 1));
  return clip.zoomFrom + (clip.zoomTo - clip.zoomFrom) * easeInOutSine(p);
}

export type ImpactState = {
  flash: number; // 0..1 overlay opacity
  shakeX: number; // px
  shakeY: number; // px
  punch: number; // multiplicative scale >= 1
};

/** Combined state of all impacts active at `frame`. Decays are quadratic so hits feel sharp. */
export function impactState(impacts: Impact[], frame: number, look: Look): ImpactState {
  let flash = 0;
  let shakeX = 0;
  let shakeY = 0;
  let punch = 1;
  for (const imp of impacts) {
    const age = frame - imp.frame;
    if (age < 0 || age >= imp.durationFrames) continue;
    const decay = Math.pow(1 - age / imp.durationFrames, 2);
    if (imp.kind === 'flash') {
      flash = Math.max(flash, look.flashOpacity * imp.intensity * decay);
    } else if (imp.kind === 'shake') {
      const amp = look.shakePx * imp.intensity * decay;
      shakeX += (random(`sx-${imp.frame}-${age}`) - 0.5) * 2 * amp;
      shakeY += (random(`sy-${imp.frame}-${age}`) - 0.5) * 2 * amp;
    } else if (imp.kind === 'punch') {
      const t = easeOutCubic(age / imp.durationFrames);
      punch = Math.max(punch, 1 + (look.punchScale - 1) * imp.intensity * (1 - t));
    }
  }
  return {flash: clamp01(flash), shakeX, shakeY, punch};
}

/** Flash level at or above which an invert-mode flash turns the frame negative (a hard cut, never a blend). */
export const INVERT_AT = 0.3;

/** Flash level at or above which a 'mixed' flash is a full flashColor blow-out instead of a negative frame. */
export const BLOWOUT_AT = 0.75;

/** How a flash level shows: a flashColor overlay of `overlay` opacity, or (flashMode 'invert') the picture
 *  inverted while the decaying flash is still strong, with no overlay, or (flashMode 'mixed') a white
 *  blow-out on the hit frame that falls into a negative frame (AoT edit blow-outs + Thorfinn edit inverts). */
export function flashLook(look: Look, flash: number): {overlay: number; invert: boolean} {
  if (look.flashMode === 'invert') return {overlay: 0, invert: flash >= INVERT_AT};
  if (look.flashMode === 'mixed') {
    if (flash >= BLOWOUT_AT) return {overlay: 1, invert: false};
    return {overlay: 0, invert: flash >= INVERT_AT};
  }
  return {overlay: flash, invert: false};
}

export function cssFilter(g: Grade): string {
  return [
    `contrast(${g.contrast})`,
    `saturate(${g.saturate})`,
    `brightness(${g.brightness})`,
    g.sepia > 0 ? `sepia(${g.sepia})` : '',
    g.hueRotate !== 0 ? `hue-rotate(${g.hueRotate}deg)` : '',
  ]
    .filter(Boolean)
    .join(' ');
}

/** Index of the clip covering `frame`, or -1. Clips are contiguous and sorted. */
export function clipIndexAt(clips: Clip[], frame: number): number {
  let lo = 0;
  let hi = clips.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    const c = clips[mid];
    if (frame < c.fromFrame) hi = mid - 1;
    else if (frame >= c.fromFrame + c.durationFrames) lo = mid + 1;
    else return mid;
  }
  return -1;
}

// Fit the widest (initial, most letter-spaced) state of the title inside the frame with margins.
export function titleFontSize(text: string, spacingEm: number, width: number): number {
  const n = Math.max(1, text.length);
  const emPerChar = 0.68 + spacingEm; // ~glyph advance for bold sans + tracking
  return Math.max(36, Math.min(150, (width - 160) / (n * emPerChar)));
}
