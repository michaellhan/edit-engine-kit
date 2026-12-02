import {describe, expect, it} from 'vitest';
import {bundledFamily, resolveFontFamily} from './fontmap';
import {
  activeGroup,
  balanceLines,
  currentWord,
  dropFit,
  fitFontSize,
  franzFit,
  franzLeft,
  franzLines,
  captionGroupOpts,
  groupCaptionWords,
  presetLook,
  shadowCss,
  splitLines,
  stackLines,
  strobeOn,
  textBox,
  timedWords,
  typewriterCount,
  titleLineCount,
} from './text';
import type {TextOverlay, Word} from './types';

const overlay = (o: Partial<TextOverlay>): TextOverlay => ({
  text: '', fromFrame: 0, durationFrames: 60, preset: 'caption', words: [], position: 'lower',
  fontFamily: '', size: 0, color: '', weight: 0, accent: '', phrase: false, reveal: false, italic: false, ...o,
});

const words = (s: string, start: number, step: number): Word[] =>
  s.split(' ').map((text, i) => ({text, frame: start + i * step}));

describe('caption grouping', () => {
  it('groups 1-3 words, breaking on punctuation, pauses and length', () => {
    const w = words('we build the software, that runs the West', 0, 4);
    const g = groupCaptionWords(w, 100);
    expect(g.map((x) => x.words.map((y) => y.text).join(' '))).toEqual([
      'we build the', 'software,', 'that runs the', 'West',
    ]);
    for (const x of g) expect(x.words.length).toBeLessThanOrEqual(3);
  });
  it('a pause starts a new group', () => {
    const w: Word[] = [{text: 'one', frame: 0}, {text: 'two', frame: 3}, {text: 'three', frame: 30}];
    expect(groupCaptionWords(w, 60).map((g) => g.words.length)).toEqual([2, 1]);
  });
  it('maxWords 1 shows one word at a time (the p4pulya black card); 0 keeps the preset groups', () => {
    const w = words('everyone keeps telling me how my story', 0, 6);
    const one = groupCaptionWords(w, 100, captionGroupOpts({maxWords: 1}));
    expect(one.map((g) => g.words.map((x) => x.text).join(' '))).toEqual(w.map((x) => x.text));
    for (let i = 0; i + 1 < one.length; i++) expect(one[i].end).toBe(one[i + 1].start);
    expect(captionGroupOpts({})).toEqual({maxWords: 3, maxChars: 22, gapFrames: 10});
    expect(captionGroupOpts({phrase: true, maxWords: 0})).toEqual({maxWords: 5, maxChars: 30, gapFrames: 10});
    expect(captionGroupOpts({phrase: true, maxWords: 2}).maxWords).toBe(2);
  });
  it('caps characters per group', () => {
    const w = words('extraordinary incomprehensible', 0, 3);
    expect(groupCaptionWords(w, 60, {maxChars: 16}).length).toBe(2);
  });
  it('groups run until the next group (or hold / end) and never overlap', () => {
    const g = groupCaptionWords(words('a b c d e f g', 10, 5), 200, {maxWords: 2, holdFrames: 20});
    for (let i = 0; i + 1 < g.length; i++) expect(g[i].end).toBe(g[i + 1].start);
    expect(g[g.length - 1].end).toBe(40 + 20);
    expect(activeGroup(g, 9)).toBe(-1);
    expect(activeGroup(g, 10)).toBe(0);
    expect(activeGroup(g, 20)).toBe(1);
  });
  it('current word follows word frames', () => {
    const w = words('a b c', 10, 5);
    expect(currentWord(w, 9)).toBe(-1);
    expect(currentWord(w, 10)).toBe(0);
    expect(currentWord(w, 16)).toBe(1);
    expect(currentWord(w, 99)).toBe(2);
  });
  it('spreads untimed words evenly', () => {
    const tw = timedWords(overlay({text: 'a b c d', fromFrame: 100, durationFrames: 40}), 0.5);
    expect(tw.map((w) => w.frame)).toEqual([100, 105, 110, 115]);
  });
});

