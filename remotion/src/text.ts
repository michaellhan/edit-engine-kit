// Pure typography math for EditPlan v3 `texts`: word timing, caption grouping, typewriter reveal, font fit,
// safe-area boxes. Unit tested in text.test.ts.
import type {TextOverlay, Word} from './types';

/** Words of an overlay with timeline frames. Without word timings the words of `text` are spread evenly over
 *  the first `spread` fraction of the overlay. */
export function timedWords(t: TextOverlay, spread = 0.6): Word[] {
  if (t.words && t.words.length > 0) return [...t.words].sort((a, b) => a.frame - b.frame);
  const parts = t.text.split(/\s+/).filter(Boolean);
  if (parts.length === 0) return [];
  const span = Math.max(1, Math.floor(t.durationFrames * spread));
  return parts.map((text, i) => ({text, frame: t.fromFrame + Math.floor((i * span) / parts.length)}));
}

export type CaptionGroup = {words: Word[]; start: number; end: number};

export type GroupOpts = {
  maxWords?: number; // words per line group (TikTok style: 1-3)
  maxChars?: number; // characters per group, incl. spaces
  gapFrames?: number; // a pause at least this long starts a new group
  holdFrames?: number; // a group stays at most this long after its last word
};

/** Grouping for a caption overlay: phrases (<= 5 words), or TikTok groups (<= 3), or exactly `maxWords` at
 *  once when set (1 = one word at a time, the p4pulya black card). */
export function captionGroupOpts(t: {phrase?: boolean; maxWords?: number}): GroupOpts {
  const base = t.phrase ? {maxWords: 5, maxChars: 30, gapFrames: 10} : {maxWords: 3, maxChars: 22, gapFrames: 10};
  return t.maxWords && t.maxWords > 0 ? {...base, maxWords: t.maxWords, maxChars: Math.max(base.maxChars, 60)} : base;
}

/** Split timed words into caption groups of 1..maxWords words. A group starts at its first word and lasts
 *  until the next group starts (or holdFrames after its last word, or `endFrame`). */
export function groupCaptionWords(words: Word[], endFrame: number, opts: GroupOpts = {}): CaptionGroup[] {
  const maxWords = opts.maxWords ?? 3;
  const maxChars = opts.maxChars ?? 16;
  const gap = opts.gapFrames ?? 12;
  const hold = opts.holdFrames ?? 40;
  const groups: Word[][] = [];
  let cur: Word[] = [];
  let chars = 0;
  for (const w of words) {
    const prev = cur[cur.length - 1];
    const len = w.text.length;
    const breakHere =
      cur.length > 0 &&
      (cur.length >= maxWords ||
        chars + 1 + len > maxChars ||
        w.frame - prev.frame >= gap ||
        /[.,!?;:]$/.test(prev.text));
    if (breakHere) {
      groups.push(cur);
      cur = [];
      chars = 0;
    }
    cur.push(w);
    chars += (chars > 0 ? 1 : 0) + len;
  }
  if (cur.length) groups.push(cur);
  return groups.map((g, i) => {
    const next = groups[i + 1];
    const last = g[g.length - 1].frame;
    const end = Math.min(next ? next[0].frame : endFrame, last + hold, endFrame);
    return {words: g, start: g[0].frame, end: Math.max(end, g[0].frame + 1)};
  });
}

/** Index of the group visible at `frame`, or -1. */
export function activeGroup(groups: CaptionGroup[], frame: number): number {
  for (let i = 0; i < groups.length; i++) if (frame >= groups[i].start && frame < groups[i].end) return i;
  return -1;
}

/** Index of the word being spoken at `frame` (last word with word.frame <= frame), or -1. */
export function currentWord(words: Word[], frame: number): number {
  let idx = -1;
  for (let i = 0; i < words.length; i++) if (words[i].frame <= frame) idx = i;
  return idx;
}

/** Number of characters of `text` revealed at timeline `frame`. With word timings each word starts typing at
 *  its frame (preceding words complete) at `framesPerChar`, never spilling into the next word's start.
 *  Without, the text types evenly over min(len * framesPerChar, 70% of the overlay). */
