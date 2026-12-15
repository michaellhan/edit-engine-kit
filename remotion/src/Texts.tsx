// Typography for EditPlan `texts`, after the reference text study: every text cuts in and out on integer frames
// (on the beat or the spoken word), never slams, blurs, shakes or fades, and never wears an outline rim.
// Presets: title (card), caption (quiet, key word lifted), impact (serif stamp on the eye line), drop (one word
// filling the frame), kinetic (condensed caps, word per beat, stacked), typewriter, subtitle (or a corner tag).
// Layout math lives in text.ts.
import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';
import {cssOps, inverseOps, matteFile, type Op} from './behind';
import {resolveFontFamily} from './fontmap';
import {measure100} from './fonts';
import {titleFontSize} from './effects';
import {
  activeGroup,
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
  titleLineCount,
  typewriterCount,
} from './text';
import type {ShadowToken} from './text';
import type {EditPlan, TextOverlay, Word} from './types';

type Resolved = {
  family: string;
  color: string;
  weight: number;
  upper: boolean;
  italic: boolean;
  tracking: number; // em
  shadow: ShadowToken;
  opacity: number;
  W: number;
  H: number;
};

function resolve(t: TextOverlay, plan: EditPlan): Resolved {
  const s = plan.look.text;
  const preset = t.preset ?? 'title';
  const d = presetLook(preset);
  let weight = t.weight || s.weight || 700;
  if (!t.weight && preset === 'subtitle') weight = 500;
  if (!t.weight && preset === 'drop') weight = Math.max(weight, 800);
  const c = t.case || '';
  const upper = c === 'upper' ? true : c === 'as_is' || c === 'lower' ? false : d.case === 'upper' ? true : d.case === 'style' ? s.uppercase : false;
  return {
    family: resolveFontFamily(t.fontFamily || s.fontFamily),
    color: t.color || s.color || '#ffffff',
    weight,
    upper,
    italic: !!t.italic,
    tracking: t.tracking || (preset === 'title' ? s.letterSpacing || 0 : d.tracking),
    shadow: (t.shadow || d.shadow) as ShadowToken,
    opacity: t.opacity && t.opacity > 0 ? Math.min(1, t.opacity) : 1,
    W: plan.width,
    H: plan.height,
  };
}

const cased = (s: string, r: Resolved, t: TextOverlay) => (r.upper ? s.toUpperCase() : t.case === 'lower' ? s.toLowerCase() : s);

const font = (r: Resolved, size: number): React.CSSProperties => ({
  fontFamily: r.family,
  fontWeight: r.weight,
  fontStyle: r.italic ? 'italic' : 'normal',
  fontSize: size,
  letterSpacing: `${r.tracking}em`,
  color: r.color,
  ...shadowCss(r.shadow),
});

/** Centred block; tracking adds space after the last glyph too, so a right margin of -tracking keeps it centred. */
const Block: React.FC<{t: TextOverlay; r: Resolved; preset?: string; children: React.ReactNode; style?: React.CSSProperties}> = ({
  t,
  r,
  preset,
  children,
  style,
}) => {
  const b = textBox(t.position ?? 'center', preset ?? t.preset ?? 'title', r.W, r.H, t.y ?? 0);
  return (
    <div
      style={{
        position: 'absolute',
        left: b.left,
        right: b.right,
        top: b.centerY,
        transform: 'translateY(-50%)',
        textAlign: 'center',
        opacity: r.opacity,
        ...style,
      }}
    >
      {children}
    </div>
  );
};

/** Words laid out in their final positions from the first frame; each one shows from its own frame (hard cut).
 *  Ordinary spaces between them, so word spacing stays the font's own. */
const TimedLine: React.FC<{words: Word[]; frame: number; text: (w: Word) => string; style?: (w: Word) => React.CSSProperties}> = ({
  words,
  frame,
  text,
  style,
}) => (
  <>
    {words.map((w, i) => (
      <React.Fragment key={i}>
        {i > 0 ? ' ' : null}
        <span style={{visibility: frame >= w.frame ? 'visible' : 'hidden', ...(style ? style(w) : {})}}>{text(w)}</span>
      </React.Fragment>
    ))}
  </>
);

