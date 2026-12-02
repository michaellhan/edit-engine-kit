import {describe, expect, it} from 'vitest';
import {
  activeFx,
  activeWord,
  boxState,
  deepestInk,
  diveScale,
  dragIn,
  eventProgress,
  layerFrame,
  mirrorRotation,
  mirrorScale,
  portalGeometry,
  scanState,
  stepAt,
  timecode,
  timelineX,
  waveAt,
  wedges,
} from './fxmath';
import type {FxEvent} from './types';

const ev = (kind: FxEvent['kind'], fromFrame: number, durationFrames: number, extra: Partial<FxEvent> = {}): FxEvent => ({
  kind,
  fromFrame,
  durationFrames,
  layers: [],
  steps: [],
  words: [],
  boxes: [],
  frames: [],
  params: {},
  ...extra,
});

describe('event lookup', () => {
  it('splits picture and overlay kinds and respects ranges', () => {
    const fx = [ev('remap', 10, 5), ev('typeMask', 10, 5), ev('panels', 20, 10)];
    expect(activeFx(fx, 9, true)).toEqual([]);
    expect(activeFx(fx, 10, true).map((e) => e.kind)).toEqual(['remap']);
    expect(activeFx(fx, 14, false).map((e) => e.kind)).toEqual(['typeMask']);
    expect(activeFx(fx, 15, true)).toEqual([]);
    expect(activeFx(undefined, 3, true)).toEqual([]);
  });
  it('looks up layer frames and holds the last', () => {
    const l = {src: 'a.mp4', frames: [4, 3, 2]};
    expect(layerFrame(l, 0)).toBe(4);
    expect(layerFrame(l, 2)).toBe(2);
    expect(layerFrame(l, 9)).toBe(2);
    expect(layerFrame({src: 'a', frames: []}, 5)).toBe(0);
  });
  it('progress runs 0..1 over the event', () => {
    const e = ev('scan', 100, 11);
    expect(eventProgress(e, 100)).toBe(0);
    expect(eventProgress(e, 110)).toBe(1);
    expect(eventProgress(e, 105)).toBeCloseTo(0.5);
  });
  it('finds the current panels step and word', () => {
    const steps = [{frame: 30, cells: []}, {frame: 10, cells: []}];
    expect(stepAt(steps, 5)).toBeNull();
    expect(stepAt(steps, 12)?.step.frame).toBe(10);
    expect(stepAt(steps, 31)).toMatchObject({i: 1, index: 0});
    const words = [{text: 'a', frame: 0}, {text: 'b', frame: 8}];
    expect(activeWord(words, 7)?.word.text).toBe('a');
    expect(activeWord(words, 8)?.index).toBe(1);
  });
});

describe('portal', () => {
  const W = 1080;
  const H = 1920;
  it('starts as a small window at the point and ends filling the frame', () => {
    const a = portalGeometry(0, 300, 500, 0.1, W, H);
    expect(a.zoom).toBeCloseTo(1);
    expect(a.rect.w).toBeCloseTo(108);
    expect(a.rect.x + a.rect.w / 2).toBeCloseTo(300);
    expect(a.rect.y + a.rect.h / 2).toBeCloseTo(500);
    const b = portalGeometry(1, 300, 500, 0.1, W, H);
    expect(b.zoom).toBeCloseTo(10);
    expect(b.rect.x).toBeCloseTo(0);
    expect(b.rect.y).toBeCloseTo(0);
    expect(b.rect.w).toBeCloseTo(W);
    expect(b.rect.h).toBeCloseTo(H);
  });
  it('keeps the start window inside the frame', () => {
    const g = portalGeometry(0, 0, 0, 0.2, W, H);
    expect(g.rect.x).toBeGreaterThanOrEqual(-1e-6);
    expect(g.rect.y).toBeGreaterThanOrEqual(-1e-6);
  });
  it('zoom grows monotonically', () => {
    let last = 0;
    for (let i = 0; i <= 10; i++) {
      const z = portalGeometry(i / 10, 540, 960, 0.08, W, H).zoom;
      expect(z).toBeGreaterThanOrEqual(last);
      last = z;
    }
  });
});

