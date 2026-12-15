// Designed cards (EditPlan.cards): motion-graphic cards drawn above the graded picture and under the texts.
// The homa_dsp motivation montage (definition, toggle, branch, highlight, strike, stack, chat, pin, statement,
// sketch/image pop, red flash) and the isaac3or overlays (dictionary panel, symbol stamp, evidence snippet).
// All timing is in cardmath.ts (pure, unit tested); this file only lays things out. Sizes are in units of a
// 1080-wide vertical frame (u) so a landscape canvas scales them.
import React from 'react';
import {AbsoluteFill, Img, staticFile} from 'remotion';
import {
  backOut,
  branchPhases,
  cardMotion,
  clamp01,
  easeInOut,
  easeOut,
  fitPx,
  flashOpacity,
  mixHex,
  popScale,
  rankBeat,
  revealCount,
  step,
  togglePos,
  type CardEnter,
  type CardExit,
} from './cardmath';
import {measure100} from './fonts';
import {splitLines} from './text';
import type {Card, EditPlan} from './types';

const SERIF = "'Cormorant Garamond', 'Tinos', serif";
const BOOK = "'Tinos', serif";
const SANS = "'Inter', sans-serif";
const PAPER = '#e9e3d5';

const DEFAULT_ENTER: Record<string, CardEnter> = {flash: 'none', image: 'none', dictionary: 'fade', symbol: 'blur'};
const DEFAULT_EXIT: Record<string, CardExit> = {flash: 'none', image: 'none', dictionary: 'none', symbol: 'none'};

const num = (p: Card['params'], k: string, d: number): number => {
  const v = p?.[k];
  return typeof v === 'number' ? v : typeof v === 'string' && v !== '' && !Number.isNaN(Number(v)) ? Number(v) : d;
};
const str = (p: Card['params'], k: string, d: string): string => {
  const v = p?.[k];
  return typeof v === 'string' ? v : typeof v === 'number' ? String(v) : d;
};

function bgColor(bg: string): string | undefined {
  if (!bg || bg === 'none') return undefined;
  if (bg === 'black') return '#000000';
  if (bg === 'paper') return PAPER;
  if (bg === 'red') return '#b3000c';
  if (bg === 'white') return '#ffffff';
  return bg;
}

/** Faint paper grain (static turbulence, so it doesn't crawl). */
const PaperGrain: React.FC<{W: number; H: number}> = ({W, H}) => (
  <svg width={W} height={H} style={{position: 'absolute', inset: 0, opacity: 0.18, mixBlendMode: 'multiply'}} aria-hidden>
    <filter id="card-paper">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves={3} seed={7} />
      <feColorMatrix type="saturate" values="0" />
    </filter>
    <rect width={W} height={H} filter="url(#card-paper)" />
  </svg>
);

type KindProps = {c: Card; t: number; d: number; u: number; W: number; H: number};

const Definition: React.FC<KindProps> = ({c, t, u}) => {
  const color = c.color || '#f2f2f2';
  const word = c.text;
  const px = fitPx([measure100(word, SERIF, 500)], 860 * u, 70 * u, 230 * u); // read small on a phone at 168 (redmond)
  return (
    <div style={{width: 880 * u, color, fontFamily: SERIF, textAlign: 'left'}}>
      <div style={{fontSize: px, fontWeight: 500, lineHeight: 1, whiteSpace: 'nowrap'}}>{word}</div>
      {c.sub ? (
        <div style={{fontSize: 56 * u, fontStyle: 'italic', opacity: 0.85, marginTop: 14 * u}}>{c.sub}</div>
      ) : null}
      {c.note ? (
        <div
          style={{
            fontSize: 54 * u,
            opacity: clamp01((t - 4) / 5) * 0.9,
            marginTop: 18 * u,
            lineHeight: 1.25,
            fontFamily: BOOK,
          }}
        >
          {c.note}
        </div>
      ) : null}
    </div>
  );
};