// ---- title: a card, hard cut in and out ----
const Title: React.FC<{t: TextOverlay; plan: EditPlan; r: Resolved}> = ({t, plan, r}) => {
  const text = cased(t.text, r, t);
  const b = textBox(t.position ?? 'center', 'title', r.W, r.H, t.y ?? 0);
  // an explicit size is a cap: a long one-line title shrinks to fit the frame instead of running off its edge
  // (burj-climb's 56 px hook lost "screen" off the right edge, 2026-11-29)
  // A line too long for its size wraps into balanced lines (a subtitle sentence) instead of shrinking past
  // legibility and running off both edges.
  const w100 = (s: string) => measure100(s, r.family, r.weight, r.tracking, r.italic);
  const want = t.size || titleFontSize(text, r.tracking, plan.width);
  const lines = splitLines(text, titleLineCount((w100(text) * want) / 100, b.maxWidth));
  const fit = fitFontSize(lines.map(w100), b.maxWidth, 36, 150);
  const size = Math.min(want, fit);
  return (
    <Block t={t} r={r}>
      {lines.map((line, i) => (
        <div key={i} style={{...font(r, size), whiteSpace: 'nowrap', marginRight: `-${r.tracking}em`, lineHeight: lines.length > 1 ? 1.15 : 1}}>
          {line}
        </div>
      ))}
    </Block>
  );
};

// ---- caption: small, centred, words hard-cut on as spoken; only the key word (Word.emph) stands out ----
const EMPH_WHITE = '#ffffff';
const EMPH_ACCENT = '#F2D21B';

const Caption: React.FC<{t: TextOverlay; frame: number; r: Resolved}> = ({t, frame, r}) => {
  const words = timedWords(t, 0.9);
  const end = t.fromFrame + t.durationFrames;
  const groups = groupCaptionWords(words, end, captionGroupOpts(t));
  const mode = t.emphasis || 'bright';
  const anyEmph = mode !== 'none' && words.some((w) => w.emph);
  const tier = mode === 'tier' && anyEmph ? <CaptionTier t={t} words={words} frame={frame} r={r} /> : null;
  const gi = activeGroup(groups, frame);
  if (gi < 0) return tier;
  const g = groups[gi];
  const b = textBox(t.position ?? 'lower', 'caption', r.W, r.H, t.y ?? 0);
  const line = g.words.map((w) => cased(w.text, r, t)).join(' ');
  const base = t.size || Math.round(r.W * 0.05);
  const pad = t.box ? 0.6 : 0; // box padding, em
  const fit = fitFontSize([measure100(line, r.family, r.weight, r.tracking, r.italic) * (1 + pad / 10)], b.maxWidth, 28, base);
  const size = Math.min(base, fit);
  // bright: the line in grey, the key word white with a glow (Thorfinn); color: the key word in one accent.
  // Only a group that holds the key word dims its other words; the rest of the caption reads at full brightness.
  const dim = mode === 'bright' && anyEmph && g.words.some((w) => w.emph);
  const emphStyle = (w: Word): React.CSSProperties => {
    if (!w.emph || !anyEmph || mode === 'tier') return dim ? {opacity: 0.68} : {};
    if (mode === 'color') return {color: t.emphColor || EMPH_ACCENT};
    return {color: t.emphColor || EMPH_WHITE, ...shadowCss('glow')};
  };
  return (
    <>
      {tier}
      <Block t={{...t, position: t.position ?? 'lower'}} r={r} preset="caption">
        <div
          style={{
            ...font(r, size),
            lineHeight: 1.12,
            display: t.box ? 'inline-block' : 'block',
            background: t.box || undefined,
            padding: t.box ? '0.10em 0.30em' : undefined,
          }}
        >
          <TimedLine
            // a plate that builds word by word holds only what has been said, so it grows with the line
            words={t.box && t.reveal ? g.words.filter((w) => w.frame <= frame) : g.words}
            frame={t.phrase ? Math.max(frame, g.words[g.words.length - 1].frame) : frame}
            text={(w) => cased(w.text, r, t)}
            style={emphStyle}
          />
        </div>
      </Block>
    </>
  );
};

