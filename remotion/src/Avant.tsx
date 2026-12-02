// Avant techniques (EditPlan `fx`): picture-layer events render inside the graded picture, overlay events
// above the grade. Everything draws from one primitive, ProxyFrame: any proxy file at any proxy frame,
// via <Freeze>. Timing comes from the plan (Python); geometry math lives in fxmath.ts.
import React from 'react';
import {AbsoluteFill, Freeze, OffthreadVideo, staticFile} from 'remotion';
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
  num,
  portalGeometry,
  scanState,
  type ScanDir,
  stepAt,
  str,
  timecode,
  timelineX,
  waveAt,
  wedges,
} from './fxmath';
import {resolveFontFamily} from './fontmap';
import {measure100} from './fonts';
import {clamp01, ease} from './tracks';
import type {EditPlan, FxEvent, FxLayer} from './types';

type Ctx = {frame: number; W: number; H: number; fps: number};

/** One proxy frame, full size of its parent. */
export const ProxyFrame: React.FC<{src: string; frame: number; style?: React.CSSProperties}> = ({src, frame, style}) => (
  <Freeze frame={Math.max(0, Math.round(frame))}>
    <OffthreadVideo
      src={staticFile(src)}
      muted
      style={{position: 'absolute', inset: 0, width: '100%', height: '100%', objectFit: 'cover', ...style}}
    />
  </Freeze>
);

const LayerAt: React.FC<{layer: FxLayer | undefined; i: number}> = ({layer, i}) =>
  layer ? <ProxyFrame src={layer.src} frame={layerFrame(layer, i)} /> : null;

// --- picture layer -------------------------------------------------------------------------------------

const Remap: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => (
  <AbsoluteFill style={{background: '#000'}}>
    <LayerAt layer={e.layers[0]} i={c.frame - e.fromFrame} />
  </AbsoluteFill>
);

const LABEL: React.CSSProperties = {
  position: 'absolute',
  left: '5%',
  top: '4%',
  fontFamily: resolveFontFamily('Inter'),
  fontWeight: 600,
  letterSpacing: '0.08em',
  color: 'rgba(255,255,255,0.88)',
  textShadow: '0 0 6px rgba(0,0,0,0.9)',
  fontVariantNumeric: 'tabular-nums',
  whiteSpace: 'nowrap',
};

