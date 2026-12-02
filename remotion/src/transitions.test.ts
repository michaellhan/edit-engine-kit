import {describe, expect, it} from 'vitest';
import {cutWindows, layerRange, transitionAt, transitionLook, tri} from './transitions';
import type {Clip, TransitionKind} from './types';

const mk = (
  fromFrame: number,
  durationFrames: number,
  kind: TransitionKind = 'cut',
  frames = 0,
  preRoll = 8,
  postRoll = 8,
): Clip => ({
  id: `c${fromFrame}`, src: 'x.mp4', fromFrame, durationFrames, zoomFrom: 1, zoomTo: 1, energy: 'mid', section: '', role: '', speed: 1,
  source: {path: '', start: 0, duration: 1, segmentId: 's', subjectX: 0.5, subjectY: 0.5, avoidBoxes: [], layout: 'fill', track: [], speedKeys: [], motionBlur: 0, overlay: null},
  transitionIn: {kind, frames, direction: 'left', intensity: 1},
  preRoll,
  postRoll,
});

describe('cutWindows', () => {
  it('centres the window on the cut with half = frames // 2', () => {
    const w = cutWindows([mk(0, 30), mk(30, 30, 'whip', 10)]);
    expect(w[1]).toMatchObject({cut: 30, half: 5, overlap: true});
    expect(cutWindows([mk(0, 30), mk(30, 30, 'whip', 9)])[1].half).toBe(4);
  });
  it('cuts and too-short transitions have no window', () => {
    const w = cutWindows([mk(0, 30), mk(30, 30, 'cut', 10), mk(60, 30, 'flash', 1)]);
    expect(w[1].half).toBe(0);
    expect(w[2].half).toBe(0);
  });
  it('clamps overlapping kinds to the available pre/post roll', () => {
    const w = cutWindows([mk(0, 30, 'cut', 0, 0, 3), mk(30, 30, 'zoomThrough', 12, 8, 0)]);
    expect(w[1].half).toBe(3);
    const none = cutWindows([mk(0, 30, 'cut', 0, 0, 0), mk(30, 30, 'blur', 12)]);
    expect(none[1]).toMatchObject({half: 0, overlap: false});
  });
  it('flash / dipBlack need no material', () => {
    const w = cutWindows([mk(0, 30, 'cut', 0, 0, 0), mk(30, 30, 'dipBlack', 12, 0, 0)]);
    expect(w[1]).toMatchObject({half: 6, overlap: false});
  });
  it('never lets neighbouring windows overlap (half <= dur/2 of both clips)', () => {
    const w = cutWindows([mk(0, 30), mk(30, 6, 'whip', 12), mk(36, 30, 'whip', 12)]);
    expect(w[1].half).toBe(3);
    expect(w[2].half).toBe(3);
  });
  it('clip 0 only fades from black / flash', () => {
    expect(cutWindows([mk(0, 30, 'dipBlack', 10)])[0].half).toBe(5);
    expect(cutWindows([mk(0, 30, 'whip', 10)])[0].half).toBe(0);
  });
  it('treats old plans without transitionIn as cuts', () => {
    const c = mk(30, 30);
    delete (c as Partial<Clip>).transitionIn;
    expect(cutWindows([mk(0, 30), c])[1].half).toBe(0);
  });
});

