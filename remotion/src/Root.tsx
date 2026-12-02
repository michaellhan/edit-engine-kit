import React from 'react';
import {Composition} from 'remotion';
import {Edit} from './Edit';
import showcase from './showcase/showcase.json';
import type {EditPlan} from './types';

// Placeholder props so `npm run studio` opens; real renders pass a full EditPlan via --props.
const defaultPlan: EditPlan = {
  version: 3,
  fps: 30,
  width: 1080,
  height: 1920,
  durationFrames: 60,
  audio: {src: 'audio.wav', sourcePath: '', start: 0, end: 2, fadeOutFrames: 8, volume: 0, mix: null},
  look: {
    grade: {
      contrast: 1,
      saturate: 1,
      brightness: 1,
      sepia: 0,
      hueRotate: 0,
      tint: '#000000',
      tintOpacity: 0,
      tintBlend: 'soft-light',
      vignette: 0.5,
      letterbox: 0,
    },
    text: {
      show_title: true,
      uppercase: true,
      color: '#ffffff',
      letterSpacing: 0.3,
      weight: 800,
      fontFamily: 'Helvetica Neue, Arial, sans-serif',
    },
    flashColor: '#ffffff',
    flashOpacity: 0.8,
    shakePx: 14,
    punchScale: 1.15,
    grain: 0,
  },
  clips: [],
  impacts: [],
  texts: [
    {
      text: 'edit-engine',
      fromFrame: 0,
      durationFrames: 60,
      preset: 'title',
      words: [],
      position: 'center',
      fontFamily: '',
      size: 0,
      color: '',
      weight: 0,
      accent: '',
      phrase: false,
      reveal: false,
      italic: false,
    },
  ],
  tracks: [],
  beatFrames: [],
  meta: {},
};

const metadata = ({props}: {props: Record<string, unknown>}) => {
  const p = props as unknown as EditPlan;
  return {durationInFrames: p.durationFrames, fps: p.fps, width: p.width, height: p.height};
};

// Showcase: every transition, text preset, several tracks and grain over generated test proxies.
// Generate the proxies with `bash src/showcase/make-proxies.sh` (writes public/showcase/), then
// `heavy npx remotion render src/index.ts Showcase out/showcase.mp4 --scale 0.5 --concurrency 4`.
const showcasePlan = showcase as unknown as EditPlan;

export const RemotionRoot: React.FC = () => (
  <>
  <Composition
    id="Edit"
    component={Edit as unknown as React.FC<Record<string, unknown>>}
    defaultProps={defaultPlan as unknown as Record<string, unknown>}
    durationInFrames={defaultPlan.durationFrames}
    fps={defaultPlan.fps}
    width={defaultPlan.width}
    height={defaultPlan.height}
    calculateMetadata={metadata}
  />
  <Composition
    id="Showcase"
    component={Edit as unknown as React.FC<Record<string, unknown>>}
    defaultProps={showcasePlan as unknown as Record<string, unknown>}
    durationInFrames={showcasePlan.durationFrames}
    fps={showcasePlan.fps}
    width={showcasePlan.width}
    height={showcasePlan.height}
    calculateMetadata={metadata}
  />
  </>
);