/** Emphasis 'tier': the key word also shown big (Poppins 800 caps, ~0.085W) above the caption, from its spoken
 *  frame until the next key word or 1.5 s later (vvexeyy "STAY QUIET"). */
const CaptionTier: React.FC<{t: TextOverlay; words: Word[]; frame: number; r: Resolved}> = ({t, words, frame, r}) => {
  const keys = words.filter((w) => w.emph);
  const end = t.fromFrame + t.durationFrames;
  let k = -1;
  for (let i = 0; i < keys.length; i++) {
    const until = Math.min(keys[i + 1]?.frame ?? end, keys[i].frame + 45, end);
    if (frame >= keys[i].frame && frame < until) k = i;
  }
  if (k < 0) return null;
  const family = resolveFontFamily('Poppins');
  const word = keys[k].text.replace(/[.,!?;:"]+$/g, '').toUpperCase();
  const b = textBox('center', 'impact', r.W, r.H);
  const size = Math.min(r.W * 0.085 * 1.6, fitFontSize([measure100(word, family, 800, 0.01)], b.maxWidth, 40, r.W * 0.085 * 1.6));
  return (
    <Block t={{...t, position: 'center', y: Math.max(0.3, ((t.y || 0.69) - 0.09))}} r={{...r, opacity: 1}} preset="impact">
      <div style={{fontFamily: family, fontWeight: 800, fontSize: size, letterSpacing: '0.01em', lineHeight: 1, color: t.emphColor || '#F5F0E6', ...shadowCss('soft'), whiteSpace: 'nowrap'}}>
        {word}
      </div>
    </Block>
  );
};

// ---- impact: a one-line stamp across the eyes (T1), word by word on its frames, cut out on the beat ----
const Impact: React.FC<{t: TextOverlay; frame: number; r: Resolved}> = ({t, frame, r}) => {
  const text = cased(t.text, r, t);
  // words land on their own frames when timed; an untimed stamp lands whole on its first frame
  const parts = text.split(/\s+/).filter(Boolean);
  const tw = t.words && t.words.length === parts.length ? timedWords(t) : parts.map((p) => ({text: p, frame: t.fromFrame}));
  const words = tw.map((w, i) => ({...w, text: parts[i] ?? cased(w.text, r, t)}));
  const target = r.W * 0.66; // the stamp block: 60-70% of the width
  const oneLine = measure100(text, r.family, r.weight, r.tracking, r.italic);
  const maxPx = r.W * 0.27; // short caps (I AM): font-size ~0.27W
  let lines = [text];
  let size = t.size || fitFontSize([oneLine], target, 20, maxPx);
  if (!t.size && size < r.W * 0.075 && parts.length > 1) {
    lines = splitLines(text, 2);
    size = fitFontSize(lines.map((l) => measure100(l, r.family, r.weight, r.tracking, r.italic)), target, 20, maxPx);
  }
  let wi = 0;
  return (
    <Block t={t} r={r}>
      {lines.map((ln, li) => {
        const n = ln.split(/\s+/).length;
        const lw = words.slice(wi, wi + n);
        wi += n;
        return (
          <div key={li} style={{...font(r, size), lineHeight: 0.92, whiteSpace: 'nowrap', marginRight: `-${r.tracking}em`}}>
            <TimedLine words={lw} frame={frame} text={(w) => w.text} />
          </div>
        );
      })}
    </Block>
  );
};

// ---- drop: one word filling the frame on the drop (T2): light grey, translucent, stretched tall, optional 2/2 strobe ----
const Drop: React.FC<{t: TextOverlay; frame: number; r: Resolved}> = ({t, frame, r}) => {
  const local = frame - t.fromFrame;
  if (t.strobe && !strobeOn(local)) return null;
  const word = cased(t.text, r, t);
  const color = t.color || '#d9d9d9';
  const opacity = t.opacity && t.opacity > 0 ? t.opacity : 0.85;
  const fit = dropFit(measure100(word, r.family, r.weight, r.tracking, r.italic), r.W, r.H);
  const size = t.size || fit.size;
  return (
    <Block t={{...t, y: t.y || 0.5}} r={{...r, opacity}} style={{left: 0, right: 0}}>
      <div
        style={{
          ...font({...r, color}, size),
          lineHeight: 0.9,
          whiteSpace: 'nowrap',
          marginRight: `-${r.tracking}em`,
          transform: `scaleY(${fit.scaleY.toFixed(3)})`,
          transformOrigin: '50% 50%',
        }}
      >
        {word}
      </div>
    </Block>
  );
};

// ---- kinetic: condensed caps with wide tracking, one word per beat, stacked; all cut out together (T3) ----
const Kinetic: React.FC<{t: TextOverlay; frame: number; r: Resolved}> = ({t, frame, r}) => {
  const words = timedWords(t, 0.55).map((w) => ({...w, text: cased(w.text, r, t)}));
  if (words.length === 0) return null;
  const lines = stackLines(words.map((w) => w.text));
  const widths = lines.map((l) => measure100(l, r.family, r.weight, r.tracking, r.italic));
  const lead = 0.92;
  const size =
    t.size || Math.min(fitFontSize(widths, r.W * 0.86, 40, r.H * 0.2), (r.H * 0.6) / (lines.length * lead));
  let wi = 0;
  return (
    <Block t={t} r={r} style={{left: 0, right: 0}}>
      {lines.map((ln, li) => {
        const n = ln.split(/\s+/).length;
        const lw = words.slice(wi, wi + n);
        wi += n;
        return (
          <div key={li} style={{...font(r, size), lineHeight: lead, whiteSpace: 'nowrap', marginRight: `-${r.tracking}em`}}>
            <TimedLine words={lw} frame={frame} text={(w) => w.text} />
          </div>
        );
      })}
    </Block>
  );
};

// ---- typewriter: characters revealed in time, blinking block cursor ----
const Typewriter: React.FC<{t: TextOverlay; frame: number; r: Resolved}> = ({t, frame, r}) => {
  const local = frame - t.fromFrame;
  const text = cased(t.text, r, t);
  const n = typewriterCount(t, frame);
  const b = textBox(t.position ?? 'center', 'typewriter', r.W, r.H, t.y ?? 0);
  const longest = text.split(/\s+/).reduce((a, w) => (w.length > a.length ? w : a), '');
  const size =
    t.size ||
    Math.min(
      fitFontSize([measure100(text, r.family, r.weight, r.tracking)], b.maxWidth * 1.7, 60, 104), // ~2 lines
      fitFontSize([measure100(longest, r.family, r.weight, r.tracking)], b.maxWidth, 30, 200),
    );
  const done = n >= text.length;
  const cursorOn = !done || Math.floor(local / 8) % 2 === 0;
  return (
    <Block t={t} r={r}>
      <div style={{...font(r, size), lineHeight: 1.18}}>
        <span>{text.slice(0, n)}</span>
        {/* Non-atomic zero-width anchor: an inline-block here would add a line-break opportunity mid-word. */}
        <span style={{position: 'relative'}}>
          <span
            style={{
              position: 'absolute',
              left: '0.02em',
              top: '0.08em',
              width: '0.07em',
              height: '0.95em',
              background: r.color,
              opacity: cursorOn ? 0.9 : 0,
            }}
          />
        </span>
        <span style={{color: 'transparent', textShadow: 'none', WebkitTextStroke: '0'}}>{text.slice(n)}</span>
      </div>
    </Block>
  );
};

// ---- subtitle: a small clean line; with a box, a corner context tag (condensed caps on cream, top left) ----
const Subtitle: React.FC<{t: TextOverlay; r: Resolved}> = ({t, r}) => {
  if (t.box) {
    const text = t.case === 'as_is' ? t.text : t.text.toUpperCase();
    const tracking = t.tracking || 0.08;
    const size = t.size || Math.round(r.W * 0.032);
    return (
      <div style={{position: 'absolute', left: Math.round(r.W * 0.075), top: Math.round(r.H * 0.13), opacity: r.opacity}}>
        <div
          style={{
            fontFamily: r.family,
            fontWeight: r.weight,
            fontSize: size,
            letterSpacing: `${tracking}em`,
            lineHeight: 1,
            color: t.color || '#111111',
            background: t.box,
            padding: '0.32em 0.45em 0.28em 0.55em',
            whiteSpace: 'nowrap',
          }}
        >
          {text}
        </div>
      </div>
    );
  }
  const b = textBox(t.position ?? 'lower', 'subtitle', r.W, r.H, t.y ?? 0);
  const text = cased(t.text, r, t);
  const size = t.size || fitFontSize([measure100(text, r.family, r.weight, r.tracking)], b.maxWidth * 2, 34, 46);
  return (
    <Block t={{...t, preset: 'subtitle'}} r={r} preset="subtitle">
      <div style={{...font(r, size), lineHeight: 1.3}}>{text}</div>
    </Block>
  );
};

// ---- franz: one designed caption card (captiondesign.py). Words hard-cut on at their own frames; the card's
// face, size, colour, place and blend were chosen per card from the shot; a giant word stretches tall ----
const Franz: React.FC<{t: TextOverlay; frame: number; r: Resolved}> = ({t, frame, r}) => {
  if (t.strobe && !strobeOn(frame - t.fromFrame)) return null;
  const parts = t.text.split(/\s+/).filter(Boolean);
  const words: Word[] =
    t.words && t.words.length ? t.words : parts.map((p) => ({text: p, frame: t.fromFrame, emph: false}));
  if (words.length === 0) return null;
  const emphFamily = t.emphFont ? resolveFontFamily(t.emphFont) : r.family;
  const emphScale = t.emphScale && t.emphScale > 0 ? t.emphScale : 1;
  const text = (w: Word) => cased(w.text, r, t);
  const lines = franzLines(words.length, t.lines);
  // each line's width at 100px: the line in the card's face, corrected for the words set in the emphasis face
  const widths = lines.map(([a, b]) => {
    const ws = words.slice(a, b);
    let w = measure100(ws.map(text).join(' '), r.family, r.weight, r.tracking, r.italic);
    for (const x of ws)
      if (x.emph && (t.emphFont || emphScale !== 1))
        w +=
          measure100(text(x), emphFamily, r.weight, r.tracking, r.italic) * emphScale -
          measure100(text(x), r.family, r.weight, r.tracking, r.italic);
    return w;
  });
  const maxW = (t.width && t.width > 0 ? Math.min(0.98, t.width) : 0.86) * r.W;
  const fit = franzFit(widths, maxW, r.H, {size: t.size, fill: t.fill});
  const blockW = Math.min(maxW, (Math.max(...widths) * fit.size) / 100 + fit.size * 0.2);
  const lead = t.fill && t.fill > 0 ? 0.9 : lines.length > 1 ? 0.98 : 1.05;
  const emphStyle = (w: Word): React.CSSProperties =>
    w.emph
      ? {
          fontFamily: emphFamily,
          fontSize: fit.size * emphScale,
          ...(t.emphColor ? {color: t.emphColor} : {}),
        }
      : {};
  return (
    <div
      style={{
        position: 'absolute',
        left: franzLeft(t.x ?? 0, blockW, r.W),
        width: blockW,
        top: (t.y && t.y > 0 ? Math.min(0.9, Math.max(0.08, t.y)) : 0.5) * r.H,
        transform: `translateY(-50%) scaleY(${fit.scaleY.toFixed(3)})`,
        transformOrigin: '50% 50%',
        textAlign: 'center',
        opacity: r.opacity,
        mixBlendMode: (t.blend || undefined) as React.CSSProperties['mixBlendMode'],
      }}
    >
      {lines.map(([a, b], li) => (
        <div key={li} style={{...font(r, fit.size), lineHeight: lead, whiteSpace: 'nowrap', marginRight: `-${r.tracking}em`}}>
          <TimedLine words={words.slice(a, b)} frame={frame} text={text} style={emphStyle} />
        </div>
      ))}
    </div>
  );
};

/** One text overlay at timeline `frame` (renders nothing outside its range). */
/** The transforms a behind word's clip is drawn with this frame: the picture's (outer), then the clip's (inner). */
export type MaskOps = {outer: Op[]; inner: Op[]};

/** A word behind the subject (src/edit_engine/behind.py): masked by this frame's silhouette PNG (alpha = where
 * the word shows), the mask drawn inside the transforms its clip is drawn with and the word inside their exact
 * inverse, so the word stays where it was designed and the subject passes in front of it. The hidden Img holds
 * the frame until the mask has loaded. */
const BehindSubject: React.FC<{dir: string; frame: number; mask: MaskOps; children: React.ReactNode}> = ({
  dir,
  frame,
  mask,
  children,
}) => {
  const url = staticFile(matteFile(dir, frame));
  const m = `url("${url}")`;
  return (
    <AbsoluteFill style={{transform: cssOps(mask.outer)}}>
      <AbsoluteFill style={{transform: cssOps(mask.inner)}}>
        <AbsoluteFill
          style={{
            WebkitMaskImage: m,
            maskImage: m,
            WebkitMaskSize: 'cover',
            maskSize: 'cover',
            WebkitMaskPosition: 'center',
            maskPosition: 'center',
            WebkitMaskRepeat: 'no-repeat',
            maskRepeat: 'no-repeat',
          }}
        >
          <Img src={url} style={{position: 'absolute', left: 0, top: 0, width: 1, height: 1, opacity: 0}} />
          <AbsoluteFill style={{transform: cssOps(inverseOps(mask.inner))}}>
            <AbsoluteFill style={{transform: cssOps(inverseOps(mask.outer))}}>{children}</AbsoluteFill>
          </AbsoluteFill>
        </AbsoluteFill>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const TextLayer: React.FC<{t: TextOverlay; plan: EditPlan; frame: number; mask?: MaskOps | null}> = ({
  t,
  plan,
  frame,
  mask,
}) => {
  if (frame < t.fromFrame || frame >= t.fromFrame + t.durationFrames) return null;
  const el = <PresetText t={t} plan={plan} frame={frame} />;
  return t.matte && mask ? (
    <BehindSubject dir={t.matte} frame={frame} mask={mask}>
      {el}
    </BehindSubject>
  ) : (
    el
  );
};

const PresetText: React.FC<{t: TextOverlay; plan: EditPlan; frame: number}> = ({t, plan, frame}) => {
  const r = resolve(t, plan);
  switch (t.preset ?? 'title') {
    case 'caption':
      return <Caption t={t} frame={frame} r={r} />;
    case 'impact':
      return <Impact t={t} frame={frame} r={r} />;
    case 'drop':
      return <Drop t={t} frame={frame} r={r} />;
    case 'typewriter':
      return <Typewriter t={t} frame={frame} r={r} />;
    case 'kinetic':
      return <Kinetic t={t} frame={frame} r={r} />;
    case 'subtitle':
      return <Subtitle t={t} r={r} />;
    case 'franz':
      return <Franz t={t} frame={frame} r={r} />;
    default:
      return <Title t={t} plan={plan} r={r} />;
  }
};