export function typewriterCount(t: TextOverlay, frame: number, framesPerChar = 1.5): number {
  const text = t.text;
  const local = frame - t.fromFrame;
  if (local < 0 || text.length === 0) return 0;
  if (!t.words || t.words.length === 0) {
    const total = Math.min(text.length * framesPerChar, Math.max(1, t.durationFrames * 0.7));
    return Math.min(text.length, 1 + Math.floor((local * text.length) / total));
  }
  // Locate each timed word inside `text` (in order) so punctuation and spacing in `text` are kept; a word owns
  // the characters up to the next word's start.
  const words = [...t.words].sort((a, b) => a.frame - b.frame);
  const pos: number[] = [];
  let from = 0;
  for (const w of words) {
    let at = text.indexOf(w.text, from);
    if (at < 0) at = Math.min(from, text.length);
    pos.push(at);
    from = at + w.text.length;
  }
  let count = 0;
  for (let i = 0; i < words.length; i++) {
    const w = words[i];
    if (frame < w.frame) break;
    const start = pos[i];
    const end = i + 1 < words.length ? Math.max(start, pos[i + 1]) : text.length;
    const span = Math.max(1, end - start);
    const nextFrame = i + 1 < words.length ? words[i + 1].frame : Infinity;
    const fpc = Math.min(framesPerChar, Math.max(0.25, (nextFrame - w.frame) / span));
    count = start + Math.min(end - start, 1 + Math.floor((frame - w.frame) / fpc));
  }
  return Math.min(text.length, Math.max(0, count));
}

/** Largest font size (px) at which every line fits `maxWidth`, given each line's width at 100px. */
export function fitFontSize(widthsAt100: number[], maxWidth: number, minPx: number, maxPx: number): number {
  const widest = Math.max(1, ...widthsAt100);
  return Math.max(minPx, Math.min(maxPx, (100 * maxWidth) / widest));
}

/** Drop word (T2): the reference ('YOU', Thorfinn) is a plain geometric sans stretched upright until its
 *  letters stand ~0.8 of the frame tall at ~0.9 of its width. Font size fits the width (a one- or two-letter
 *  word stops at 0.3H), then the glyphs are stretched vertically so the cap height (`capEm`) reaches `fill` x H,
 *  never more than `maxStretch` (a long word becomes a tall band, not a smear). */
export function dropFit(
  widthAt100: number,
  W: number,
  H: number,
  {fill = 0.8, maxStretch = 4.5, capEm = 0.7}: {fill?: number; maxStretch?: number; capEm?: number} = {},
): {size: number; scaleY: number} {
  const size = fitFontSize([widthAt100], W * 0.9, 40, H * 0.3);
  const scaleY = Math.max(1, Math.min(maxStretch, (fill * H) / (capEm * size)));
  return {size, scaleY};
}

/** Rough advance width of `text` at 100px for when the browser can't measure (tests / fallback). */
export function estimateWidth100(text: string, letterSpacingEm = 0, emPerChar = 0.62): number {
  return text.length * (emPerChar + letterSpacingEm) * 100;
}

export type Box = {left: number; right: number; centerY: number; maxWidth: number};

/** Text box inside TikTok's safe area, with symmetric margins (7.5%W) so centred text sits on the frame's centre
 *  line. The platform UI (right-hand action column, bottom caption/description band) is avoided vertically:
 *  'lower' sits at 0.69 H, above the bottom ~18%; every preset keeps clear of the top status/tab bar. `y` (a
 *  fraction of the height, from the compiler's eye line) overrides the position. */
export function textBox(
  position: 'center' | 'upper' | 'lower',
  preset: string,
  width: number,
  height: number,
  y = 0,
): Box {
  const margin = Math.round(width * 0.075);
  const centerY =
    y > 0
      ? height * Math.min(0.8, Math.max(0.12, y))
      : position === 'upper'
        ? height * 0.24
        : position === 'lower'
          ? height * (preset === 'subtitle' ? 0.74 : 0.69)
          : height * 0.5;
  return {left: margin, right: margin, centerY, maxWidth: width - 2 * margin};
}