const Toggle: React.FC<KindProps> = ({c, t, d, u}) => {
  const rows = c.lines.length ? c.lines : ['Motivation', 'Discipline'];
  const from = str(c.params, 'from', '10');
  const to = str(c.params, 'to', '01');
  const flip = num(c.params, 'flip', 0.4);
  const tw = 170 * u;
  const th = 96 * u;
  const kn = 80 * u;
  return (
    <div style={{display: 'flex', flexDirection: 'column', gap: 64 * u}}>
      {rows.map((label, i) => {
        const p = togglePos(from[i] === '1', to[i] === '1', t, d, flip + i * 0.04);
        return (
          <div key={i} style={{display: 'flex', alignItems: 'center', gap: 44 * u}}>
            <div
              style={{
                width: tw,
                height: th,
                borderRadius: th / 2,
                background: mixHex('#8e8e93', '#34c759', p),
                position: 'relative',
              }}
            >
              <div
                style={{
                  position: 'absolute',
                  top: (th - kn) / 2,
                  left: (th - kn) / 2 + p * (tw - th),
                  width: kn,
                  height: kn,
                  borderRadius: kn / 2,
                  background: '#ffffff',
                  boxShadow: `0 ${4 * u}px ${10 * u}px rgba(0,0,0,0.35)`,
                }}
              />
            </div>
            <div style={{fontFamily: SERIF, fontWeight: 500, fontSize: 88 * u, color: c.color || '#f2f2f2'}}>{label}</div>
          </div>
        );
      })}
    </div>
  );
};

/** Decision tree: root -> (a, b); a -> (a1, a2); b -> (b1). lines = [root, a, b, a1, a2, b1]. It draws in, then
 * the camera pushes into leaf `win` (index into lines, default 3). */
const Branch: React.FC<KindProps> = ({c, t, d, u, W, H}) => {
  const L = c.lines.length >= 6 ? c.lines : ['If you', 'Try', "Don't try", 'Win', 'Lose', 'Lose'];
  const [p1, p2, p3, push] = branchPhases(t, d, num(c.params, 'draw', 0.7));
  const cx = W / 2;
  const cy = H / 2;
  const w100 = (s: string, big = false) => measure100(s, SANS, big ? 700 : 600) / 100;
  // the second fork starts after the longer middle label, so no line runs through "Get up" / "Stay down"
  const aEnd = cx - 40 * u + 14 * u + w100(L[1]) * 50 * u;
  const bEnd = cx - 40 * u + 14 * u + w100(L[2]) * 50 * u;
  const jx = Math.max(cx + 150 * u, aEnd + 50 * u);
  const lx = Math.max(jx + 150 * u, bEnd + 80 * u);
  const P = {
    root: [cx - 330 * u, cy],
    j0: [cx - 190 * u, cy],
    a: [cx - 40 * u, cy - 150 * u],
    b: [cx - 40 * u, cy + 150 * u],
    j1: [jx, cy - 150 * u],
    a1: [lx, cy - 280 * u],
    a2: [lx, cy - 40 * u],
    b1: [lx, cy + 150 * u],
  } as const;
  const aOut = aEnd + 16 * u;
  const bOut = bEnd + 16 * u;
  const leafPts = [P.a1, P.a2, P.b1];
  const win = Math.min(5, Math.max(3, num(c.params, 'win', 3)));
  const focus = leafPts[win - 3];
  const z = 1 + 1.6 * push;
  const ox = (cx - (focus[0] + 70 * u)) * push;
  const oy = (cy - focus[1]) * push;
  const stroke = c.color || '#ffffff';
  const sw = 4 * u;
  const seg = (x1: number, y1: number, x2: number, y2: number, p: number, k: string) => (
    <line key={k} x1={x1} y1={y1} x2={x1 + (x2 - x1) * p} y2={y1 + (y2 - y1) * p} stroke={stroke} strokeWidth={sw} />
  );
  const label = (s: string, x: number, y: number, p: number, k: string, big = false, end = false) => (
    <text
      key={k}
      x={x}
      y={y}
      textAnchor={end ? 'end' : 'start'}
      fill={stroke}
      opacity={p}
      fontFamily={SANS}
      fontWeight={big ? 700 : 600}
      fontSize={(big ? 60 : 50) * u}
      dominantBaseline="middle"
    >
      {s}
    </text>
  );
  const fadeOthers = 1 - 0.85 * push;
  // fit the whole tree (root label to the widest leaf label) inside the frame, centred: long labels ("If you
  // fall", "Fall again") ran off the left edge (redmond, 2026-12-01)
  // a long root ("When they catch you") wraps onto two lines instead of shrinking the whole tree (iguana)
  const rootLines = L[0].length > 12 && L[0].includes(' ') ? splitLines(L[0], 2) : [L[0]];
  const left = P.root[0] - 18 * u - Math.max(...rootLines.map((s) => w100(s))) * 50 * u;
  const right = Math.max(...leafPts.map((pt, i) => pt[0] + 14 * u + w100(L[3 + i], 3 + i === win) * (3 + i === win ? 60 : 50) * u));
  const fit = Math.min(1, (W - 120 * u) / Math.max(1, right - left));
  const shift = cx - (left + right) / 2;
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <g transform={`translate(${ox} ${oy}) translate(${cx} ${cy}) scale(${z * fit}) translate(${-cx + shift} ${-cy})`}>
        {rootLines.map((s, i) =>
          label(s, P.root[0] - 18 * u, P.root[1] + (i - (rootLines.length - 1) / 2) * 58 * u, p1 * fadeOthers, `r${i}`, false, true),
        )}
        {seg(P.root[0], P.root[1], P.j0[0], P.j0[1], p1, 's0')}
        {seg(P.j0[0], P.j0[1], P.j0[0], P.a[1], p1, 's1')}
        {seg(P.j0[0], P.j0[1], P.j0[0], P.b[1], p1, 's2')}
        {seg(P.j0[0], P.a[1], P.a[0], P.a[1], p2, 's3')}
        {seg(P.j0[0], P.b[1], P.b[0], P.b[1], p2, 's4')}
        {label(L[1], P.a[0] + 14 * u, P.a[1], p2 * fadeOthers, 'a')}
        {label(L[2], P.b[0] + 14 * u, P.b[1], p2 * fadeOthers, 'b')}
        {seg(P.j1[0], P.j1[1], P.j1[0], P.a1[1], p3, 's5')}
        {seg(P.j1[0], P.j1[1], P.j1[0], P.a2[1], p3, 's6')}
        {seg(aOut, P.a[1], P.j1[0], P.j1[1], p3, 's7')}
        {seg(P.j1[0], P.a1[1], P.a1[0], P.a1[1], p3, 's8')}
        {seg(P.j1[0], P.a2[1], P.a2[0], P.a2[1], p3, 's9')}
        {seg(bOut, P.b[1], P.b1[0], P.b1[1], p3, 's10')}
        {leafPts.map((pt, i) =>
          label(L[3 + i], pt[0] + 14 * u, pt[1], p3 * (3 + i === win ? 1 : fadeOthers), `l${i}`, 3 + i === win),
        )}
      </g>
    </svg>
  );
};