describe('layerRange / transitionAt', () => {
  const clips = [mk(0, 30), mk(30, 30, 'whip', 10), mk(60, 30, 'flash', 8), mk(90, 30)];
  const w = cutWindows(clips);
  it('extends layers only for overlapping kinds', () => {
    expect(layerRange(clips, w, 0)).toEqual([0, 35]);
    expect(layerRange(clips, w, 1)).toEqual([25, 60]);
    expect(layerRange(clips, w, 2)).toEqual([60, 90]);
    expect(layerRange(clips, w, 3)).toEqual([90, 120]);
  });
  it('outside windows exactly one layer is mounted', () => {
    for (let f = 0; f < 120; f++) {
      const mounted = clips.filter((_, i) => {
        const [s, e] = layerRange(clips, w, i);
        return f >= s && f < e;
      }).length;
      const inWindow = transitionAt(w, f);
      if (inWindow && inWindow.w.overlap) expect(mounted).toBe(2);
      else expect(mounted).toBe(1);
    }
  });
  it('progress runs across [cut - half, cut + half) and crosses 0.5 at the cut', () => {
    expect(transitionAt(w, 24)).toBeNull();
    const first = transitionAt(w, 25)!;
    expect(first.w.index).toBe(1);
    expect(first.p).toBeCloseTo(0.05);
    expect(transitionAt(w, 29)!.p).toBeLessThan(0.5);
    expect(transitionAt(w, 30)!.p).toBeGreaterThan(0.5);
    expect(transitionAt(w, 34)!.p).toBeCloseTo(0.95);
    expect(transitionAt(w, 35)).toBeNull();
    expect(transitionAt(w, 56)!.w.index).toBe(2);
  });
});

describe('transitionLook', () => {
  const clips = [mk(0, 30), mk(30, 30, 'whip', 10)];
  const W = 1080;
  const H = 1920;
  const look = (kind: TransitionKind, p: number, frame = 30) => {
    const w = {...cutWindows(clips)[1], t: {kind, frames: 10, direction: 'left' as const, intensity: 1}};
    return transitionLook(w, p, frame, W, H);
  };
  it('whip slides both clips edge to edge with blur peaking mid-way', () => {
    const a = look('whip', 0.05);
    const m = look('whip', 0.5);
    expect(Math.abs(a.out.x)).toBeLessThan(2);
    expect(a.in.x - a.out.x).toBeCloseTo(W);
    expect(m.in.x - m.out.x).toBeCloseTo(W);
    expect(m.global.blurX).toBeGreaterThan(a.global.blurX);
    expect(m.global.blurX).toBeGreaterThan(m.global.blurY);
    expect(Math.abs(look('whip', 0.95).in.x)).toBeLessThan(2);
  });
  it('zoomThrough scales the outgoing clip up and lands the incoming at 1', () => {
    expect(look('zoomThrough', 0.45).out.scale).toBeGreaterThan(1.5);
    expect(look('zoomThrough', 0.97).in.scale).toBeLessThan(1.1);
    expect(look('zoomThrough', 0.05).in.opacity).toBe(0);
  });
  it('hard-switch kinds show one clip per side; flash / dip peak at the cut', () => {
    for (const k of ['flash', 'dipBlack'] as TransitionKind[]) {
      const before = look(k, 0.3);
      const after = look(k, 0.7);
      expect(before.out.opacity).toBe(1);
      expect(before.in.opacity).toBe(0);
      expect(after.in.opacity).toBe(1);
      expect(look(k, 0.55).overlay!.opacity).toBeGreaterThan(before.overlay!.opacity);
      expect(look(k, 0.02).overlay!.opacity).toBeLessThan(0.1);
    }
    expect(look('dipBlack', 0.5).overlay!.opacity).toBeCloseTo(1);
  });
  it('glitch shows exactly one clip, deterministically', () => {
    for (let f = 25; f < 35; f++) {
      const l = look('glitch', (f - 24.5) / 10, f);
      expect(l.out.opacity + l.in.opacity).toBe(1);
      expect(l.global.rgbSplit).toBeGreaterThan(0);
      expect(look('glitch', (f - 24.5) / 10, f)).toEqual(l);
    }
  });
  it('match / blur crossfade monotonically', () => {
    expect(look('match', 0.1).in.opacity).toBeLessThan(look('match', 0.9).in.opacity);
    expect(look('blur', 0.5).global.blurX).toBeGreaterThan(look('blur', 0.1).global.blurX);
  });
  it('tri peaks at the centre', () => {
    expect(tri(0.5)).toBe(1);
    expect(tri(0)).toBe(0);
    expect(tri(1)).toBe(0);
  });
});