/** Lines a title needs: one while it fits at 85% or more of its wanted size, else as many as its width at the
 *  wanted size needs (up to 3). A long line no longer shrinks to the floor and runs off both edges (ran-takahashi's
 *  English subtitles, 2026-12-01). */
export function titleLineCount(widthAtWant: number, maxWidth: number, maxLines = 3): number {
  if (maxWidth <= 0 || widthAtWant * 0.85 <= maxWidth) return 1;
  return Math.min(maxLines, Math.ceil(widthAtWant / maxWidth));
}

/** Split text into at most `maxLines` lines of whole words, balancing character counts. */
export function splitLines(text: string, maxLines: number): string[] {
  return balanceLines(text.split(/\s+/).filter(Boolean), maxLines);
}

/** Words into at most `maxLines` lines that minimise the longest line (character count): balanced, so a short
 *  word never sits alone as an orphan on the last line ("ALL EYES ON / US"). Ties prefer fewer lines. */
export function balanceLines(words: string[], maxLines: number): string[] {
  const n = words.length;
  if (n <= 1 || maxLines <= 1) return [words.join(' ')];
  const k = Math.min(maxLines, n);
  const len = (a: number, b: number) => words.slice(a, b).join(' ').length;
  // best[j][i]: the smallest possible longest line splitting words[0..i) into j lines
  const best: number[][] = Array.from({length: k + 1}, () => new Array(n + 1).fill(Infinity));
  const cut: number[][] = Array.from({length: k + 1}, () => new Array(n + 1).fill(0));
  best[0][0] = 0;
  for (let j = 1; j <= k; j++)
    for (let i = j; i <= n; i++)
      for (let a = j - 1; a < i; a++) {
        const v = Math.max(best[j - 1][a], len(a, i));
        if (v < best[j][i]) {
          best[j][i] = v;
          cut[j][i] = a;
        }
      }
  let lines = 1;
  for (let j = 2; j <= k; j++) if (best[j][n] < best[lines][n]) lines = j;
  const out: string[] = [];
  for (let j = lines, i = n; j > 0; j--) {
    const a = cut[j][i];
    out.unshift(words.slice(a, i).join(' '));
    i = a;
  }
  return out;
}

/** Lines for a word-per-beat stack: a repeated word gets one line per repetition (MONEY / MONEY / MONEY),
 *  otherwise up to `maxPerLine` words a line, balanced. */
export function stackLines(words: string[], maxPerLine = 3, maxLines = 4): string[] {
  if (words.length > 1 && new Set(words.map((w) => w.toLowerCase().replace(/[^a-z0-9$%]/g, ''))).size === 1)
    return words.slice(0, 5);
  const lines = Math.min(maxLines, Math.max(1, Math.ceil(words.length / maxPerLine)));
  return balanceLines(words, lines);
}

/** Strobe: on for `on` frames, off for `off`, from the overlay's first frame (on). */
export function strobeOn(local: number, on = 2, off = 2): boolean {
  return local >= 0 && local % (on + off) < on;
}

export type ShadowToken = '' | 'none' | 'soft' | 'lift' | 'glow' | 'thin' | 'outline' | 'halo';

/** The only text treatments the references use (never an outline rim): none, a soft drop shadow, a plain caption
 *  lift, a white glow, or a thin navy stroke plus glow. */
export function shadowCss(token: ShadowToken): {textShadow?: string; WebkitTextStroke?: string; paintOrder?: string} {
  switch (token) {
    case 'outline': // sports-storyline captions: a heavy black stroke drawn under the fill, plus a drop shadow
      return {WebkitTextStroke: '0.11em #000', paintOrder: 'stroke fill', textShadow: '0 3px 6px rgba(0,0,0,0.6)'};
    case 'halo': // a dark or saturated fill (red, navy) on a mid-tone shot: a thin stroke plus a dark cloud behind the
      // word, so the fill reads against black instead of the picture (readbooks' red answer, 2026-12-01)
      return {
        WebkitTextStroke: '0.04em rgba(0,0,0,0.9)',
        paintOrder: 'stroke fill',
        textShadow: '0 0 0.25em rgba(0,0,0,0.9), 0 0 0.6em rgba(0,0,0,0.75), 0 0 1.2em rgba(0,0,0,0.5)',
      };
    case 'soft':
      return {textShadow: '0 2px 16px rgba(0,0,0,0.32)'};
    case 'lift':
      return {textShadow: '0 1px 3px rgba(0,0,0,0.5)'};
    case 'glow':
      return {textShadow: '0 0 6px rgba(255,255,255,0.55), 0 0 18px rgba(255,255,255,0.25)'};
    case 'thin':
      return {
        textShadow: '0 0 6px rgba(255,255,255,0.55), 0 0 18px rgba(255,255,255,0.25)',
        WebkitTextStroke: '0.018em rgba(10,14,40,0.9)',
      };
    default:
      return {};
  }
}