const Highlight: React.FC<KindProps> = ({c, t, u}) => {
  const lines = c.lines.length ? c.lines : c.text.split('\n');
  const hl = c.accent || '#e4dd3f';
  const px = fitPx(lines.map((s) => measure100(s, BOOK, 400)), 860 * u, 50 * u, 104 * u);
  return (
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8 * u}}>
      {lines.map((s, i) => {
        const p = easeOut(step(t, 2 + i * 6, 8));
        return (
          <div key={i} style={{position: 'relative', padding: `${4 * u}px ${16 * u}px`}}>
            <div
              style={{
                position: 'absolute',
                left: 0,
                top: '12%',
                height: '80%',
                width: `${p * 100}%`,
                background: hl,
                opacity: 0.85,
              }}
            />
            <span style={{position: 'relative', fontFamily: BOOK, fontSize: px, color: c.color || '#161616', whiteSpace: 'nowrap'}}>{s}</span>
          </div>
        );
      })}
    </div>
  );
};

const Strike: React.FC<KindProps> = ({c, t, d, u}) => {
  const [a, b] = c.lines.length >= 2 ? c.lines : [c.text, c.sub];
  const color = c.color || '#111111';
  const px = fitPx([measure100(a, SANS, 700), measure100(b, SANS, 700)], 820 * u, 40 * u, 84 * u);
  const s = easeOut(step(t, 3, 6));
  const show = step(t, Math.round(d * 0.4), 4);
  return (
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 22 * u, color}}>
      <div style={{position: 'relative', fontFamily: SANS, fontWeight: 700, fontSize: px * 0.8, opacity: 0.85, whiteSpace: 'nowrap'}}>
        {a}
        <div style={{position: 'absolute', left: 0, top: '52%', height: 6 * u, width: `${s * 100}%`, background: color}} />
      </div>
      <div style={{fontFamily: SANS, fontWeight: 700, fontSize: px, opacity: show, whiteSpace: 'nowrap'}}>{b}</div>
    </div>
  );
};

