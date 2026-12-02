// Bundled OFL fonts (remotion/public/fonts) and how plan font names map onto them. Pure; see fonts.ts for loading.

export type BundledFont = {family: string; file: string; emPerChar: number};

// emPerChar: rough average advance of an uppercase heavy glyph, used only when the browser can't measure.
export const BUNDLED: readonly BundledFont[] = [
  {family: 'Inter', file: 'Inter.ttf', emPerChar: 0.7},
  {family: 'Inter Tight', file: 'InterTight.ttf', emPerChar: 0.64},
  {family: 'Montserrat', file: 'Montserrat.ttf', emPerChar: 0.78},
  {family: 'Anton', file: 'Anton.ttf', emPerChar: 0.5},
  {family: 'Bebas Neue', file: 'BebasNeue.ttf', emPerChar: 0.42},
  {family: 'Oswald', file: 'Oswald.ttf', emPerChar: 0.5},
  {family: 'Cormorant Garamond', file: 'CormorantGaramond.ttf', emPerChar: 0.6},
  {family: 'Playfair Display', file: 'PlayfairDisplay.ttf', emPerChar: 0.68},
  {family: 'Tinos', file: 'Tinos.ttf', emPerChar: 0.68},
  {family: 'Poppins', file: 'Poppins-Bold.ttf', emPerChar: 0.74},
  {family: 'League Gothic', file: 'LeagueGothic.ttf', emPerChar: 0.36},
];

const norm = (s: string) => s.trim().replace(/^["']|["']$/g, '').toLowerCase().replace(/[\s_-]+/g, '');

// Common names (incl. system fonts that differ between machines) -> bundled family.
const ALIASES: Record<string, string> = {
  inter: 'Inter',
  intertight: 'Inter Tight',
  montserrat: 'Montserrat',
  anton: 'Anton',
  bebasneue: 'Bebas Neue',
  bebas: 'Bebas Neue',
  oswald: 'Oswald',
  cormorantgaramond: 'Cormorant Garamond',
  cormorant: 'Cormorant Garamond',
  playfairdisplay: 'Playfair Display',
  playfair: 'Playfair Display',
  tinos: 'Tinos',
  poppins: 'Poppins',
  leaguegothic: 'League Gothic',
  helveticaneue: 'Inter',
  helvetica: 'Inter',
  arial: 'Inter',
  sansserif: 'Inter',
  systemui: 'Inter',
  sfprodisplay: 'Inter',
  roboto: 'Inter',
  impact: 'Anton',
  serif: 'Tinos', // Times: the stamp / year-card serif of the references (Cormorant reads as an invitation)
  georgia: 'Tinos',
  times: 'Tinos',
  timesnewroman: 'Tinos',
  garamond: 'Cormorant Garamond',
  didot: 'Playfair Display',
};

/** The bundled family a CSS font-family list resolves to (first name that maps), default Inter. */
export function bundledFamily(fontFamily: string | undefined): string {
  for (const part of (fontFamily ?? '').split(',')) {
    const hit = ALIASES[norm(part)];
    if (hit) return hit;
  }
  return 'Inter';
}

/** CSS font-family for a plan font name: the bundled family first, so renders never depend on system fonts. */
export function resolveFontFamily(fontFamily: string | undefined): string {
  const fam = bundledFamily(fontFamily);
  const fallback = ['Cormorant Garamond', 'Playfair Display', 'Tinos'].includes(fam) ? 'serif' : 'sans-serif';
  return `"${fam}", ${fallback}`;
}

export function emPerChar(fontFamily: string | undefined): number {
  const fam = bundledFamily(fontFamily);
  return BUNDLED.find((f) => f.family === fam)?.emPerChar ?? 0.65;
}
