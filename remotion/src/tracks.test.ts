import {describe, expect, it} from 'vitest';
import {coverScale, ease, keyframeValue, NEUTRAL, shakeOffset, trackState, tracksByTarget} from './tracks';
import type {Easing, Keyframe, Track} from './types';

const EASINGS: Easing[] = ['linear', 'easeIn', 'easeOut', 'easeInOut', 'easeInExpo', 'easeOutExpo', 'hold'];

describe('ease', () => {
  it('has exact endpoints and stays in [0, 1]', () => {
    for (const e of EASINGS) {
      expect(ease(e, 0)).toBe(0);
      expect(ease(e, 1)).toBe(1);
      for (let t = 0; t <= 1; t += 0.05) {
        expect(ease(e, t)).toBeGreaterThanOrEqual(0);
        expect(ease(e, t)).toBeLessThanOrEqual(1);
      }
    }
  });
  it('is monotonic', () => {
    for (const e of EASINGS) {
      let prev = -1;
      for (let t = 0; t <= 1.0001; t += 0.01) {
        const v = ease(e, t);
        expect(v).toBeGreaterThanOrEqual(prev - 1e-12);
        prev = v;
      }
    }
  });
  it('has the expected shapes', () => {
    expect(ease('linear', 0.3)).toBeCloseTo(0.3);
    expect(ease('easeIn', 0.5)).toBeLessThan(0.5);
    expect(ease('easeOut', 0.5)).toBeGreaterThan(0.5);
    expect(ease('easeInOut', 0.5)).toBeCloseTo(0.5);
    expect(ease('easeInExpo', 0.5)).toBeLessThan(0.05);
    expect(ease('easeOutExpo', 0.5)).toBeGreaterThan(0.95);
    expect(ease('hold', 0.999)).toBe(0);
  });
  it('clamps out-of-range t', () => {
    expect(ease('easeInOut', -1)).toBe(0);
    expect(ease('easeOut', 2)).toBe(1);
  });
});

const kf = (frame: number, value: number, easing: Easing = 'linear'): Keyframe => ({frame, value, easing});

describe('keyframeValue', () => {
  const k = [kf(10, 1), kf(20, 3), kf(30, 3, 'hold'), kf(40, 0, 'hold')];
  it('returns neutral without keyframes', () => {
    expect(keyframeValue([], 5, 1)).toBe(1);
  });
  it('holds before the first and after the last keyframe', () => {
    expect(keyframeValue(k, -100, 9)).toBe(1);
    expect(keyframeValue(k, 10, 9)).toBe(1);
    expect(keyframeValue(k, 40, 9)).toBe(0);
    expect(keyframeValue(k, 1000, 9)).toBe(0);
  });
  it('interpolates with the easing of the segment end keyframe', () => {
    expect(keyframeValue(k, 15, 0)).toBeCloseTo(2);
    const eased = [kf(0, 0), kf(10, 10, 'easeIn')];
    expect(keyframeValue(eased, 5, 0)).toBeCloseTo(10 * 0.125);
  });
  it('steps on hold: previous value until the keyframe frame', () => {
    expect(keyframeValue(k, 39, 0)).toBe(3);
    expect(keyframeValue(k, 40, 0)).toBe(0);
  });
  it('handles unsorted input and duplicate frames (later wins)', () => {
    expect(keyframeValue([kf(20, 2), kf(0, 0)], 10, 0)).toBeCloseTo(1);
    const dup = [kf(0, 0), kf(10, 5), kf(10, 1), kf(20, 1)];
    expect(keyframeValue(dup, 10, 0)).toBe(1);
    expect(keyframeValue(dup, 9, 0)).toBeCloseTo(4.5);
  });
  it('defaults to easeInOut when easing is missing (old JSON)', () => {
    const k2 = [{frame: 0, value: 0}, {frame: 10, value: 1}] as unknown as Keyframe[];
    expect(keyframeValue(k2, 5, 0)).toBeCloseTo(0.5);
    expect(keyframeValue(k2, 2, 0)).toBeCloseTo(ease('easeInOut', 0.2));
  });
});

describe('trackState', () => {
  const tracks: Track[] = [
    {target: 'global', prop: 'scale', keyframes: [kf(0, 1), kf(10, 2)]},
    {target: 'global', prop: 'scale', keyframes: [kf(0, 1.5)]},
    {target: 'global', prop: 'x', keyframes: [kf(0, 10)]},
    {target: 'global', prop: 'x', keyframes: [kf(0, 5)]},
    {target: 'c1', prop: 'blur', keyframes: [kf(0, 4)]},
  ];
  it('is neutral without tracks', () => {
    expect(trackState([], 3)).toEqual(NEUTRAL);
    expect(trackState(undefined, 3)).toEqual(NEUTRAL);
  });
  it('multiplies multipliers and adds offsets', () => {
    const g = tracksByTarget(tracks);
    const s = trackState(g.get('global'), 10);
    expect(s.scale).toBeCloseTo(3);
    expect(s.x).toBe(15);
    expect(s.blur).toBe(0);
    expect(trackState(g.get('c1'), 0).blur).toBe(4);
  });
});

describe('shakeOffset / coverScale', () => {
  it('shake is deterministic and bounded', () => {
    const a = shakeOffset(10, 7, 'k');
    expect(shakeOffset(10, 7, 'k')).toEqual(a);
    expect(Math.abs(a.x)).toBeLessThanOrEqual(10);
    expect(shakeOffset(0, 7, 'k')).toEqual({x: 0, y: 0});
  });
  it('cover scale is 1 when neutral and grows with rotation / offsets', () => {
    expect(coverScale(1080, 1920, 0, 0, 0)).toBe(1);
    expect(coverScale(1080, 1920, 54, 0, 0)).toBeCloseTo(1.1);
    const r = coverScale(1080, 1920, 0, 0, 3);
    expect(r).toBeGreaterThan(1.08);
    expect(r).toBeLessThan(1.1);
    expect(coverScale(1080, 1920, 0, 0, -3)).toBeCloseTo(r);
  });
});
