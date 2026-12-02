import React, {useEffect, useMemo, useState} from 'react';
import {
  AbsoluteFill,
  Audio,
  cancelRender,
  continueRender,
  delayRender,
  OffthreadVideo,
  Sequence,
  staticFile,
  useCurrentFrame,
} from 'remotion';
import {OverlayFx, PictureFx} from './Avant';
import {CardsLayer} from './Cards';
import type {Op} from './behind';
import {clipZoom, cssFilter, flashLook, impactState} from './effects';
import {loadFonts} from './fonts';
import {FxFilter, type FxParams, fxUrl} from './FxFilter';
import {TextLayer, type MaskOps} from './Texts';
import {clamp01, coverScale, shakeOffset, trackState, tracksByTarget, type TrackState} from './tracks';
import {
  cutWindows,
  layerRange,
  NEUTRAL_GLOBAL,
  NEUTRAL_LAYER,
  transitionAt,
  transitionLook,
  type LayerFx,
} from './transitions';
import type {Clip, EditPlan} from './types';

/** Fonts are loaded once; the first frame waits for them (delayRender) so every frame uses the real faces. */
function useFontsReady(): boolean {
  const [handle] = useState(() => delayRender('Loading fonts'));
  const [ready, setReady] = useState(false);
  useEffect(() => {
    let alive = true;
    loadFonts()
      .then(() => alive && setReady(true))
      .catch((err) => cancelRender(err));
    return () => {
      alive = false;
    };
  }, []);
  useEffect(() => {
    if (ready) continueRender(handle);
  }, [ready, handle]);
  return ready;
}

/** CSS brightness/contrast/saturate from tracks ('' when neutral). */
function bcsFilter(s: TrackState, extraBrightness = 1): string {
  const parts: string[] = [];
  const b = s.brightness * extraBrightness;
  if (Math.abs(b - 1) > 1e-4) parts.push(`brightness(${b.toFixed(4)})`);
  if (Math.abs(s.contrast - 1) > 1e-4) parts.push(`contrast(${s.contrast.toFixed(4)})`);
  if (Math.abs(s.saturate - 1) > 1e-4) parts.push(`saturate(${s.saturate.toFixed(4)})`);
  return parts.join(' ');
}

const safeId = (s: string) => s.replace(/[^A-Za-z0-9_-]/g, '_');
const px2 = (v: number) => Number(v.toFixed(2)); // translations are drawn at 0.01 px

/** The clip's own transform (zoom, track, shake, transition layer). ClipLayer draws the clip with it, and a word
 * behind the subject draws its mask inside it, so the silhouette stays on the subject. */
function clipOps(clip: Clip, frame: number, lf: LayerFx, ts: TrackState, W: number, H: number): Op[] {
  const sh = shakeOffset(ts.shake, frame, clip.id);
  const tx = ts.x + sh.x;
  const ty = ts.y + sh.y;
  const cover = coverScale(W, H, tx, ty, ts.rotation);
  return [
    {kind: 'translate', x: px2(lf.x + tx), y: px2(lf.y + ty)},
    {kind: 'rotate', deg: ts.rotation},
    {kind: 'scale', s: clipZoom(clip, frame) * ts.scale * cover * lf.scale},
  ];
}

/** CSS for clip ops, written the way the picture always was (no zero translate / rotate). */
function clipCss(ops: Op[]): string {
  return ops
    .map((o) =>
      o.kind === 'translate'
        ? o.x || o.y
          ? `translate(${o.x.toFixed(2)}px, ${o.y.toFixed(2)}px)`
          : ''
        : o.kind === 'rotate'
          ? o.deg
            ? `rotate(${o.deg}deg)`
            : ''
          : `scale(${o.s})`,
    )
    .filter(Boolean)
    .join(' ');
}

const ClipLayer: React.FC<{
  clip: Clip;
  index: number;
  start: number;
  frame: number;
  lf: LayerFx;
  ts: TrackState;
  W: number;
  H: number;
}> = ({clip, index, start, frame, lf, ts, W, H}) => {
  const id = `fx-c${index}-${safeId(clip.id)}`;
  const p: FxParams = {
    blurX: ts.blur,
    blurY: ts.blur,
    rgbSplit: ts.rgbSplit + 12 * ts.glitch,
    rgbAngle: 0,
    glitch: clamp01(ts.glitch),
    seed: frame,
  };
  const filter = [bcsFilter(ts), fxUrl(id, p)].filter(Boolean).join(' ');
  // The proxy starts preRoll frames before fromFrame; this Sequence starts at `start`.
  const trim = (clip.preRoll ?? 0) - (clip.fromFrame - start);
  return (
    <AbsoluteFill
      style={{
        transform: clipCss(clipOps(clip, frame, lf, ts, W, H)),
        opacity: lf.opacity * ts.opacity,
        filter: filter || undefined,
      }}
    >
      <FxFilter id={id} p={p} />
      <OffthreadVideo
        src={staticFile(clip.src)}
        muted
        trimBefore={trim > 0 ? trim : undefined}
        style={{width: '100%', height: '100%', objectFit: 'cover'}}
      />
    </AbsoluteFill>
  );
};

