// Deterministic font loading. The .ttf files live in remotion/public/fonts but are imported through the
// bundler (not staticFile) because real renders point --public-dir at the job folder.
import antonUrl from '../public/fonts/Anton.ttf';
import bebasUrl from '../public/fonts/BebasNeue.ttf';
import cormorantUrl from '../public/fonts/CormorantGaramond.ttf';
import interUrl from '../public/fonts/Inter.ttf';
import interItalicUrl from '../public/fonts/Inter-Italic.ttf';
import interTightUrl from '../public/fonts/InterTight.ttf';
import leagueGothicUrl from '../public/fonts/LeagueGothic.ttf';
import montserratUrl from '../public/fonts/Montserrat.ttf';
import montserratItalicUrl from '../public/fonts/Montserrat-Italic.ttf';
import oswaldUrl from '../public/fonts/Oswald.ttf';
import playfairUrl from '../public/fonts/PlayfairDisplay.ttf';
import playfairItalicUrl from '../public/fonts/PlayfairDisplay-Italic.ttf';
import poppinsBoldUrl from '../public/fonts/Poppins-Bold.ttf';
import poppinsExtraBoldUrl from '../public/fonts/Poppins-ExtraBold.ttf';
import poppinsMediumUrl from '../public/fonts/Poppins-Medium.ttf';
import tinosUrl from '../public/fonts/Tinos.ttf';
import tinosBoldUrl from '../public/fonts/Tinos-Bold.ttf';
import tinosItalicUrl from '../public/fonts/Tinos-Italic.ttf';
import {emPerChar} from './fontmap';
import {estimateWidth100} from './text';

type Face = {family: string; url: string; weight: string; style?: 'normal' | 'italic'};

// Variable fonts declare their whole weight range; single-weight files declare '100 900' (Anton, Bebas,
// League Gothic) so the browser never synthesises a fake bold, or their own weight when a family has several
// static files (Tinos, Poppins). Italic files are registered as style 'italic', so `italic` never slants a
// roman face (a faux italic reads as cheap next to the references' real italic cuts).
const FACES: Face[] = [
  {family: 'Inter', url: interUrl, weight: '100 900'},
  {family: 'Inter', url: interItalicUrl, weight: '100 900', style: 'italic'},
  {family: 'Inter Tight', url: interTightUrl, weight: '100 900'},
  {family: 'Montserrat', url: montserratUrl, weight: '100 900'},
  {family: 'Montserrat', url: montserratItalicUrl, weight: '100 900', style: 'italic'},
  {family: 'Anton', url: antonUrl, weight: '100 900'},
  {family: 'Bebas Neue', url: bebasUrl, weight: '100 900'},
  {family: 'League Gothic', url: leagueGothicUrl, weight: '100 900'},
  {family: 'Oswald', url: oswaldUrl, weight: '100 900'},
  {family: 'Cormorant Garamond', url: cormorantUrl, weight: '100 900'},
  {family: 'Playfair Display', url: playfairUrl, weight: '100 900'},
  {family: 'Playfair Display', url: playfairItalicUrl, weight: '100 900', style: 'italic'},
  {family: 'Tinos', url: tinosUrl, weight: '100 599'},
  {family: 'Tinos', url: tinosBoldUrl, weight: '600 900'},
  {family: 'Tinos', url: tinosItalicUrl, weight: '100 900', style: 'italic'},
  {family: 'Poppins', url: poppinsMediumUrl, weight: '100 599'},
  {family: 'Poppins', url: poppinsBoldUrl, weight: '600 749'},
  {family: 'Poppins', url: poppinsExtraBoldUrl, weight: '750 900'},
];

let loading: Promise<void> | null = null;

/** Load every bundled font face once per page. */
export function loadFonts(): Promise<void> {
  if (!loading) {
    loading = Promise.all(
      FACES.map(async ({family, url, weight, style}) => {
        const face = new FontFace(family, `url(${url}) format('truetype')`, {weight, style: style ?? 'normal'});
        await face.load();
        (document.fonts as unknown as {add(f: FontFace): void}).add(face);
      }),
    ).then(() => undefined);
  }
  return loading;
}

let ctx: CanvasRenderingContext2D | null | undefined;

/** Advance width (px) of `text` at 100px in `cssFamily` (a resolved font-family string). */
export function measure100(text: string, cssFamily: string, weight: number, letterSpacingEm = 0, italic = false): number {
  if (ctx === undefined) {
    ctx = typeof document !== 'undefined' ? document.createElement('canvas').getContext('2d') : null;
  }
  if (!ctx) return estimateWidth100(text, letterSpacingEm, emPerChar(cssFamily));
  ctx.font = `${italic ? 'italic ' : ''}${weight} 100px ${cssFamily}`;
  return ctx.measureText(text).width + text.length * letterSpacingEm * 100;
}