export type PresetLook = {case: 'upper' | 'as_is' | 'style'; tracking: number; shadow: ShadowToken};

/** Defaults per preset, which the style's per-preset look overrides. */
export function presetLook(preset: string): PresetLook {
  switch (preset) {
    case 'caption':
      return {case: 'as_is', tracking: 0.01, shadow: 'lift'};
    case 'impact': // T1 stamp: caps, tracked
      return {case: 'upper', tracking: 0.14, shadow: 'soft'};
    case 'drop': // T2 drop word: one word filling the frame
      return {case: 'upper', tracking: 0.02, shadow: 'none'};
    case 'kinetic': // T3 stack: condensed caps, wide tracking
      return {case: 'upper', tracking: 0.18, shadow: 'soft'};
    case 'typewriter':
      return {case: 'as_is', tracking: 0.02, shadow: 'soft'};
    case 'subtitle':
      return {case: 'as_is', tracking: 0, shadow: 'lift'};
    case 'franz': // designed caption card: captiondesign.py sets case, tracking and shadow itself
      return {case: 'as_is', tracking: 0, shadow: 'none'};
    default: // title card
      return {case: 'style', tracking: 0, shadow: 'soft'};
  }
}

// ---- franz: designed caption cards (src/edit_engine/captiondesign.py, caption_styles/franz.json) ----

/** Word index ranges [a, b) per line of a franz card. `lines` gives words per line; a missing or bad split
 *  (counts that don't add up to the card's words) is one line. */
export function franzLines(n: number, lines: number[] | undefined): Array<[number, number]> {
  const counts = (lines ?? []).filter((c) => c > 0);
  if (n <= 0) return [];
  if (counts.length === 0 || counts.reduce((a, b) => a + b, 0) !== n) return [[0, n]];
  const out: Array<[number, number]> = [];
  let a = 0;
  for (const c of counts) {
    out.push([a, a + c]);
    a += c;
  }
  return out;
}

/** Font size and vertical stretch of a franz card. Plain cards: the designed `size`, shrunk until every line
 *  fits `maxWidth`. A giant word (`fill` > 0): the size fits the width (capped at 0.32 H so a short word
 *  doesn't become a block), then the glyphs stretch upright until the cap height (`capEm`) reaches fill x H,
 *  at most `maxStretch` (the references' INDESTRUCTIBLE / APPEARED, ~3-6x). */
export function franzFit(
  widthsAt100: number[],
  maxWidth: number,
  H: number,
  {size = 0, fill = 0, capEm = 0.72, maxStretch = 5}: {size?: number; fill?: number; capEm?: number; maxStretch?: number} = {},
): {size: number; scaleY: number} {
  if (fill > 0) {
    const s = fitFontSize(widthsAt100, maxWidth, 24, H * 0.32);
    return {size: s, scaleY: Math.max(1, Math.min(maxStretch, (fill * H) / (capEm * s)))};
  }
  const want = size > 0 ? size : maxWidth / 8;
  return {size: Math.min(want, fitFontSize(widthsAt100, maxWidth, 14, want)), scaleY: 1};
}

/** Left edge of a block `blockW` wide centred at `x` (fraction of W), kept `margin` x W inside the frame. */
export function franzLeft(x: number, blockW: number, W: number, margin = 0.03): number {
  const cx = (x > 0 ? x : 0.5) * W;
  const lo = margin * W;
  const hi = W - margin * W - blockW;
  return Math.round(Math.max(lo, Math.min(hi, cx - blockW / 2)));
}