const Stack: React.FC<KindProps> = ({c, t, u}) => {
  const first = c.lines[0] ?? c.text;
  const rest = c.lines.slice(1);
  const n = revealCount(rest.length, t, 4, num(c.params, 'every', 3));
  const px = fitPx([measure100(first, BOOK, 400)], 760 * u, 50 * u, 110 * u);
  return (
    <div style={{display: 'flex', flexDirection: 'column', alignItems: 'flex-start', fontFamily: BOOK, whiteSpace: 'nowrap'}}>
      <div style={{position: 'relative', fontSize: px, color: c.color || '#161616', padding: `0 ${10 * u}px`}}>
        <div style={{position: 'absolute', inset: '10% 0 8% 0', background: c.accent || '#cfe33b', opacity: 0.9}} />
        <span style={{position: 'relative'}}>{first}</span>
      </div>
      {rest.slice(0, n).map((s, i) => (
        <div key={i} style={{fontSize: px, color: '#2b2b2b', opacity: Math.max(0.12, 0.85 - i * 0.11), padding: `0 ${10 * u}px`}}>
          {s}
        </div>
      ))}
    </div>
  );
};

const Icon: React.FC<{d: string; u: number}> = ({d, u}) => (
  <svg width={44 * u} height={44 * u} viewBox="0 0 24 24" fill="none" stroke="#b4b4b4" strokeWidth={1.8}>
    <path d={d} strokeLinecap="round" strokeLinejoin="round" />
  </svg>
);
const ICONS = [
  'M8 8h11v11H8zM5 16V5h11', // copy
  'M4 10v4h3l5 4V6L7 10H4zM16 9a4 4 0 010 6', // speaker
  'M7 11v9H4v-9h3zm0 0l4-7a2 2 0 012 2v3h5a2 2 0 012 2l-1.5 7a2 2 0 01-2 1.5H7', // thumbs up
  'M7 13V4H4v9h3zm0 0l4 7a2 2 0 002-2v-3h5a2 2 0 002-2l-1.5-7A2 2 0 0016.5 4H7', // thumbs down
  'M12 4v11M7 9l5-5 5 5M5 15v4h14v-4', // share
];

/** A chat exchange: the user's grey bubble (sub), then the reply in bold (text) with the reply icons row. */
const Chat: React.FC<KindProps> = ({c, t, d, u}) => {
  const reply = step(t, Math.round(d * num(c.params, 'reply', 0.35)), 4);
  return (
    <div style={{width: 900 * u, display: 'flex', flexDirection: 'column', gap: 60 * u, fontFamily: SANS}}>
      {c.sub ? (
        <div style={{alignSelf: 'flex-end', background: '#2f2f2f', color: '#ececec', borderRadius: 40 * u, padding: `${22 * u}px ${36 * u}px`, fontSize: 44 * u}}>
          {c.sub}
        </div>
      ) : null}
      <div style={{opacity: reply, transform: `translateY(${(1 - reply) * 20 * u}px)`}}>
        <div style={{color: c.color || '#ffffff', fontWeight: 700, fontSize: 84 * u, lineHeight: 1.1}}>{c.text}</div>
        <div style={{display: 'flex', gap: 30 * u, marginTop: 26 * u}}>
          {ICONS.map((p, i) => (
            <Icon key={i} d={p} u={u} />
          ))}
        </div>
      </div>
    </div>
  );
};