/** Deterministic film grain: turbulence re-seeded every frame, monochrome, overlay-blended. */
const Grain: React.FC<{amount: number; frame: number; W: number; H: number}> = ({amount, frame, W, H}) => (
  <AbsoluteFill style={{opacity: Math.min(1, amount), mixBlendMode: 'overlay', pointerEvents: 'none'}}>
    <svg width={W} height={H} viewBox={`0 0 ${W} ${H}`} style={{position: 'absolute', inset: 0}} aria-hidden>
      <filter id="fx-grain" x="0" y="0" width="100%" height="100%" colorInterpolationFilters="sRGB">
        <feTurbulence type="fractalNoise" baseFrequency="0.72" numOctaves={2} seed={frame % 9973} stitchTiles="stitch" />
        <feColorMatrix type="saturate" values="0" />
        <feComponentTransfer>
          <feFuncR type="linear" slope="2.4" intercept="-0.7" />
          <feFuncG type="linear" slope="2.4" intercept="-0.7" />
          <feFuncB type="linear" slope="2.4" intercept="-0.7" />
          <feFuncA type="linear" slope="0" intercept="1" />
        </feComponentTransfer>
      </filter>
      <rect width={W} height={H} filter="url(#fx-grain)" />
    </svg>
  </AbsoluteFill>
);

