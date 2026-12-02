import {describe, expect, it} from 'vitest';
import {BLOWOUT_AT, clipIndexAt, clipZoom, cssFilter, flashLook, impactState, INVERT_AT, titleFontSize} from './effects';
import type {Clip, Impact, Look} from './types';

const look: Look = {
  grade: {contrast: 1.2, saturate: 0.5, brightness: 0.9, sepia: 0, hueRotate: 0, tint: '#000', tintOpacity: 0, tintBlend: 'soft-light', vignette: 0.5, letterbox: 0},
  text: {show_title: true, uppercase: true, color: '#fff', letterSpacing: 0.4, weight: 800, fontFamily: 'Arial'},
  flashColor: '#fff',
  flashOpacity: 0.8,
  shakePx: 14,
  punchScale: 1.2,
  grain: 0,
};

const clip = (fromFrame: number, durationFrames: number, zoomFrom = 1, zoomTo = 1.1): Clip => ({
  id: `c${fromFrame}`, src: 'x.mp4', fromFrame, durationFrames, zoomFrom, zoomTo, energy: 'high', section: 'drop', role: '', speed: 1,
  source: {path: 'a.mp4', start: 0, duration: 1, segmentId: 's', subjectX: 0.5, subjectY: 0.5, avoidBoxes: [], layout: 'fill', track: [], speedKeys: [], motionBlur: 0, overlay: null},
  transitionIn: {kind: 'cut', frames: 0, direction: 'left', intensity: 1}, preRoll: 0, postRoll: 0,
});

describe('clipZoom', () => {
  it('interpolates from zoomFrom to zoomTo across the clip', () => {
    const c = clip(10, 21);
    expect(clipZoom(c, 10)).toBeCloseTo(1.0);
    expect(clipZoom(c, 30)).toBeCloseTo(1.1);
    expect(clipZoom(c, 20)).toBeCloseTo(1.05);
  });
});

describe('impactState', () => {
  const impacts: Impact[] = [
    {frame: 10, kind: 'flash', intensity: 1, durationFrames: 4},
    {frame: 20, kind: 'punch', intensity: 1, durationFrames: 6},
    {frame: 30, kind: 'shake', intensity: 1, durationFrames: 6},
  ];
  it('flash peaks on its frame and decays to zero', () => {
    expect(impactState(impacts, 9, look).flash).toBe(0);
    expect(impactState(impacts, 10, look).flash).toBeCloseTo(0.8);
    expect(impactState(impacts, 12, look).flash).toBeLessThan(0.8);
    expect(impactState(impacts, 14, look).flash).toBe(0);
  });
  it('punch starts at punchScale and relaxes to 1', () => {
    expect(impactState(impacts, 20, look).punch).toBeCloseTo(1.2);
    expect(impactState(impacts, 26, look).punch).toBe(1);
  });
  it('shake is bounded and deterministic', () => {
    const a = impactState(impacts, 31, look);
    const b = impactState(impacts, 31, look);
    expect(a).toEqual(b);
    expect(Math.abs(a.shakeX)).toBeLessThanOrEqual(14);
    expect(impactState(impacts, 40, look).shakeX).toBe(0);
  });
});

describe('helpers', () => {
  it('builds a css filter', () => {
    expect(cssFilter(look.grade)).toBe('contrast(1.2) saturate(0.5) brightness(0.9)');
  });
  it('finds the clip covering a frame', () => {
    const clips = [clip(0, 10), clip(10, 5), clip(15, 20)];
    expect(clipIndexAt(clips, 0)).toBe(0);
    expect(clipIndexAt(clips, 12)).toBe(1);
    expect(clipIndexAt(clips, 34)).toBe(2);
    expect(clipIndexAt(clips, 35)).toBe(-1);
  });
  it('fits long, tracked titles inside the frame', () => {
    const size = titleFontSize('PALANTIR', 0.42 * 1.6, 1080);
    expect(8 * (0.68 + 0.42 * 1.6) * size).toBeLessThanOrEqual(1080 - 160 + 1e-6);
  });
});

describe('flashLook', () => {
  it('mixed mode blows out white on the hit, then goes negative, then clears', () => {
    const mix: Look = {...look, flashMode: 'mixed'};
    expect(flashLook(mix, BLOWOUT_AT)).toEqual({overlay: 1, invert: false});
    expect(flashLook(mix, 0.44)).toEqual({overlay: 0, invert: true});
    expect(flashLook(mix, INVERT_AT - 0.01)).toEqual({overlay: 0, invert: false});
  });
  it('colour mode overlays the flash level', () => {
    expect(flashLook(look, 0.6)).toEqual({overlay: 0.6, invert: false});
  });
  it('invert mode inverts while the flash is strong and never overlays', () => {
    const inv: Look = {...look, flashMode: 'invert'};
    expect(flashLook(inv, 0.9)).toEqual({overlay: 0, invert: true});
    expect(flashLook(inv, INVERT_AT - 0.01)).toEqual({overlay: 0, invert: false});
    expect(flashLook(inv, 0)).toEqual({overlay: 0, invert: false});
  });
});