/** The comfort zone and the pin far outside it: the camera starts on the circle and pulls back to the pin. */
const Pin: React.FC<KindProps> = ({c, t, d, u, W, H}) => {
  const zone = c.lines[0] ?? 'COMFORT ZONE';
  const goal = c.lines[1] ?? 'YOUR POTENTIAL';
  const [g1, g2] = goal.split(' ').length > 1 ? [goal.split(' ')[0], goal.split(' ').slice(1).join(' ')] : [goal, ''];
  const pull = easeInOut(step(t, 2, Math.round(d * 0.55)));
  const pinIn = backOut(step(t, Math.round(d * 0.3), 8));
  const ccx = W / 2 - 220 * u;
  const ccy = H / 2 + 260 * u;
  const pcx = W / 2 + 170 * u;
  const pcy = H / 2 - 220 * u;
  const z = 1.9 - 0.9 * pull;
  const fx = ccx + (W / 2 - ccx) * pull;
  const fy = ccy + (H / 2 - ccy) * pull;
  const red = c.accent || '#e8453c';
  return (
    <svg width={W} height={H} style={{position: 'absolute', inset: 0}}>
      <defs>
        <path id="zone-arc" d={`M ${ccx - 230 * u} ${ccy} A ${230 * u} ${150 * u} 0 0 1 ${ccx + 230 * u} ${ccy}`} />
      </defs>
      <g transform={`translate(${W / 2} ${H / 2}) scale(${z}) translate(${-fx} ${-fy})`}>
        <ellipse cx={ccx} cy={ccy} rx={250 * u} ry={165 * u} fill="none" stroke="#d8d8d8" strokeWidth={5 * u} />
        <text fill="#e6e6e6" fontFamily={SANS} fontWeight={700} fontSize={30 * u} letterSpacing={3 * u}>
          <textPath href="#zone-arc" startOffset="50%" textAnchor="middle">
            {zone}
          </textPath>
        </text>
        {/* a stick figure standing on the rim, looking out */}
        <g stroke="#e6e6e6" strokeWidth={4 * u} fill="none" transform={`translate(${ccx + 170 * u} ${ccy - 175 * u})`}>
          <circle cx={0} cy={-46 * u} r={12 * u} />
          <line x1={0} y1={-34 * u} x2={0} y2={0} />
          <line x1={0} y1={0} x2={-12 * u} y2={26 * u} />
          <line x1={0} y1={0} x2={12 * u} y2={26 * u} />
          <line x1={-14 * u} y1={-22 * u} x2={14 * u} y2={-18 * u} />
        </g>
        <g transform={`translate(${pcx} ${pcy}) scale(${Math.max(0, pinIn)})`}>
          <path
            d={`M0 ${40 * u} C ${-30 * u} ${0} ${-34 * u} ${-18 * u} ${-34 * u} ${-34 * u} A ${34 * u} ${34 * u} 0 1 1 ${34 * u} ${-34 * u} C ${34 * u} ${-18 * u} ${30 * u} 0 0 ${40 * u} Z`}
            fill={red}
          />
          <circle cx={0} cy={-34 * u} r={12 * u} fill="#7a1d18" />
          <text x={56 * u} y={-44 * u} fill="#ffffff" fontFamily={SANS} fontWeight={800} fontSize={54 * u}>
            {g1}
          </text>
          <text x={56 * u} y={14 * u} fill="#ffffff" fontFamily={SANS} fontWeight={800} fontSize={54 * u}>
            {g2}
          </text>
        </g>
      </g>
    </svg>
  );
};

/** One line or a stack: serif ("Born to Win.") or heavy sans stacked a line at a time ("remember / why / you /
 * started."). params.face = serif | heavy | sans; params.reveal = lines | words | all. */
const Statement: React.FC<KindProps> = ({c, t, u}) => {
  const face = str(c.params, 'face', 'serif');
  const lines = c.lines.length ? c.lines : [c.text];
  const fam = face === 'serif' ? SERIF : SANS;
  const wt = face === 'heavy' ? 900 : face === 'sans' ? 700 : 500;
  const track = face === 'heavy' ? -0.045 : 0;
  const maxPx = (face === 'heavy' ? 190 : 150) * u;
  const px = fitPx(lines.map((s) => measure100(s, fam, wt, track)), 880 * u, 40 * u, maxPx);
  const reveal = str(c.params, 'reveal', face === 'heavy' ? 'lines' : 'all');
  const n = reveal === 'lines' ? revealCount(lines.length, t, 0, num(c.params, 'every', 4)) : lines.length;
  return (
    <div
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: face === 'heavy' ? 'flex-start' : 'center',
        width: 900 * u,
        color: c.color || '#f4f4f4',
        fontFamily: fam,
        fontWeight: wt,
        fontSize: px,
        letterSpacing: `${track}em`,
        lineHeight: face === 'heavy' ? 0.92 : 1.1,
        textAlign: face === 'heavy' ? 'left' : 'center',
      }}
    >
      {lines.map((s, i) => (
        <div key={i} style={{opacity: i < n ? 1 : 0, whiteSpace: 'nowrap'}}>
          {s}
        </div>
      ))}
    </div>
  );
};

/** A still (a pencil sketch of the hook's subject) that pops in small over the picture, then fills the frame. */
const ImageCard: React.FC<KindProps> = ({c, t, d, u, W}) => {
  if (!c.src) return null;
  const s = popScale(t, d, num(c.params, 's0', 0.34), num(c.params, 's1', 1), num(c.params, 'grow', 0.4));
  const w = num(c.params, 'w', 0.86) * W;
  return (
    <div style={{transform: `scale(${s})`, boxShadow: `0 ${12 * u}px ${40 * u}px rgba(0,0,0,0.45)`, lineHeight: 0}}>
      <Img src={staticFile(c.src)} style={{width: w, height: 'auto', display: 'block'}} />
    </div>
  );
};