describe('typewriterCount', () => {
  it('reveals evenly without word timings and completes within 70% of the overlay', () => {
    const t = overlay({preset: 'typewriter', text: 'hello world', fromFrame: 10, durationFrames: 100});
    expect(typewriterCount(t, 9)).toBe(0);
    expect(typewriterCount(t, 10)).toBe(1);
    let prev = 0;
    for (let f = 10; f < 110; f++) {
      const n = typewriterCount(t, f);
      expect(n).toBeGreaterThanOrEqual(prev);
      prev = n;
    }
    expect(typewriterCount(t, 10 + 17)).toBe(11);
    const slow = overlay({preset: 'typewriter', text: 'x'.repeat(100), fromFrame: 0, durationFrames: 50});
    expect(typewriterCount(slow, 35)).toBe(100);
  });
  it('follows word timings: nothing of a word before its frame, whole words done by the next', () => {
    const text = 'Palantir, est. 2003';
    const t = overlay({preset: 'typewriter', text, fromFrame: 0, words: [
      {text: 'Palantir,', frame: 0}, {text: 'est.', frame: 20}, {text: '2003', frame: 26},
    ]});
    expect(typewriterCount(t, 0)).toBe(1);
    expect(typewriterCount(t, 19)).toBe('Palantir, '.length);
    expect(typewriterCount(t, 20)).toBe('Palantir, '.length + 1);
    expect(typewriterCount(t, 25)).toBeLessThanOrEqual('Palantir, est. '.length);
    expect(typewriterCount(t, 26)).toBe('Palantir, est. '.length + 1);
    expect(typewriterCount(t, 100)).toBe(text.length);
  });
});