describe('scan', () => {
  it('moves the line across and keeps the unscanned part', () => {
    expect(scanState(0, 'down', 100, 200).pos).toBe(0);
    expect(scanState(1, 'down', 100, 200).pos).toBe(200);
    expect(scanState(0.5, 'down', 100, 200).inset).toBe('inset(100.0px 0px 0px 0px)');
    expect(scanState(0.25, 'up', 100, 200)).toMatchObject({pos: 150, vertical: false});
    expect(scanState(0.5, 'right', 100, 200)).toMatchObject({pos: 50, vertical: true});
  });
});

describe('mirror', () => {
  it('makes an even number of wedges with alternating reflections', () => {
    const w = wedges(6, 1080, 1920);
    expect(w).toHaveLength(6);
    expect(w[0].transform).not.toContain('scaleY');
    expect(w[1].transform).toContain('scaleY(-1)');
    expect(wedges(5, 1080, 1920)).toHaveLength(6);
    expect(wedges(2, 1080, 1920)).toHaveLength(4);
  });
  it('scales the source enough to reach the corners', () => {
    const s = mirrorScale(6, 1080, 1920);
    expect(s * 960).toBeGreaterThanOrEqual(Math.hypot(1080, 1920) / 2);
    expect(mirrorScale(4, 1080, 1920)).toBeGreaterThan(mirrorScale(12, 1080, 1920));
  });
  it('snaps rotation at snap frames', () => {
    expect(mirrorRotation([10, 20], 9, 30, 0, 0, 0)).toBe(0);
    expect(mirrorRotation([10, 20], 10, 30, 0, 0, 0)).toBe(30);
    expect(mirrorRotation([10, 20], 25, 30, 0, 0, 0)).toBe(60);
    expect(mirrorRotation([], 10, 30, 0, 0.5, 0)).toBe(5);
  });
});

describe('boxes, dive, ink, timecode', () => {
  it('box entrance', () => {
    const b = {fromFrame: 10, durationFrames: 4, x: 0, y: 0, w: 1, h: 1, label: ''};
    expect(boxState(b, 9, 2).on).toBe(false);
    expect(boxState(b, 10, 2)).toEqual({on: true, t: 0.5});
    expect(boxState(b, 11, 2)).toEqual({on: true, t: 1});
    expect(boxState(b, 14, 2).on).toBe(false);
  });
  it('dive is 1 before its window and reaches the max zoom on the last frame', () => {
    expect(diveScale(10, 30, 8, 50)).toBe(1);
    expect(diveScale(29, 30, 8, 50)).toBeCloseTo(50);
    expect(diveScale(25, 30, 8, 50)).toBeGreaterThan(1);
  });
  it('finds the deepest inked point', () => {
    const w = 20;
    const h = 10;
    const m = new Array(w * h).fill(false);
    for (let y = 2; y < 8; y++) for (let x = 12; x < 18; x++) m[y * w + x] = true; // thick block
    for (let y = 0; y < h; y++) m[y * w + 3] = true; // thin stem
    const p = deepestInk(m, w, h)!;
    expect(p.x).toBeGreaterThanOrEqual(14);
    expect(p.x).toBeLessThanOrEqual(15);
    expect(deepestInk(new Array(4).fill(false), 2, 2)).toBeNull();
  });
  it('timecode', () => {
    expect(timecode(0, 30)).toBe('00:00:00:00');
    expect(timecode(30 * 61 + 7, 30)).toBe('00:01:01:07');
  });
});

describe('timeline', () => {
  it('places the playhead at the anchor and scrolls with it', () => {
    expect(timelineX(100, 100, 1000, 120, 0.4)).toBe(400);
    expect(timelineX(160, 100, 1000, 120, 0.4)).toBe(900);
    expect(timelineX(160, 160, 1000, 120, 0.4)).toBe(400);
  });
  it('drags a block in so it lands on its first frame', () => {
    expect(dragIn(93, 100, 6)).toBe(0);
    expect(dragIn(97, 100, 6)).toBeCloseTo(0.5);
    expect(dragIn(100, 100, 6)).toBe(1);
    expect(dragIn(50, 100, 0)).toBe(1);
  });
  it('decodes the waveform string', () => {
    const wave = String.fromCharCode(33, 126, 80);
    expect(waveAt(wave, 0)).toBe(0);
    expect(waveAt(wave, 1)).toBe(1);
    expect(waveAt(wave, 99)).toBeCloseTo(47 / 93);
    expect(waveAt('', 3)).toBe(0);
  });
});