/** A dark dictionary panel laid over the picture (isaac3or: "ma·nip·u·la·tor" over the black-and-white re-read). */
const Dictionary: React.FC<KindProps> = ({c, u}) => (
  <div style={{width: 960 * u, fontFamily: SANS, color: '#e8eaed', textAlign: 'left'}}>
    <div style={{fontSize: 34 * u, color: '#9aa0a6', marginBottom: 18 * u}}>Dictionary</div>
    <div style={{fontSize: 74 * u, fontWeight: 400, letterSpacing: '0.01em'}}>{c.text}</div>
    {c.sub ? <div style={{fontSize: 34 * u, fontStyle: 'italic', color: '#9aa0a6', marginTop: 6 * u}}>{c.sub}</div> : null}
    <ol style={{margin: `${24 * u}px 0 0 0`, paddingLeft: 46 * u, fontSize: 36 * u, lineHeight: 1.35, color: '#d6d8db'}}>
      {c.lines.map((s, i) => (
        <li key={i} style={{marginBottom: 12 * u}}>
          {s}
        </li>
      ))}
    </ol>
  </div>
);

/** A triangle stamp: a label on each side and a title inside (isaac3or's "THE DARK TRIAD"). */
const Symbol: React.FC<KindProps> = ({c, u}) => {
  const S = 640 * u;
  const h = (S * Math.sqrt(3)) / 2;
  const sides = c.lines.length >= 3 ? c.lines : ['NARCISSISM', 'PSYCHOPATHY', 'MACHIAVELLIANISM'];
  const col = c.color || '#ffffff';
  const A = [S / 2, 0];
  const B = [S, h];
  const C = [0, h];
  const title = c.text.split('\n');
  // outward normal of the left edge (C -> A); the right edge mirrors it
  const len = Math.hypot(S / 2, h);
  const nx = -h / len;
  const ny = -(S / 2) / len;
  const off = 22 * u;
  return (
    <svg width={S + 120 * u} height={h + 120 * u} viewBox={`${-60 * u} ${-60 * u} ${S + 120 * u} ${h + 120 * u}`}>
      <defs>
        <path id="sym-l" d={`M ${C[0] + nx * off} ${C[1] + ny * off} L ${A[0] + nx * off} ${A[1] + ny * off}`} />
        <path id="sym-r" d={`M ${A[0] - nx * off} ${A[1] + ny * off} L ${B[0] - nx * off} ${B[1] + ny * off}`} />
        <path id="sym-b" d={`M ${C[0]} ${C[1] + 50 * u} L ${B[0]} ${B[1] + 50 * u}`} />
      </defs>
      <polygon points={`${A} ${B} ${C}`} fill="none" stroke={col} strokeWidth={14 * u} strokeLinejoin="miter" />
      {(['sym-l', 'sym-r', 'sym-b'] as const).map((id, i) => (
        <text key={id} fill={col} fontFamily={SANS} fontWeight={800} fontSize={34 * u} letterSpacing={2 * u}>
          <textPath href={`#${id}`} startOffset="50%" textAnchor="middle">
            {sides[i]}
          </textPath>
        </text>
      ))}
      {title.map((s, i) => (
        <text
          key={i}
          x={S / 2}
          y={h * 0.66 + (i - (title.length - 1) / 2) * 70 * u}
          fill={col}
          fontFamily={SANS}
          fontWeight={900}
          fontSize={60 * u}
          textAnchor="middle"
          dominantBaseline="middle"
          letterSpacing={-1 * u}
        >
          {s}
        </text>
      ))}
    </svg>
  );
};