describe('layout helpers', () => {
  it('dropFit fills ~0.9W, then stretches the letters tall (capped) like the reference YOU', () => {
    // a short word (~180 px wide at 100 px): size fits 0.9W, stretch takes the caps to 0.8H
    const you = dropFit(180, 1080, 1920);
    expect(you.size).toBeCloseTo(540);
    expect(you.scaleY * 0.7 * you.size).toBeCloseTo(0.8 * 1920);
    // a long word stops at the stretch cap: a tall band, not a smear
    const long = dropFit(560, 1080, 1920);
    expect(long.scaleY).toBe(4.5);
    // a single letter is size-capped at 0.3H and never squashed
    const one = dropFit(60, 1080, 1920);
    expect(one.size).toBeCloseTo(576);
    expect(one.scaleY).toBeGreaterThanOrEqual(1);
  });
  it('fitFontSize fits the widest line and clamps', () => {
    expect(fitFontSize([500, 1000], 800, 10, 200)).toBeCloseTo(80);
    expect(fitFontSize([10], 800, 10, 200)).toBe(200);
    expect(fitFontSize([100000], 800, 10, 200)).toBe(10);
  });
  it('captions stay clear of the bottom 18%, centred with symmetric margins', () => {
    const b = textBox('lower', 'caption', 1080, 1920);
    expect(b.centerY).toBeLessThan(1920 * 0.82 - 120);
    expect(b.right).toBe(b.left); // an off-centre caption reads as a mistake next to a centred face
    expect(b.left + b.maxWidth + b.right).toBe(1080);
    expect(textBox('upper', 'kinetic', 1080, 1920).centerY).toBeGreaterThan(1920 * 0.12);
  });
  it('a compiler eye line overrides the position, clamped to the safe area', () => {
    expect(textBox('lower', 'impact', 1080, 1920, 0.4).centerY).toBeCloseTo(768);
    expect(textBox('center', 'impact', 1080, 1920, 0.02).centerY).toBeCloseTo(1920 * 0.12);
    expect(textBox('center', 'impact', 1080, 1920, 0.95).centerY).toBeCloseTo(1920 * 0.8);
  });
  it('splitLines balances two lines', () => {
    expect(splitLines('no mercy', 2)).toEqual(['no', 'mercy']);
    expect(splitLines('the future is already here', 2)).toEqual(['the future is', 'already here']);
    expect(splitLines('one', 2)).toEqual(['one']);
  });
  it('balanced lines never leave a short word alone on the last line', () => {
    expect(balanceLines('ALL EYES ON US'.split(' '), 2)).toEqual(['ALL EYES', 'ON US']);
    expect(balanceLines('NO JOB IS WORTH YOUR SAFETY'.split(' '), 3)).toEqual(['NO JOB IS', 'WORTH YOUR', 'SAFETY']);
    expect(balanceLines(['A', 'B'], 1)).toEqual(['A B']);
  });
  it('a repeated word stacks one line per repetition', () => {
    expect(stackLines(['MONEY', 'MONEY', 'MONEY'])).toEqual(['MONEY', 'MONEY', 'MONEY']);
    expect(stackLines(['Money,', 'money,', 'MONEY'])).toHaveLength(3);
    expect(stackLines(['MUST', 'BE'])).toEqual(['MUST BE']);
    expect(stackLines('THE FUTURE IS ALREADY HERE'.split(' '))).toEqual(['THE FUTURE IS', 'ALREADY HERE']);
  });
  it('strobe is 2 frames on, 2 off, starting on', () => {
    expect([0, 1, 2, 3, 4, 5].map((f) => strobeOn(f))).toEqual([true, true, false, false, true, true]);
    expect(strobeOn(-1)).toBe(false);
  });
  it('no preset wears an outline rim; stamps and stacks are tracked caps', () => {
    for (const tok of ['', 'none', 'soft', 'lift', 'glow', 'thin'] as const) {
      const css = shadowCss(tok);
      // a rim = hard offset black shadows with no blur ("2px 2px 0 black")
      expect(css.textShadow ?? '').not.toMatch(/-?\d+(\.\d+)?px -?\d+(\.\d+)?px 0 rgba\(0,\s*0,\s*0/);
    }
    expect(shadowCss('none')).toEqual({});
    expect(presetLook('impact')).toMatchObject({case: 'upper'});
    expect(presetLook('impact').tracking).toBeGreaterThanOrEqual(0.12);
    expect(presetLook('kinetic').tracking).toBeGreaterThanOrEqual(0.15);
    expect(presetLook('caption').case).toBe('as_is');
  });
});

describe('fonts', () => {
  it('maps plan font names (incl. system fonts) to bundled families', () => {
    expect(bundledFamily('Helvetica Neue, Arial, sans-serif')).toBe('Inter');
    expect(bundledFamily('"Bebas Neue"')).toBe('Bebas Neue');
    expect(bundledFamily('anton')).toBe('Anton');
    expect(bundledFamily('Unknown Font, Georgia')).toBe('Tinos');
    expect(bundledFamily('Times New Roman')).toBe('Tinos'); // never Cormorant: it reads as an invitation
    expect(bundledFamily('League Gothic')).toBe('League Gothic');
    expect(bundledFamily('Poppins')).toBe('Poppins');
    expect(resolveFontFamily('Tinos')).toBe('"Tinos", serif');
    expect(bundledFamily('')).toBe('Inter');
    expect(resolveFontFamily('Cormorant Garamond')).toBe('"Cormorant Garamond", serif');
  });
});

describe('franz cards', () => {
  it('splits words into lines only when the counts add up', () => {
    expect(franzLines(5, [1, 2, 2])).toEqual([[0, 1], [1, 3], [3, 5]]);
    expect(franzLines(5, [])).toEqual([[0, 5]]);
    expect(franzLines(5, [2, 2])).toEqual([[0, 5]]);
    expect(franzLines(0, [1])).toEqual([]);
  });

  it('keeps a plain card at its designed size unless a line overflows', () => {
    expect(franzFit([300], 900, 1920, {size: 120}).size).toBe(120); // 300 px at 100 -> 360 at 120: fits
    const tight = franzFit([1000], 900, 1920, {size: 120});
    expect(tight.size).toBeCloseTo(90);
    expect(tight.scaleY).toBe(1);
  });

  it('stretches a giant word tall, within the cap', () => {
    const long = franzFit([5000], 1000, 1920, {fill: 0.42}); // INDESTRUCTIBLE-like: 20 px font
    expect(long.size).toBe(24);
    expect(long.scaleY).toBe(5);
    const short = franzFit([150], 1000, 1920, {fill: 0.42}); // RED: capped at 0.32 H
    expect(short.size).toBeCloseTo(614.4);
    expect(short.scaleY).toBeCloseTo((0.42 * 1920) / (0.72 * 614.4));
  });

  it('keeps an off-centre block inside the frame', () => {
    expect(franzLeft(0, 400, 1080)).toBe(340);
    expect(franzLeft(0.3, 400, 1080)).toBe(124);
    expect(franzLeft(0.1, 400, 1080)).toBe(32);
    expect(franzLeft(0.95, 400, 1080)).toBe(648);
  });
});

describe('titleLineCount', () => {
  it('keeps a title on one line while it fits at 85% of its size', () => {
    expect(titleLineCount(900, 960)).toBe(1);
    expect(titleLineCount(1100, 960)).toBe(1);
  });
  it('wraps a long subtitle into as many lines as it needs, at most 3', () => {
    expect(titleLineCount(1800, 960)).toBe(2);
    expect(titleLineCount(2500, 960)).toBe(3);
    expect(titleLineCount(9000, 960)).toBe(3);
  });
});

