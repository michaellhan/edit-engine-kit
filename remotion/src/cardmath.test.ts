import {describe, expect, it} from 'vitest';
import {
  branchPhases,
  cardMotion,
  enterMotion,
  exitMotion,
  fitPx,
  flashOpacity,
  mixHex,
  popScale,
  rankBeat,
  revealCount,
  togglePos,
} from './cardmath';

describe('card motion', () => {
  it('blur entrance settles sharp at scale 1', () => {
    const a = enterMotion('blur', 0);
    expect(a.blur).toBeGreaterThan(10);
    expect(a.scale).toBeGreaterThan(1.1);
    const b = enterMotion('blur', 7);
    expect(b.blur).toBeCloseTo(0, 5);
    expect(b.scale).toBeCloseTo(1, 5);
    expect(b.opacity).toBe(1);
  });
  it('zoom exit only touches the last frames', () => {
    expect(exitMotion('zoom', 10)).toEqual({scale: 1, blur: 0, opacity: 1});
    const last = exitMotion('zoom', 1);
    expect(last.scale).toBeGreaterThan(1.5);
    expect(last.blur).toBeGreaterThan(15);
    expect(last.opacity).toBeLessThan(0.3);
  });
  it('combined motion is neutral mid-card without drift', () => {
    expect(cardMotion('blur', 'zoom', 15, 30, 0)).toEqual({scale: 1, blur: 0, opacity: 1});
  });
  it('none/none is still', () => {
    for (const t of [0, 5, 29]) expect(cardMotion('none', 'none', t, 30, 0)).toEqual({scale: 1, blur: 0, opacity: 1});
  });
});

describe('card timing', () => {
  it('reveals items one by one', () => {
    expect(revealCount(4, 0, 2, 5)).toBe(0);
    expect(revealCount(4, 2, 2, 5)).toBe(1);
    expect(revealCount(4, 7, 2, 5)).toBe(2);
    expect(revealCount(4, 100, 2, 5)).toBe(4);
  });
  it('toggle flips at its fraction', () => {
    expect(togglePos(true, false, 0, 30)).toBe(1);
    expect(togglePos(true, false, 30, 30)).toBe(0);
    expect(togglePos(false, true, 11, 30)).toBe(0);
    expect(togglePos(false, true, 17, 30)).toBe(1);
  });
  it('pop grows from small to full', () => {
    expect(popScale(10, 40)).toBeCloseTo(0.34, 2);
    expect(popScale(39, 40)).toBeCloseTo(1, 2);
  });
  it('flash holds then fades out', () => {
    expect(flashOpacity(0, 12)).toBe(1);
    expect(flashOpacity(1, 12)).toBe(1);
    expect(flashOpacity(2, 12)).toBeCloseTo(0.45, 5);
    expect(flashOpacity(12, 12)).toBe(0);
    // a white-out: floods in over `rise` frames and stays
    expect(flashOpacity(0, 20, 2, 0.45, 10)).toBeLessThan(0.05);
    expect(flashOpacity(12, 20, 2, 0.45, 10)).toBe(1);
  });
  it('branch draws in order then pushes', () => {
    const [a0, b0, c0, p0] = branchPhases(0, 30);
    expect([a0, b0, c0, p0]).toEqual([0, 0, 0, 0]);
    const [a, b, c, p] = branchPhases(29, 30);
    expect(a).toBe(1);
    expect(b).toBe(1);
    expect(c).toBe(1);
    expect(p).toBeGreaterThan(0.9);
  });
  it('mixes colours and fits text', () => {
    expect(mixHex('#000000', '#ffffff', 0.5)).toBe('#808080');
    expect(mixHex('#8e8e93', '#34c759', 1)).toBe('#34c759');
    expect(fitPx([500], 900, 20, 400)).toBe(180);
    expect(fitPx([5000], 900, 20, 400)).toBe(20);
  });
});

describe('red ranking beat', () => {
  it('steps size and light on every beat of the card', () => {
    const at = (t: number) => rankBeat(t, 40, 4, '0101');
    expect([0, 10, 20, 30].map((t) => at(t).k)).toEqual([0, 1, 2, 3]);
    expect([0, 10, 20, 39].map((t) => at(t).lit)).toEqual([false, true, false, true]);
    expect(at(0).big).toBe(false);
    expect(at(12).big).toBe(true);
    expect(at(9).push).toBeGreaterThan(at(0).push);
    expect(at(0).push).toBe(1);
  });
});
