/** Words behind the subject (src/edit_engine/behind.py): pure transform math for masking a word with the
 * subject's silhouette. The mask is in the clip's proxy space, so it is drawn inside the same transforms the clip
 * is (the picture's punch / shake / track, then the clip's zoom / track / transition), and the word inside the
 * mask gets the exact inverse, so it stays where it was designed while the silhouette moves with the picture. */

export type Op = {kind: 'translate'; x: number; y: number} | {kind: 'rotate'; deg: number} | {kind: 'scale'; s: number};

/** CSS transform list for `ops` (applied left to right, about the element's centre). */
export function cssOps(ops: Op[]): string {
  return ops
    .map((o) =>
      o.kind === 'translate'
        ? `translate(${o.x.toFixed(3)}px, ${o.y.toFixed(3)}px)`
        : o.kind === 'rotate'
          ? `rotate(${o.deg.toFixed(4)}deg)`
          : `scale(${o.s.toFixed(6)})`,
    )
    .join(' ');
}

/** The ops that undo `ops`: reversed, each inverted. A child with inverseOps(P) inside a parent with P is drawn
 * exactly as if neither were there (same size boxes, same centre). */
export function inverseOps(ops: Op[]): Op[] {
  return ops
    .slice()
    .reverse()
    .map((o): Op =>
      o.kind === 'translate'
        ? {kind: 'translate', x: -o.x, y: -o.y}
        : o.kind === 'rotate'
          ? {kind: 'rotate', deg: -o.deg}
          : {kind: 'scale', s: o.s === 0 ? 1 : 1 / o.s},
    );
}

/** A point (relative to the element's centre) through `ops` as CSS applies them: the matrix product
 * M = op1 · op2 · ... applied to the point, i.e. the last op first. */
export function applyOps(ops: Op[], p: {x: number; y: number}): {x: number; y: number} {
  let {x, y} = p;
  for (let i = ops.length - 1; i >= 0; i--) {
    const o = ops[i];
    if (o.kind === 'translate') {
      x += o.x;
      y += o.y;
    } else if (o.kind === 'scale') {
      x *= o.s;
      y *= o.s;
    } else {
      const r = (o.deg * Math.PI) / 180;
      const c = Math.cos(r);
      const s = Math.sin(r);
      [x, y] = [x * c - y * s, x * s + y * c];
    }
  }
  return {x, y};
}

/** The mask PNG of timeline `frame` in a behind word's folder (behind.py writes f<frame:05d>.png). */
export function matteFile(dir: string, frame: number): string {
  return `${dir.replace(/\/+$/, '')}/f${String(Math.max(0, Math.round(frame))).padStart(5, '0')}.png`;
}
