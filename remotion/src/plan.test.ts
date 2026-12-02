// Contract check: the committed sample EditPlan (produced by the Python planner) satisfies the TS types'
// runtime expectations that Edit.tsx relies on.
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {describe, expect, it} from 'vitest';
import type {EditPlan} from './types';

const fixture = fileURLToPath(new URL('../../tests/fixtures/edit_plan.sample.json', import.meta.url));
const plan = JSON.parse(readFileSync(fixture, 'utf8')) as EditPlan;

describe('EditPlan fixture', () => {
  it('has the fields the composition reads', () => {
    for (const k of ['fps', 'width', 'height', 'durationFrames'] as const) expect(typeof plan[k]).toBe('number');
    expect(typeof plan.audio.src).toBe('string');
    expect(typeof plan.look.grade.contrast).toBe('number');
    expect(typeof plan.look.text.fontFamily).toBe('string');
    expect(typeof plan.look.flashOpacity).toBe('number');
  });
  it('has contiguous clips covering the whole timeline', () => {
    let f = 0;
    for (const c of plan.clips) {
      expect(c.fromFrame).toBe(f);
      expect(c.durationFrames).toBeGreaterThan(0);
      expect(typeof c.src).toBe('string');
      expect(c.zoomFrom).toBeGreaterThan(0);
      f += c.durationFrames;
    }
    expect(f).toBe(plan.durationFrames);
  });
  it('has well-formed impacts', () => {
    for (const i of plan.impacts) {
      expect(['flash', 'shake', 'punch']).toContain(i.kind);
      expect(i.frame).toBeGreaterThanOrEqual(0);
      expect(i.frame).toBeLessThan(plan.durationFrames);
    }
  });
});
