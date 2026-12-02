// One SVG filter per layer for blur (directional or not), slice glitch and RGB split, so effects never
// duplicate video layers. Only the primitives that are active are emitted; with nothing active, no filter.
import React from 'react';

export type FxParams = {
  blurX: number; // px (stdDeviation)
  blurY: number;
  rgbSplit: number; // px offset of red (+) and blue (-) channels
  rgbAngle: number; // radians; 0 = horizontal split
  glitch: number; // 0..1 slice displacement strength
  seed: number; // per-frame seed for the glitch slices
};

const EPS = 0.05;

export const fxActive = (p: FxParams) =>
  p.blurX > EPS || p.blurY > EPS || Math.abs(p.rgbSplit) > EPS || p.glitch > 0.005;

/** `filter` CSS value referencing the layer's SVG filter, or '' when nothing is active. */
export const fxUrl = (id: string, p: FxParams) => (fxActive(p) ? `url(#${id})` : '');

const r2 = (x: number) => Math.round(x * 100) / 100;

export const FxFilter: React.FC<{id: string; p: FxParams}> = ({id, p}) => {
  if (!fxActive(p)) return null;
  const prims: React.ReactNode[] = [];
  let last = 'SourceGraphic';
  if (p.glitch > 0.005) {
    // Horizontal bands: turbulence with zero x-frequency, quantised into slices; most slices stay put.
    prims.push(
      <feTurbulence key="gt" type="fractalNoise" baseFrequency="0 0.012" numOctaves={1} seed={p.seed} result="gn" />,
      <feComponentTransfer key="gq" in="gn" result="gs">
        <feFuncR type="discrete" tableValues="0.5 0.5 0.15 0.5 0.85 0.5 0.3 0.5 0.5 0.95 0.5 0.05 0.5" />
      </feComponentTransfer>,
      // R = slice offset, G = 0.5 (no vertical displacement), A = 1
      <feColorMatrix
        key="gm"
        in="gs"
        type="matrix"
        values="1 0 0 0 0  0 0 0 0 0.5  0 0 0 0 0  0 0 0 0 1"
        result="gmap"
      />,
      <feDisplacementMap
        key="gd"
        in={last}
        in2="gmap"
        scale={r2(260 * p.glitch)}
        xChannelSelector="R"
        yChannelSelector="G"
        result="gl"
      />,
    );
    last = 'gl';
  }
  if (p.blurX > EPS || p.blurY > EPS) {
    prims.push(
      <feGaussianBlur key="bl" in={last} stdDeviation={`${r2(p.blurX)} ${r2(p.blurY)}`} edgeMode="duplicate" result="bl" />,
    );
    last = 'bl';
  }
  if (Math.abs(p.rgbSplit) > EPS) {
    const dx = r2(p.rgbSplit * Math.cos(p.rgbAngle));
    const dy = r2(p.rgbSplit * Math.sin(p.rgbAngle));
    prims.push(
      <feColorMatrix key="cr" in={last} type="matrix" values="1 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 1 0" result="r0" />,
      <feOffset key="or" in="r0" dx={dx} dy={dy} result="r1" />,
      <feColorMatrix key="cg" in={last} type="matrix" values="0 0 0 0 0  0 1 0 0 0  0 0 0 0 0  0 0 0 1 0" result="g0" />,
      <feColorMatrix key="cb" in={last} type="matrix" values="0 0 0 0 0  0 0 0 0 0  0 0 1 0 0  0 0 0 1 0" result="b0" />,
      <feOffset key="ob" in="b0" dx={-dx} dy={-dy} result="b1" />,
      <feBlend key="m1" in="r1" in2="g0" mode="screen" result="rg" />,
      <feBlend key="m2" in="rg" in2="b1" mode="screen" result="rgb" />,
    );
    last = 'rgb';
  }
  return (
    <svg width={0} height={0} style={{position: 'absolute'}} aria-hidden>
      <defs>
        <filter id={id} x="-5%" y="-5%" width="110%" height="110%" colorInterpolationFilters="sRGB">
          {prims}
        </filter>
      </defs>
    </svg>
  );
};

export const NO_FX: FxParams = {blurX: 0, blurY: 0, rgbSplit: 0, rgbAngle: 0, glitch: 0, seed: 0};
