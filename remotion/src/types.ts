// Mirror of the Python EditPlan (src/edit_engine/edl.py), serialized with camelCase keys.
// Keep these in sync; tests/fixtures/edit_plan.sample.json is checked against both sides.

export type Energy = 'low' | 'mid' | 'high';

export type Easing = 'linear' | 'easeIn' | 'easeOut' | 'easeInOut' | 'easeInExpo' | 'easeOutExpo' | 'hold';

// Value at a frame; `easing` shapes the segment that ENDS at this keyframe ('hold' = step).
export type Keyframe = {frame: number; value: number; easing: Easing};

export type TrackProp =
  | 'scale' | 'x' | 'y' | 'rotation' | 'blur' | 'rgbSplit' | 'brightness' | 'contrast' | 'saturate'
  | 'shake' | 'opacity' | 'glitch';

// target 'global' = whole graded picture, otherwise a clip id. Timeline frames.
export type Track = {target: string; prop: TrackProp; keyframes: Keyframe[]};

export type TransitionKind = 'cut' | 'whip' | 'zoomThrough' | 'glitch' | 'flash' | 'dipBlack' | 'blur' | 'match';

// Centred on the cut: previous clip extended by frames/2 (its postRoll), this one starts frames/2 early (preRoll).
export type Transition = {
  kind: TransitionKind;
  frames: number;
  direction: 'left' | 'right' | 'up' | 'down';
  intensity: number;
};

export type ClipSource = {
  path: string;
  start: number;
  duration: number;
  segmentId: string;
  subjectX: number;
  subjectY: number;
  avoidBoxes: number[][]; // logos / captions the crop steers away from (FFmpeg prep only)
  cropBottom?: number | null; // crop / fitted picture ends above this line: a scorebug band (FFmpeg prep only)
  layout: 'fill' | 'fitBlur' | 'fitBlack'; // baked into the proxy by cliprender.py
  track: number[][];
  speedKeys: Keyframe[];
  motionBlur: number;
  // A second picture composited into the proxy by cliprender.py (screen-blended logo, inset card, or a
  // difference-blended afterimage layer, replace = a pre-made silhouette-window composite).
  overlay: {path: string; start: number; segmentId: string; mode: 'screen' | 'inset' | 'difference' | 'replace'; opacity: number;
    box: number[] | null; y?: number | null} | null;
  bandBlur?: number; // fill only: centred band of this height share over a blurred copy (cliprender.py)
};

export type Clip = {
  id: string;
  src: string; // relative to the job's public dir
  fromFrame: number;
  durationFrames: number;
  zoomFrom: number;
  zoomTo: number;
  energy: Energy;
  section: string; // music section: intro | groove | build | drop | breakdown | outro
  role: string; // storyboard role (hook, hero, ...) or ''
  speed: number; // source playback speed (< 1 = slow motion, already applied to the proxy by FFmpeg prep)
  source: ClipSource;
  transitionIn: Transition;
  // Extra proxy frames before fromFrame / after the clip end (material for transitions). The proxy file
  // starts preRoll frames before fromFrame.
  preRoll: number;
  postRoll: number;
};

export type ImpactKind = 'flash' | 'shake' | 'punch';

export type Impact = {
  frame: number;
  kind: ImpactKind;
  intensity: number;
  durationFrames: number;
};

export type Word = {text: string; frame: number; emph?: boolean}; // emph: caption word lifted by meaning

// --- avant techniques (Avant.tsx / fxmath.ts; Python: src/edit_engine/avant) ---
export type FxKind =
  | 'remap' | 'panels' | 'mirror' | 'portal' | 'scan' // picture layer (inside the grade)
  | 'typeMask' | 'redact' | 'subliminal' | 'consent' | 'hud' | 'timeline'; // overlay layer

// A proxy (relative to the public dir) and the proxy frame shown on each frame of the event / step.
export type FxLayer = {src: string; frames: number[]};
export type FxCell = {x: number; y: number; w: number; h: number; layer: FxLayer; label: string};
export type FxStep = {frame: number; cells: FxCell[]};
export type FxBox = {fromFrame: number; durationFrames: number; x: number; y: number; w: number; h: number; label: string};

export type FxEvent = {
  kind: FxKind;
  fromFrame: number;
  durationFrames: number;
  layers: FxLayer[];
  steps: FxStep[];
  words: Word[];
  boxes: FxBox[];
  frames: number[];
  params: Record<string, number | string>;
};

export type TextPreset = 'title' | 'caption' | 'impact' | 'typewriter' | 'kinetic' | 'subtitle' | 'drop' | 'franz';
export type TextBlend = '' | 'difference' | 'overlay' | 'screen' | 'exclusion';
export type TextShadow = '' | 'none' | 'soft' | 'lift' | 'glow' | 'thin' | 'outline' | 'halo';
export type TextEmphasis = '' | 'bright' | 'color' | 'tier' | 'none';