/** A search-result style evidence snippet: source line, then the finding with its key phrase marked (accent). */
const Evidence: React.FC<KindProps> = ({c, t, u}) => {
  const phrase = c.sub;
  const txt = c.text;
  const i = phrase ? txt.toLowerCase().indexOf(phrase.toLowerCase()) : -1;
  const mark = easeOut(step(t, 5, 8));
  const hl = c.accent || '#3b4f8f';
  return (
    <div style={{width: 940 * u, background: '#202124', borderRadius: 26 * u, padding: `${40 * u}px ${46 * u}px`, fontFamily: SANS, textAlign: 'left', boxShadow: `0 ${10 * u}px ${40 * u}px rgba(0,0,0,0.5)`}}>
      {c.note ? <div style={{fontSize: 30 * u, color: '#9aa0a6', marginBottom: 20 * u}}>{c.note}</div> : null}
      <div style={{fontSize: 46 * u, lineHeight: 1.38, color: '#e8eaed'}}>
        {i < 0 ? (
          txt
        ) : (
          <>
            {txt.slice(0, i)}
            <span style={{background: `linear-gradient(to right, ${hl} ${mark * 100}%, transparent ${mark * 100}%)`, color: '#ffffff', padding: `0 ${4 * u}px`}}>
              {txt.slice(i, i + phrase.length)}
            </span>
            {txt.slice(i + phrase.length)}
          </>
        )}
      </div>
      {c.lines.map((s, k) => (
        <div key={k} style={{fontSize: 34 * u, color: '#bdc1c6', marginTop: 16 * u}}>
          {s}
        </div>
      ))}
    </div>
  );
};

const RANK_FONT = "'League Gothic', 'Bebas Neue', sans-serif";
const INK = '#0b0002';

/** One card of a red ranking (redrank.py): crimson gradient, black condensed caps partly behind a black cut-out
 * that jumps between silhouette and dark red lit face on the beat. params: layout group | title | name | number |
 * side, beats on the card, lit ("0101" per beat), imgH (the portrait's height at 1080 wide, anchored to the
 * bottom of the frame). The caps sit on the head: their bottom quarter is behind the hair. */
const Rank: React.FC<KindProps> = ({c, t, d, u, W, H}) => {
  const layout = str(c.params, 'layout', 'name');
  const b = rankBeat(t, d, num(c.params, 'beats', 1), str(c.params, 'lit', '1'));
  const rows = c.text.split('\n');
  const ink = c.color || INK;
  const caps = (px: number, extra?: React.CSSProperties): React.CSSProperties => ({
    fontFamily: RANK_FONT,
    fontWeight: 400,
    fontSize: px,
    lineHeight: 0.86,
    color: ink,
    whiteSpace: 'nowrap',
    textAlign: 'center',
    ...extra,
  });
  const fit = (maxW: number, lo: number, hi: number) =>
    fitPx(rows.map((s) => measure100(s, RANK_FONT, 400)), maxW * u, lo * u, hi * u);
  const small = (s: string, px: number, extra?: React.CSSProperties) => (
    <div style={{fontFamily: SANS, fontWeight: 700, fontSize: px * u, color: ink, letterSpacing: '-0.01em', textAlign: 'center', lineHeight: 1.25, ...extra}}>
      {s}
    </div>
  );
  const gradient = (
    <AbsoluteFill style={{background: 'linear-gradient(168deg, #dc0040 0%, #db001f 45%, #d2000c 100%)'}} />
  );
  if (layout === 'title' || layout === 'number') {
    const px = layout === 'title' ? fit(900, 200, 430) : fit(920, 220, 520);
    return (
      <AbsoluteFill>
        {gradient}
        <AbsoluteFill style={{justifyContent: 'center', alignItems: 'center', transform: `scale(${(b.big ? 1 : 0.74) * b.push})`}}>
          {rows.map((s, i) => (
            <div key={i} style={caps(px)}>
              {s}
            </div>
          ))}
          {c.sub ? small(c.sub, 54, {marginTop: 30 * u, maxWidth: 940 * u}) : null}
        </AbsoluteFill>
      </AbsoluteFill>
    );
  }
  // portrait layouts: the cut-out stands on the bottom edge
  const imgW = (layout === 'group' ? 1080 : 1240) * u;
  const imgH = num(c.params, 'imgH', 1200) * u;
  const zoom = (b.big ? 1.09 : 1) * b.push;
  const top = Math.max(H - imgH, (layout === 'side' ? 0.42 : 0.36) * H); // a tall cut-out runs off the bottom
  const px = layout === 'side' ? fit(900, 200, 400) : layout === 'group' ? Math.min(fit(980, 160, 480), (top - 190 * u) / (rows.length * 0.86 - 0.15)) : fit(1000, 220, 560);
  const block = rows.length * px * 0.86;
  const behind = layout === 'side' ? -0.2 : 0.15; // share of the last line hidden by the head
  const textTop = Math.max((c.sub || c.note ? 250 : 170) * u, top - block + behind * px);
  return (
    <AbsoluteFill>
      {gradient}
      {layout === 'name' ? (
        <div style={{position: 'absolute', left: 0, right: 0, top: textTop - 138 * u, display: 'flex', justifyContent: 'center', alignItems: 'center', gap: 22 * u}}>
          {c.note ? <span style={caps(140 * u)}>{c.note}</span> : null}
          {c.sub ? small(c.sub, 54) : null}
        </div>
      ) : null}
      <div style={{position: 'absolute', left: 0, right: 0, top: textTop, display: 'flex', flexDirection: 'column', alignItems: 'center'}}>
        {rows.map((s, i) => (
          <div key={i} style={caps(px)}>
            {s}
          </div>
        ))}
      </div>
      {layout === 'side' && c.sub ? (
        <div style={{position: 'absolute', left: 0, right: 0, top: textTop - 78 * u}}>{small(c.sub, 46)}</div>
      ) : null}
      {c.src ? (
        <Img
          src={staticFile(c.src)}
          style={{
            position: 'absolute',
            width: imgW,
            height: imgH,
            left: (W - imgW) / 2,
            top,
            transform: `scale(${zoom})`,
            transformOrigin: `50% ${H - top}px`,
            filter: b.lit ? undefined : 'brightness(0.05)',
          }}
        />
      ) : null}
    </AbsoluteFill>
  );
};

