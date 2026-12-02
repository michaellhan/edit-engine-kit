import {describe, expect, it} from 'vitest';
import {applyOps, cssOps, inverseOps, matteFile, type Op} from './behind';

const picture: Op[] = [
  {kind: 'translate', x: 14.5, y: -6},
  {kind: 'rotate', deg: 3},
  {kind: 'scale', s: 1.12},
];
const clip: Op[] = [
  {kind: 'translate', x: -30, y: 12},
  {kind: 'rotate', deg: -1.5},
  {kind: 'scale', s: 1.06},
];

describe('words behind the subject', () => {
  it('the word inside the inverse transforms lands where it was designed', () => {
    const all = [...picture, ...clip, ...inverseOps(clip), ...inverseOps(picture)];
    for (const p of [
      {x: 0, y: 0},
      {x: 400, y: -800},
      {x: -540, y: 960},
    ]) {
      const q = applyOps(all, p);
      expect(q.x).toBeCloseTo(p.x, 6);
      expect(q.y).toBeCloseTo(p.y, 6);
    }
  });

  it('the mask moves with the picture (the subject stays under its silhouette)', () => {
    const p = {x: 100, y: 200};
    const onScreen = applyOps([...picture, ...clip], p);
    expect(onScreen.x).not.toBeCloseTo(p.x, 1);
    expect(applyOps(inverseOps([...picture, ...clip]), onScreen).x).toBeCloseTo(p.x, 6);
  });

  it('writes CSS transforms and mask file names', () => {
    expect(cssOps([{kind: 'translate', x: 1, y: 2}, {kind: 'scale', s: 2}])).toBe('translate(1.000px, 2.000px) scale(2.000000)');
    expect(cssOps(inverseOps([{kind: 'scale', s: 2}]))).toBe('scale(0.500000)');
    expect(matteFile('mattes/b123/', 42)).toBe('mattes/b123/f00042.png');
  });
});