const Panels: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const s = stepAt(e.steps, c.frame);
  if (!s) return null;
  const gutter = num(e, 'gutter', 6);
  const flashFrames = num(e, 'flash', 3);
  const flash = flashFrames > 0 && s.i < flashFrames ? 0.85 * Math.pow(1 - s.i / flashFrames, 2) : 0;
  return (
    <AbsoluteFill style={{background: str(e, 'gutterColor', '#000')}}>
      {s.step.cells.map((cell, k) => {
        const w = cell.w * c.W;
        const h = cell.h * c.H;
        return (
          <div
            key={k}
            style={{
              position: 'absolute',
              left: cell.x * c.W + gutter / 2,
              top: cell.y * c.H + gutter / 2,
              width: Math.max(0, w - gutter),
              height: Math.max(0, h - gutter),
              overflow: 'hidden',
              boxShadow: num(e, 'shadow', 0) ? `0 ${0.02 * c.H}px ${0.045 * c.H}px rgba(0,0,0,0.28)` : undefined,
            }}
          >
            <LayerAt layer={cell.layer} i={s.i} />
            {flash > 0 ? <div style={{position: 'absolute', inset: 0, background: '#fff', opacity: flash}} /> : null}
            {cell.label ? (
              <div style={{...LABEL, fontSize: Math.max(11, w * 0.05)}}>
                {cell.label} · {timecode(c.frame + 1800 * (k + 1), c.fps)}
              </div>
            ) : null}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const Mirror: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const seg = num(e, 'segments', 6);
  const ws = wedges(seg, c.W, c.H);
  // (cx, cy): the detailed point the planner found; it is moved to the apex, with zoom to keep the wedge full
  const dx = 0.5 - num(e, 'cx', 0.5);
  const dy = 0.5 - num(e, 'cy', 0.5);
  const sc = mirrorScale(seg, c.W, c.H) * num(e, 'zoom', 1) * (1 + 2 * Math.max(Math.abs(dx), Math.abs(dy)));
  const rot = mirrorRotation(e.frames, c.frame, num(e, 'snapDeg', 360 / ws.length), num(e, 'snapEase', 4), num(e, 'spin', 0), e.fromFrame);
  const i = c.frame - e.fromFrame;
  return (
    <AbsoluteFill style={{background: '#000'}}>
      <AbsoluteFill style={{transform: `rotate(${rot.toFixed(3)}deg)`}}>
        {ws.map((w, k) => (
          <AbsoluteFill key={k} style={{clipPath: w.clip}}>
            <AbsoluteFill style={{transform: `${w.transform} scale(${sc.toFixed(4)})`}}>
              <AbsoluteFill style={{transform: `translate(${(dx * c.W).toFixed(2)}px, ${(dy * c.H).toFixed(2)}px)`}}>
                <LayerAt layer={e.layers[0]} i={i} />
              </AbsoluteFill>
            </AbsoluteFill>
          </AbsoluteFill>
        ))}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Portal: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const p = eventProgress(e, c.frame);
  const g = portalGeometry(p, num(e, 'px', 0.5) * c.W, num(e, 'py', 0.45) * c.H, num(e, 's0', 0.08), c.W, c.H);
  const i = c.frame - e.fromFrame;
  const edge = 1 - clamp01(p * 1.25);
  return (
    <AbsoluteFill style={{background: '#000', overflow: 'hidden'}}>
      <AbsoluteFill style={{transformOrigin: `${g.fx.toFixed(2)}px ${g.fy.toFixed(2)}px`, transform: `scale(${g.zoom.toFixed(5)})`}}>
        <LayerAt layer={e.layers[0]} i={i} />
      </AbsoluteFill>
      <div
        style={{
          position: 'absolute',
          left: g.rect.x,
          top: g.rect.y,
          width: g.rect.w,
          height: g.rect.h,
          overflow: 'hidden',
          boxShadow: `0 0 ${(30 * edge + 4).toFixed(1)}px rgba(255,255,255,${(0.55 * edge).toFixed(3)})`,
          outline: edge > 0.02 ? `${Math.max(1, 3 * edge).toFixed(2)}px solid rgba(255,255,255,${(0.9 * edge).toFixed(3)})` : undefined,
        }}
      >
        <LayerAt layer={e.layers[1]} i={i} />
      </div>
    </AbsoluteFill>
  );
};

const Scan: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const p = eventProgress(e, c.frame);
  const dir = str(e, 'direction', 'down') as ScanDir;
  const s = scanState(p, dir, c.W, c.H);
  const color = str(e, 'color', '#cdfaff');
  const band = num(e, 'band', 0.07) * (s.vertical ? c.W : c.H);
  const neg = num(e, 'negative', 0.85);
  const bandBox: React.CSSProperties =
    dir === 'down'
      ? {left: 0, top: s.pos - band, width: c.W, height: band, background: `linear-gradient(to top, rgba(255,255,255,${neg}), rgba(255,255,255,0))`}
      : dir === 'up'
        ? {left: 0, top: s.pos, width: c.W, height: band, background: `linear-gradient(to bottom, rgba(255,255,255,${neg}), rgba(255,255,255,0))`}
        : dir === 'right'
          ? {left: s.pos - band, top: 0, width: band, height: c.H, background: `linear-gradient(to left, rgba(255,255,255,${neg}), rgba(255,255,255,0))`}
          : {left: s.pos, top: 0, width: band, height: c.H, background: `linear-gradient(to right, rgba(255,255,255,${neg}), rgba(255,255,255,0))`};
  const line: React.CSSProperties = s.vertical
    ? {left: s.pos - 2, top: 0, width: 4, height: c.H}
    : {left: 0, top: s.pos - 2, width: c.W, height: 4};
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{clipPath: s.inset}}>
        <LayerAt layer={e.layers[0]} i={c.frame - e.fromFrame} />
      </AbsoluteFill>
      {p > 0 && p < 1 ? (
        <>
          <div style={{position: 'absolute', mixBlendMode: 'difference', ...bandBox}} />
          <div style={{position: 'absolute', background: '#fff', boxShadow: `0 0 28px 10px ${color}, 0 0 90px 24px ${color}`, ...line}} />
        </>
      ) : null}
    </AbsoluteFill>
  );
};

export const PictureFx: React.FC<{plan: EditPlan; frame: number}> = ({plan, frame}) => {
  const c: Ctx = {frame, W: plan.width, H: plan.height, fps: plan.fps};
  return (
    <>
      {activeFx(plan.fx, frame, true).map((e, k) => {
        const key = `${e.kind}-${e.fromFrame}-${k}`;
        switch (e.kind) {
          case 'remap':
            return <Remap key={key} e={e} c={c} />;
          case 'panels':
            return <Panels key={key} e={e} c={c} />;
          case 'mirror':
            return <Mirror key={key} e={e} c={c} />;
          case 'portal':
            return <Portal key={key} e={e} c={c} />;
          case 'scan':
            return <Scan key={key} e={e} c={c} />;
          default:
            return null;
        }
      })}
    </>
  );
};

// --- overlay layer -------------------------------------------------------------------------------------

type TypeGeo = {fontSize: number; baseline: number; stretch: number; hx: number; hy: number};
const typeCache = new Map<string, TypeGeo>();

/** Font size filling `fit` of the width, vertical stretch (capped at maxH of the height), the baseline that
 *  centres the glyphs, and the deepest point inside the ink (where a dive lands in footage, not paper). */
function typeGeometry(text: string, fam: string, weight: number, W: number, H: number, fit: number, stretch: number, maxH: number): TypeGeo {
  const key = [text, fam, weight, W, H, fit, stretch, maxH].join('|');
  const hit = typeCache.get(key);
  if (hit) return hit;
  let asc = 72;
  let desc = 0;
  const w100 = Math.max(1, measure100(text, fam, weight));
  const canvas = typeof document !== 'undefined' ? document.createElement('canvas') : null;
  const ctx = canvas?.getContext('2d') ?? null;
  if (ctx) {
    ctx.font = `${weight} 100px ${fam}`;
    const m = ctx.measureText(text);
    asc = m.actualBoundingBoxAscent || asc;
    desc = m.actualBoundingBoxDescent || 0;
  }
  const fontSize = (fit * W * 100) / w100;
  const glyphH = ((asc + desc) / 100) * fontSize;
  const st = Math.max(1, Math.min(stretch, (maxH * H) / Math.max(1, glyphH)));
  const baseline = H / 2 + (((asc - desc) / 100) * fontSize) / 2;
  let hx = W / 2;
  let hy = H / 2;
  if (canvas && ctx) {
    const k = 0.2;
    const cw = Math.round(W * k);
    const ch = Math.round(H * k);
    canvas.width = cw;
    canvas.height = ch;
    ctx.setTransform(k, 0, 0, k * st, 0, k * (H / 2 - (H / 2) * st));
    ctx.font = `${weight} ${fontSize}px ${fam}`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'alphabetic';
    ctx.fillStyle = '#fff';
    ctx.fillText(text, W / 2, baseline);
    const img = ctx.getImageData(0, 0, cw, ch).data;
    const mask = new Uint8Array(cw * ch);
    for (let i = 0; i < cw * ch; i++) mask[i] = img[i * 4 + 3] > 128 ? 1 : 0;
    const p = deepestInk(mask, cw, ch);
    if (p) {
      hx = (p.x + 0.5) / k;
      hy = (p.y + 0.5) / k;
    }
  }
  const geo = {fontSize, baseline, stretch: st, hx, hy};
  typeCache.set(key, geo);
  return geo;
}

const TypeMask: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const aw = activeWord(e.words, c.frame);
  if (!aw) return null;
  const last = aw.index === e.words.length - 1;
  const end = last ? e.fromFrame + e.durationFrames : e.words[aw.index + 1].frame;
  const fam = resolveFontFamily(str(e, 'font', 'Anton'));
  const weight = num(e, 'weight', 400);
  const text = num(e, 'uppercase', 1) ? aw.word.text.toUpperCase() : aw.word.text;
  const g = typeGeometry(text, fam, weight, c.W, c.H, num(e, 'fit', 0.9), num(e, 'stretch', 2.6), num(e, 'maxHeight', 0.8));
  const z = last ? diveScale(c.frame, end, num(e, 'dive', 0), num(e, 'diveZoom', 90)) : 1;
  const id = `tm-${e.fromFrame}-${aw.index}`;
  const tf =
    `translate(${g.hx.toFixed(2)} ${g.hy.toFixed(2)}) scale(${z.toFixed(4)}) translate(${(-g.hx).toFixed(2)} ${(-g.hy).toFixed(2)}) ` +
    `translate(0 ${c.H / 2}) scale(1 ${g.stretch.toFixed(4)}) translate(0 ${-c.H / 2})`;
  return (
    <AbsoluteFill>
      <svg width={c.W} height={c.H} viewBox={`0 0 ${c.W} ${c.H}`} style={{position: 'absolute', inset: 0}} aria-hidden>
        <defs>
          <mask id={id} maskUnits="userSpaceOnUse" x={0} y={0} width={c.W} height={c.H}>
            <rect width={c.W} height={c.H} fill="#fff" />
            <text x={c.W / 2} y={g.baseline} textAnchor="middle" fontFamily={fam} fontWeight={weight} fontSize={g.fontSize} fill="#000" transform={tf}>
              {text}
            </text>
          </mask>
        </defs>
        <rect width={c.W} height={c.H} fill={str(e, 'paper', '#efeae0')} opacity={num(e, 'paperOpacity', 1)} mask={`url(#${id})`} />
      </svg>
    </AbsoluteFill>
  );
};

// Label params (all optional; the defaults are the original classified-file stamp): labelColor, labelFont,
// labelWeight, labelSize (font px as a share of the bar height), labelTracking (em), labelAlign 'left'|'center'.
// The "MOGGED" bar over a face's eyes is a centred, bar-filling red label with grow 0 (it pops on).
const Redact: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const color = str(e, 'color', '#060606');
  const grow = num(e, 'grow', 2);
  const labelColor = str(e, 'labelColor', 'rgba(255,255,255,0.78)');
  const labelFont = str(e, 'labelFont', 'Inter');
  const labelWeight = num(e, 'labelWeight', 700);
  const labelSize = num(e, 'labelSize', 0.32);
  const labelTracking = num(e, 'labelTracking', 0.3);
  const centred = str(e, 'labelAlign', 'left') === 'center';
  return (
    <AbsoluteFill>
      {e.boxes.map((b, k) => {
        const st = boxState(b, c.frame, grow);
        if (!st.on) return null;
        const h = b.h * c.H;
        return (
          <div
            key={k}
            style={{
              position: 'absolute',
              left: b.x * c.W,
              top: b.y * c.H,
              width: b.w * c.W * ease('easeOutExpo', st.t),
              height: h,
              background: color,
              overflow: 'hidden',
            }}
          >
            {b.label ? (
              <span
                style={{
                  position: 'absolute',
                  left: centred ? '50%' : h * 0.35,
                  top: '50%',
                  transform: centred ? 'translate(-50%, -50%)' : 'translateY(-50%)',
                  fontFamily: resolveFontFamily(labelFont),
                  fontWeight: labelWeight,
                  fontSize: Math.max(10, h * labelSize),
                  letterSpacing: `${labelTracking}em`,
                  lineHeight: 1,
                  color: labelColor,
                  whiteSpace: 'nowrap',
                }}
              >
                {b.label}
              </span>
            ) : null}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

const INVERT: React.CSSProperties = {position: 'absolute', inset: 0, background: '#fff', mixBlendMode: 'difference'};

const Subliminal: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const mode = str(e, 'mode', 'text');
  if (e.layers[0]) {
    return (
      <AbsoluteFill style={{background: '#000'}}>
        <LayerAt layer={e.layers[0]} i={c.frame - e.fromFrame} />
        {mode === 'invert' ? <div style={INVERT} /> : null}
      </AbsoluteFill>
    );
  }
  const text = e.words[0]?.text ?? '';
  if (!text) return mode === 'invert' ? <div style={INVERT} /> : null;
  const fam = resolveFontFamily(str(e, 'font', 'Inter Tight'));
  const weight = num(e, 'weight', 800);
  const upper = text.toUpperCase();
  const size = Math.min((num(e, 'fit', 0.86) * c.W * 100) / Math.max(1, measure100(upper, fam, weight)), 0.3 * c.H);
  const bg = str(e, 'bg', '#000');
  return (
    <AbsoluteFill style={{background: bg === 'none' ? undefined : bg, alignItems: 'center', justifyContent: 'center'}}>
      {mode === 'invert' ? <div style={INVERT} /> : null}
      <div style={{fontFamily: fam, fontWeight: weight, fontSize: size, color: str(e, 'color', '#fff'), lineHeight: 1, whiteSpace: 'nowrap'}}>
        {upper}
      </div>
    </AbsoluteFill>
  );
};

const Consent: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const age = c.frame - e.fromFrame;
  const tick = num(e, 'tickFrame', e.fromFrame + e.durationFrames - 12);
  const inP = ease('easeOutExpo', clamp01((age + 1) / 8));
  const t = clamp01((c.frame - tick + 1) / 4);
  const pop = c.frame >= tick ? 1 + 0.14 * (1 - ease('easeOutExpo', clamp01((c.frame - tick) / 7))) : 1;
  const box = 0.085 * c.W;
  const fam = resolveFontFamily('Inter');
  const checked = c.frame >= tick;
  return (
    <AbsoluteFill>
      <AbsoluteFill style={{background: '#000', opacity: num(e, 'dim', 0.62) * inP}} />
      <AbsoluteFill style={{alignItems: 'center', justifyContent: 'center', opacity: inP, transform: `translateY(${(1 - inP) * 24}px)`}}>
        <div style={{display: 'flex', alignItems: 'center', gap: box * 0.42, width: c.W * 0.8}}>
          <svg width={box} height={box} viewBox="0 0 100 100" style={{flex: 'none', transform: `scale(${pop.toFixed(4)})`}} aria-hidden>
            <rect x={5} y={5} width={90} height={90} rx={12} fill={checked ? '#f2f2f0' : 'none'} stroke="#f2f2f0" strokeWidth={7} />
            <path
              d="M24 52 L43 70 L78 31"
              fill="none"
              stroke="#0b0b0b"
              strokeWidth={11}
              strokeLinecap="round"
              strokeLinejoin="round"
              pathLength={100}
              strokeDasharray={100}
              strokeDashoffset={100 * (1 - t)}
            />
          </svg>
          <div style={{fontFamily: fam, fontWeight: 500, fontSize: 0.043 * c.W, lineHeight: 1.25, color: '#f2f2f0'}}>
            {str(e, 'text', 'I have read and agree to the Terms of Service.')}
          </div>
        </div>
        {str(e, 'sub', '') ? (
          <div
            style={{
              marginTop: box * 0.6,
              width: c.W * 0.8,
              fontFamily: fam,
              fontWeight: 400,
              fontSize: 0.026 * c.W,
              lineHeight: 1.4,
              color: 'rgba(242,242,240,0.55)',
            }}
          >
            {str(e, 'sub', '')}
          </div>
        ) : null}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

const Hud: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const color = str(e, 'color', '#e8f7ff');
  const lock = num(e, 'lock', 5);
  const fam = resolveFontFamily('Inter');
  return (
    <AbsoluteFill>
      {num(e, 'timecode', 0) ? (
        <div style={{...LABEL, left: '6%', top: '5%', fontSize: 0.03 * c.W, color}}>
          <span style={{color: '#ff3b30', opacity: (c.frame >> 3) % 2 ? 1 : 0.2}}>●</span> REC {timecode(c.frame, c.fps)}
        </div>
      ) : null}
      {e.boxes.map((b, k) => {
        const st = boxState(b, c.frame, lock);
        if (!st.on) return null;
        const s = 1 + 0.7 * (1 - ease('easeOutExpo', st.t));
        const w = b.w * c.W * s;
        const h = b.h * c.H * s;
        const x = (b.x + b.w / 2) * c.W - w / 2;
        const y = (b.y + b.h / 2) * c.H - h / 2;
        const len = 0.22 * Math.min(w, h);
        const stroke = 3;
        const corner = (cs: React.CSSProperties) => <div style={{position: 'absolute', width: len, height: len, borderColor: color, borderStyle: 'solid', borderWidth: 0, ...cs}} />;
        const locked = st.t >= 1;
        return (
          <div key={k} style={{position: 'absolute', left: x, top: y, width: w, height: h}}>
            {corner({left: 0, top: 0, borderTopWidth: stroke, borderLeftWidth: stroke})}
            {corner({right: 0, top: 0, borderTopWidth: stroke, borderRightWidth: stroke})}
            {corner({left: 0, bottom: 0, borderBottomWidth: stroke, borderLeftWidth: stroke})}
            {corner({right: 0, bottom: 0, borderBottomWidth: stroke, borderRightWidth: stroke})}
            {b.label ? (
              <div
                style={{
                  position: 'absolute',
                  left: 0,
                  top: -0.035 * c.W,
                  fontFamily: fam,
                  fontWeight: 600,
                  fontSize: 0.024 * c.W,
                  letterSpacing: '0.12em',
                  color,
                  whiteSpace: 'nowrap',
                  textShadow: '0 0 6px rgba(0,0,0,0.9)',
                }}
              >
                {b.label}
                {locked && (c.frame >> 2) % 2 === 0 ? '  ■ LOCK' : ''}
              </div>
            ) : null}
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

// The edit's own timeline (THE EDITOR IS WATCHING). boxes: y 0 = a V1 clip (x = hue 0..1, label = file name,
// layers[k] = its thumbnail frame), y 1 = a T1 text block. frames = beat frames; params.bars, params.wave
// (char-coded energy per timeline frame), params.errorFrame (+ errorTitle / errorText): the export fails.
const Timeline: React.FC<{e: FxEvent; c: Ctx}> = ({e, c}) => {
  const {W, H} = c;
  const fam = resolveFontFamily('Inter');
  const errorAt = num(e, 'errorFrame', -1);
  const failed = errorAt >= 0 && c.frame >= errorAt;
  const ph = failed ? errorAt : c.frame; // the playhead dies with the export
  const win = num(e, 'window', 4 * c.fps);
  const anchor = 0.36;
  const lead = num(e, 'lead', 6);
  const slide = ease('easeOutExpo', clamp01((c.frame - e.fromFrame + 1) / Math.max(1, num(e, 'slide', 8))));
  const panelH = 0.25 * H;
  const headH = 0.032 * H;
  const rulerH = 0.022 * H;
  const rowT = 0.03 * H;
  const rowV = 0.07 * H;
  const rowA = panelH - headH - rulerH - rowT - rowV - 0.012 * H;
  const yT = headH + rulerH;
  const yV = yT + rowT;
  const yA = yV + rowV;
  const gutter = 0.065 * W;
  const X = (f: number) => timelineX(f, ph, W, win, anchor);
  const visible = (f0: number, f1: number) => X(f1) > gutter - 4 && X(f0) < W + 4;
  const bars = str(e, 'bars', '').split(',').filter(Boolean).map(Number);
  const wave = str(e, 'wave', '');
  const total = Math.max(1, wave.length);
  const pct = Math.min(100, Math.floor((100 * ph) / total));
  // waveform polygon over the visible window
  const pts: string[] = [];
  const bottom: string[] = [];
  for (let x = gutter; x <= W; x += 4) {
    const f = ph + ((x - anchor * W) / W) * win;
    const v = f < 0 || f >= total ? 0 : waveAt(wave, f);
    const amp = 0.04 + 0.92 * v;
    pts.push(`${x},${(yA + rowA / 2 - (amp * rowA) / 2).toFixed(1)}`);
    bottom.unshift(`${x},${(yA + rowA / 2 + (amp * rowA) / 2).toFixed(1)}`);
  }
  const small = 0.017 * W;
  return (
    <AbsoluteFill>
      <div style={{position: 'absolute', left: 0, top: H - panelH * slide, width: W, height: panelH, background: 'rgba(24,25,28,0.97)',
        borderTop: '2px solid #34363c', overflow: 'hidden', fontFamily: fam, fontVariantNumeric: 'tabular-nums'}}>
        {/* header: project, export progress, timecode */}
        <div style={{position: 'absolute', left: gutter * 0.4, top: headH * 0.28, fontSize: small, color: '#8d9099', whiteSpace: 'nowrap'}}>
          {str(e, 'name', 'EDIT_v37_FINAL_final2.prproj')}
        </div>
        <div style={{position: 'absolute', left: 0.44 * W, top: headH * 0.22, width: 0.26 * W, fontSize: small * 0.9, color: failed ? '#ff5a4f' : '#8d9099'}}>
          {failed ? `Export failed · ${pct}%` : `Exporting… ${pct}%`}
          <div style={{marginTop: 4, height: 4, background: '#33353b', borderRadius: 2}}>
            <div style={{width: `${pct}%`, height: 4, borderRadius: 2, background: failed ? '#ff3b30' : '#3d8bff'}} />
          </div>
        </div>
        <div style={{position: 'absolute', right: gutter * 0.4, top: headH * 0.12, fontSize: 0.03 * W, fontWeight: 600, color: '#e9eaee', letterSpacing: '0.04em'}}>
          {timecode(ph, c.fps)}
        </div>
        {/* ruler */}
        <div style={{position: 'absolute', left: 0, top: headH, width: W, height: rulerH, background: '#202125'}} />
        {e.frames.filter((f) => visible(f, f)).map((f) => (
          <div key={`b${f}`} style={{position: 'absolute', left: X(f), top: headH + rulerH * 0.62, width: 1.5, height: rulerH * 0.38, background: '#5d6069'}} />
        ))}
        {bars.filter((f) => visible(f, f)).map((f, k) => (
          <div key={`B${f}`} style={{position: 'absolute', left: X(f), top: headH + rulerH * 0.15, height: rulerH * 0.85, borderLeft: '2px solid #8d9099',
            paddingLeft: 4, fontSize: small * 0.7, color: '#8d9099', whiteSpace: 'nowrap'}}>
            {timecode(f, c.fps).slice(3)}
          </div>
        ))}
        {/* T1 text blocks */}
        {e.boxes.map((b, k) => {
          if (b.y !== 1 || b.fromFrame > ph + lead || !visible(b.fromFrame, b.fromFrame + b.durationFrames)) return null;
          const x0 = Math.max(gutter, X(b.fromFrame));
          return (
            <div key={`t${k}`} style={{position: 'absolute', left: x0, top: yT + 3, width: Math.max(2, X(b.fromFrame + b.durationFrames) - x0 - 2), height: rowT - 6,
              background: '#6b4fa3', borderRadius: 4, overflow: 'hidden', fontSize: small * 0.75, lineHeight: `${rowT - 6}px`, color: '#efe9ff', paddingLeft: 6, whiteSpace: 'nowrap'}}>
              {b.label}
            </div>
          );
        })}
        {/* V1 clips: each is dragged in by the cursor and lands on its cut */}
        {e.boxes.map((b, k) => {
          if (b.y !== 0 || b.fromFrame > ph + lead || !visible(b.fromFrame, b.fromFrame + b.durationFrames)) return null;
          const d = failed ? 1 : dragIn(c.frame, b.fromFrame, lead);
          const lift = 1 - ease('easeOutExpo', d);
          const x0 = X(b.fromFrame) + lift * 0.05 * W;
          const w = Math.max(2, X(b.fromFrame + b.durationFrames) - X(b.fromFrame) - 2);
          const y0 = yV + 3 - lift * 1.5 * rowV;
          const hit = !failed && c.frame >= b.fromFrame && c.frame < b.fromFrame + 3;
          const hue = Math.round(b.x * 360);
          const thumbW = Math.min(w, ((rowV - 6) * 9) / 16);
          return (
            <React.Fragment key={`v${k}`}>
              <div style={{position: 'absolute', left: x0, top: y0, width: w, height: rowV - 6, borderRadius: 6, overflow: 'hidden',
                background: `hsl(${hue} 42% 34%)`, border: `2px solid ${hit ? '#ffffff' : `hsl(${hue} 50% 58%)`}`,
                boxShadow: lift > 0.01 ? `0 ${18 * lift}px ${30 * lift}px rgba(0,0,0,0.55)` : undefined}}>
                <div style={{position: 'absolute', left: 0, top: 0, width: thumbW, height: '100%', overflow: 'hidden'}}>
                  <LayerAt layer={e.layers[k]} i={0} />
                </div>
                <div style={{position: 'absolute', left: thumbW + 6, bottom: 4, right: 4, fontSize: small * 0.72, color: '#f4f4f6', whiteSpace: 'nowrap', overflow: 'hidden'}}>
                  {b.label}
                </div>
              </div>
              {d < 1 || (c.frame - b.fromFrame >= 0 && c.frame - b.fromFrame < 3) ? (
                <svg width={0.04 * W} height={0.04 * W} viewBox="0 0 24 24" style={{position: 'absolute', left: x0 + Math.min(w * 0.5, 0.06 * W), top: y0 + rowV * 0.35}} aria-hidden>
                  <path d="M3 2 L3 20 L8 15 L11.5 22 L14.5 20.6 L11 13.8 L18 13.8 Z" fill="#fff" stroke="#000" strokeWidth={1.4} strokeLinejoin="round" />
                </svg>
              ) : null}
            </React.Fragment>
          );
        })}
        {/* A1 waveform: past bright, future dim */}
        <svg width={W} height={panelH} style={{position: 'absolute', left: 0, top: 0}} aria-hidden>
          <defs>
            <clipPath id={`tlpast-${e.fromFrame}`}><rect x={0} y={0} width={anchor * W} height={panelH} /></clipPath>
          </defs>
          <polygon points={[...pts, ...bottom].join(' ')} fill="#2f6b4f" />
          <polygon points={[...pts, ...bottom].join(' ')} fill="#4fd18b" clipPath={`url(#tlpast-${e.fromFrame})`} />
        </svg>
        {/* track headers */}
        <div style={{position: 'absolute', left: 0, top: yT, width: gutter, height: panelH - yT, background: '#1d1e22', borderRight: '1px solid #34363c'}} />
        {[['T1', yT, rowT], ['V1', yV, rowV], ['A1', yA, rowA]].map(([t, y, h]) => (
          <div key={t as string} style={{position: 'absolute', left: 0, top: y as number, width: gutter, height: h as number, display: 'flex', alignItems: 'center',
            justifyContent: 'center', fontSize: small * 0.85, fontWeight: 600, color: '#8d9099'}}>{t}</div>
        ))}
        {/* playhead */}
        <div style={{position: 'absolute', left: anchor * W - 1, top: headH, width: 2, height: panelH - headH, background: '#ff3b30'}} />
        <div style={{position: 'absolute', left: anchor * W - 9, top: headH, width: 18, height: rulerH * 0.7, background: '#ff3b30', borderRadius: '3px 3px 9px 9px'}} />
      </div>
      {failed ? (() => {
        const t = clamp01((c.frame - errorAt + 1) / 5);
        const sc = 0.9 + 0.1 * ease('easeOutExpo', t);
        return (
          <AbsoluteFill style={{background: `rgba(0,0,0,${(0.35 * t).toFixed(3)})`, alignItems: 'center', justifyContent: 'center'}}>
            <div style={{width: 0.8 * W, transform: `translateY(${-0.08 * H}px) scale(${sc.toFixed(4)})`, opacity: t, background: '#2b2c31', borderRadius: 0.025 * W,
              border: '1px solid #44464d', boxShadow: '0 30px 80px rgba(0,0,0,0.6)', padding: 0.05 * W, fontFamily: fam}}>
              <div style={{display: 'flex', alignItems: 'center', gap: 0.03 * W}}>
                <div style={{width: 0.075 * W, height: 0.075 * W, borderRadius: '50%', background: '#ff3b30', color: '#fff', fontWeight: 800, fontSize: 0.05 * W,
                  display: 'flex', alignItems: 'center', justifyContent: 'center', flex: 'none'}}>!</div>
                <div style={{fontSize: 0.045 * W, fontWeight: 700, color: '#f2f2f4'}}>{str(e, 'errorTitle', 'Export failed')}</div>
              </div>
              <div style={{marginTop: 0.03 * W, fontSize: 0.034 * W, lineHeight: 1.35, color: '#c4c6cc'}}>{str(e, 'errorText', '')}</div>
              <div style={{display: 'flex', justifyContent: 'flex-end', marginTop: 0.045 * W}}>
                <div style={{padding: `${0.014 * W}px ${0.05 * W}px`, borderRadius: 0.014 * W, background: '#3d8bff', color: '#fff', fontWeight: 600, fontSize: 0.032 * W}}>OK</div>
              </div>
            </div>
          </AbsoluteFill>
        );
      })() : null}
    </AbsoluteFill>
  );
};

// `top`: subliminal inserts cover everything (texts included), so they draw in a second pass above the texts.
export const OverlayFx: React.FC<{plan: EditPlan; frame: number; top?: boolean}> = ({plan, frame, top = false}) => {
  const c: Ctx = {frame, W: plan.width, H: plan.height, fps: plan.fps};
  return (
    <>
      {activeFx(plan.fx, frame, false).filter((e) => (e.kind === 'subliminal') === top).map((e, k) => {
        const key = `${e.kind}-${e.fromFrame}-${k}`;
        switch (e.kind) {
          case 'typeMask':
            return <TypeMask key={key} e={e} c={c} />;
          case 'redact':
            return <Redact key={key} e={e} c={c} />;
          case 'subliminal':
            return <Subliminal key={key} e={e} c={c} />;
          case 'consent':
            return <Consent key={key} e={e} c={c} />;
          case 'hud':
            return <Hud key={key} e={e} c={c} />;
          case 'timeline':
            return <Timeline key={key} e={e} c={c} />;
          default:
            return null;
        }
      })}
    </>
  );
};