const KINDS: Record<string, React.FC<KindProps>> = {
  definition: Definition,
  toggle: Toggle,
  branch: Branch,
  highlight: Highlight,
  strike: Strike,
  stack: Stack,
  chat: Chat,
  pin: Pin,
  statement: Statement,
  image: ImageCard,
  dictionary: Dictionary,
  symbol: Symbol,
  evidence: Evidence,
  rank: Rank,
};

/** Kinds that draw their own full-frame SVG (positioning is theirs, not the centred block's). */
const FULL_FRAME = new Set(['branch', 'pin', 'rank']);

export const CardLayer: React.FC<{c: Card; frame: number; W: number; H: number}> = ({c, frame, W, H}) => {
  const t = frame - c.fromFrame;
  const d = c.durationFrames;
  if (t < 0 || t >= d) return null;
  const u = Math.min(W, (H * 9) / 16) / 1080;
  if (c.kind === 'flash') {
    return <AbsoluteFill style={{backgroundColor: c.color || '#d0000f', opacity: flashOpacity(t, d, num(c.params, 'hold', 2), num(c.params, 'tail', 0.45), num(c.params, 'rise', 0))}} />;
  }
  const Kind = KINDS[c.kind];
  if (!Kind) return null;
  const enter = (c.enter || DEFAULT_ENTER[c.kind] || 'blur') as CardEnter;
  const exit = (c.exit || DEFAULT_EXIT[c.kind] || 'zoom') as CardExit;
  const m = cardMotion(enter, exit, t, d, num(c.params, 'drift', 0.05));
  const bg = bgColor(c.bg);
  // a red flash on the card's first frames (homa: "Winner." lands on a red frame, then black)
  const redFrames = num(c.params, 'flash_frames', 0);
  const flashBg = redFrames > 0 && t < redFrames ? str(c.params, 'flash_color', '#b3000c') : undefined;
  const scale = m.scale * (c.scale || 1);
  const x = (c.x || 0.5) * W;
  const y = (c.y || 0.5) * H;
  const body = <Kind c={c} t={t} d={d} u={u} W={W} H={H} />;
  return (
    <AbsoluteFill style={{backgroundColor: flashBg ?? bg, mixBlendMode: (c.blend || undefined) as React.CSSProperties['mixBlendMode']}}>
      {c.bg === 'paper' ? <PaperGrain W={W} H={H} /> : null}
      <AbsoluteFill
        style={{
          opacity: m.opacity * (c.opacity || 1),
          filter: m.blur > 0.05 ? `blur(${(m.blur * u).toFixed(2)}px)` : undefined,
          transform: `scale(${scale.toFixed(4)})`,
          transformOrigin: `${x}px ${y}px`,
        }}
      >
        {FULL_FRAME.has(c.kind) ? (
          body
        ) : (
          <div style={{position: 'absolute', left: x, top: y, transform: 'translate(-50%, -50%)'}}>{body}</div>
        )}
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export const CardsLayer: React.FC<{plan: EditPlan; frame: number}> = ({plan, frame}) => (
  <>
    {(plan.cards ?? []).map((c, i) => (
      <CardLayer key={`card${i}`} c={c} frame={frame} W={plan.width} H={plan.height} />
    ))}
  </>
);