export type TextOverlay = {
  text: string;
  fromFrame: number;
  durationFrames: number;
  preset: TextPreset;
  words: Word[]; // timeline frames
  position: 'center' | 'upper' | 'lower';
  fontFamily: string; // '' = look.text.fontFamily
  size: number; // px, 0 = auto fit
  color: string; // '' = look.text.color
  weight: number; // 0 = look.text.weight
  accent: string; // caption: spoken-word colour, '' = default highlight
  phrase: boolean; // caption: whole phrases at once, no word pops
  reveal: boolean; // caption: words appear as spoken (<= 3 per group), no pop, no highlight
  italic: boolean;
  // Look. Every text cuts in and out on integer frames; no animated entrance, never an outline rim.
  case?: '' | 'upper' | 'lower' | 'as_is'; // '' = look.text.uppercase (captions: as said)
  tracking?: number; // em, 0 = the preset's default
  shadow?: TextShadow; // '' = the preset's default
  opacity?: number; // 0 = opaque
  y?: number; // vertical centre (fraction of height) from the compiler's eye line; 0 = from position
  strobe?: boolean; // drop word: 2 frames on, 2 off
  box?: string; // box colour behind captions / a corner name tag
  emphasis?: TextEmphasis; // caption: how Word.emph words stand out ('' = bright)
  emphColor?: string;
  maxWords?: number; // caption: words shown at once (0 = the preset's groups; 1 = one word at a time)
  // franz: one designed caption card (src/edit_engine/captiondesign.py chooses all of these)
  x?: number; // horizontal centre, fraction of the width; 0 = centred
  width?: number; // widest the block may be, fraction of the width; 0 = the preset's
  fill?: number; // a giant word stretched tall: its cap height fills this fraction of the height
  lines?: number[]; // words per line of a stacked card; [] = one line fit to the width
  blend?: TextBlend; // CSS mix-blend-mode with the picture
  emphFont?: string; // Word.emph words in a face of their own
  emphScale?: number; // Word.emph words this much bigger; 0 = the same size
  // words behind the subject (src/edit_engine/behind.py): the word is masked by the subject's silhouette
  matte?: string; // public folder of per-frame mask PNGs f<frame>.png (alpha = where the word shows)
  behind?: string; // id of the clip whose picture transform the mask follows
};

export type CardKind =
  | 'definition'
  | 'toggle'
  | 'branch'
  | 'highlight'
  | 'strike'
  | 'stack'
  | 'chat'
  | 'pin'
  | 'statement'
  | 'image'
  | 'flash'
  | 'dictionary'
  | 'symbol'
  | 'evidence'
  | 'rank';

/** A designed motion-graphic card (Cards.tsx), above the graded picture and under the texts. */
export type Card = {
  kind: CardKind;
  fromFrame: number;
  durationFrames: number;
  text: string;
  sub: string;
  note: string;
  lines: string[];
  bg: string; // '' / 'none' = over the picture; black | paper | red | white | #hex
  color: string;
  accent: string;
  src: string; // image cards: path in the job's public dir
  path: string; // image cards: the source file prep copies to src (not read here)
  enter: '' | 'blur' | 'pop' | 'fade' | 'none';
  exit: '' | 'zoom' | 'blur' | 'fade' | 'none';
  x: number; // centre, fraction of the width (0 = 0.5)
  y: number;
  scale: number; // 0 = 1
  opacity: number; // 0 = 1
  blend: string;
  params: Record<string, number | string>;
};

export type Grade = {
  contrast: number;
  saturate: number;
  brightness: number;
  sepia: number;
  hueRotate: number;
  tint: string;
  tintOpacity: number;
  tintBlend: string;
  vignette: number;
  letterbox: number;
};

export type TextStyle = {
  show_title: boolean; // style presets use snake_case for this one key
  uppercase: boolean;
  color: string;
  letterSpacing: number;
  weight: number;
  fontFamily: string;
};

export type Look = {
  grade: Grade;
  text: TextStyle;
  flashColor: string;
  flashOpacity: number;
  flashMode?: 'color' | 'invert' | 'mixed'; // invert: flash frames show the picture as a negative (absent = color)
  shakePx: number;
  punchScale: number;
  grain: number; // film grain opacity 0..1
};

export type AudioTrack = {
  src: string;
  sourcePath: string;
  start: number;
  end: number;
  fadeOutFrames: number;
  volume: number;
  mix: unknown | null; // audio timeline, rendered to src by the Python mixer; ignored here
};

export type EditPlan = {
  version: number;
  fps: number;
  width: number;
  height: number;
  durationFrames: number;
  audio: AudioTrack;
  look: Look;
  clips: Clip[];
  impacts: Impact[];
  texts: TextOverlay[];
  tracks: Track[];
  fx?: FxEvent[];
  cards?: Card[];
  beatFrames: number[];
  meta: Record<string, unknown>;
};