export const Edit: React.FC<EditPlan> = (plan) => {
  const frame = useCurrentFrame();
  const fontsReady = useFontsReady();
  const {grade} = plan.look;
  const W = plan.width;
  const H = plan.height;
  const clips = plan.clips;
  const windows = useMemo(() => cutWindows(clips), [clips]);
  const byTarget = useMemo(() => tracksByTarget(plan.tracks), [plan.tracks]);

  const fx = impactState(plan.impacts, frame, plan.look);
  const active = transitionAt(windows, frame);
  const tl = active ? transitionLook(active.w, active.p, frame, W, H, plan.look.flashColor) : null;
  const g = tl?.global ?? NEUTRAL_GLOBAL;
  const gs = trackState(byTarget.get('global'), frame);
  const gShake = shakeOffset(gs.shake, frame, 'global');

  const gp: FxParams = {
    blurX: gs.blur + g.blurX,
    blurY: gs.blur + g.blurY,
    rgbSplit: gs.rgbSplit + 12 * gs.glitch + g.rgbSplit,
    rgbAngle: 0,
    glitch: clamp01(gs.glitch + g.glitch),
    seed: frame,
  };
  // Constant overscan so impact shake never reveals the frame edge; tracks add exactly what their offsets /
  // rotation need; channel offsets and jitter add a little more.
  const overscan = 1 + (2.2 * plan.look.shakePx) / W;
  const tx = gs.x + gShake.x;
  const ty = gs.y + gShake.y;
  const cover = coverScale(W, H, tx + g.jitterX, ty + g.jitterY, gs.rotation);
  const fxPad = 1 + (2 * (Math.abs(gp.rgbSplit) + 0.25 * 117 * gp.glitch)) / W;
  const scale = fx.punch * overscan * gs.scale * cover * g.scale * fxPad;
  const fl = flashLook(plan.look, fx.flash);
  const pictureFilter = [cssFilter(grade), bcsFilter(gs, g.brightness), fxUrl('fx-global', gp), fl.invert ? 'invert(1)' : '']
    .filter(Boolean)
    .join(' ');
  const pictureOps: Op[] = [
    {kind: 'translate', x: px2(fx.shakeX + tx + g.jitterX), y: px2(fx.shakeY + ty + g.jitterY)},
    {kind: 'rotate', deg: gs.rotation},
    {kind: 'scale', s: scale},
  ];
  const layerFx = (i: number): LayerFx =>
    active && tl && i === active.w.index ? tl.in : active && tl && i === active.w.index - 1 ? tl.out : NEUTRAL_LAYER;
  /** A word behind the subject: the transforms its clip is drawn with right now (null when that clip is off screen,
   * then the word shows in front). */
  const maskFor = (clipId: string | undefined): MaskOps | null => {
    if (!clipId) return null;
    const i = clips.findIndex((c) => c.id === clipId);
    if (i < 0) return null;
    const [start, end] = layerRange(clips, windows, i);
    if (frame < start || frame >= end) return null;
    return {outer: pictureOps, inner: clipOps(clips[i], frame, layerFx(i), trackState(byTarget.get(clips[i].id), frame), W, H)};
  };
  const barH = Math.round(grade.letterbox * H);
  const grain = plan.look.grain ?? 0;

  return (
    <AbsoluteFill style={{backgroundColor: 'black', overflow: 'hidden'}}>
      <FxFilter id="fx-global" p={gp} />
      {/* Graded, shaken, punched, keyframed picture */}
      <AbsoluteFill
        style={{
          filter: pictureFilter,
          opacity: gs.opacity,
          transform:
            `translate(${(fx.shakeX + tx + g.jitterX).toFixed(2)}px, ${(fx.shakeY + ty + g.jitterY).toFixed(2)}px)` +
            (gs.rotation ? ` rotate(${gs.rotation}deg)` : '') +
            ` scale(${scale})`,
        }}
      >
        {clips.map((clip, i) => {
          const [start, end] = layerRange(clips, windows, i);
          if (end <= start) return null;
          const lf = layerFx(i);
          return (
            <Sequence key={clip.id} from={start} durationInFrames={end - start} layout="none">
              <ClipLayer
                clip={clip}
                index={i}
                start={start}
                frame={frame}
                lf={lf}
                ts={trackState(byTarget.get(clip.id), frame)}
                W={W}
                H={H}
              />
            </Sequence>
          );
        })}
        {/* Avant picture techniques (remap, panels, mirror, portal, scan) draw over the clips, inside the grade */}
        <PictureFx plan={plan} frame={frame} />
      </AbsoluteFill>

      {/* Colour tint + vignette */}
      {grade.tintOpacity > 0 ? (
        <AbsoluteFill
          style={{
            backgroundColor: grade.tint,
            opacity: grade.tintOpacity,
            mixBlendMode: grade.tintBlend as React.CSSProperties['mixBlendMode'],
          }}
        />
      ) : null}
      {grade.vignette > 0 ? (
        <AbsoluteFill
          style={{
            background: `radial-gradient(ellipse at center, rgba(0,0,0,0) 40%, rgba(0,0,0,${grade.vignette}) 100%)`,
          }}
        />
      ) : null}

      {/* Transition overlays (flash / dip to black) sit under the text */}
      {tl?.overlay && tl.overlay.opacity > 0 ? (
        <AbsoluteFill style={{backgroundColor: tl.overlay.color, opacity: tl.overlay.opacity}} />
      ) : null}

      {/* Avant overlays (type masks, redaction, consent, HUD) sit under the texts; subliminal inserts above */}
      {fontsReady ? <OverlayFx plan={plan} frame={frame} /> : null}

      {/* Designed cards (definitions, toggles, sketches...) sit over the picture, under the texts */}
      {fontsReady ? <CardsLayer plan={plan} frame={frame} /> : null}

      {fontsReady
        ? (plan.texts ?? []).map((t, i) => (
            <TextLayer key={`t${i}`} t={t} plan={plan} frame={frame} mask={t.matte ? maskFor(t.behind) : null} />
          ))
        : null}
      {fontsReady ? <OverlayFx plan={plan} frame={frame} top /> : null}

      {fl.overlay > 0 ? <AbsoluteFill style={{backgroundColor: plan.look.flashColor, opacity: fl.overlay}} /> : null}

      {barH > 0 ? (
        <>
          <div style={{position: 'absolute', top: 0, left: 0, right: 0, height: barH, background: 'black'}} />
          <div style={{position: 'absolute', bottom: 0, left: 0, right: 0, height: barH, background: 'black'}} />
        </>
      ) : null}

      {grain > 0 ? <Grain amount={grain} frame={frame} W={W} H={H} /> : null}

      {/* Fade-out is baked into audio.wav by the FFmpeg prep step. */}
      <Audio src={staticFile(plan.audio.src)} volume={plan.audio.volume} />
    </AbsoluteFill>
  );
};
