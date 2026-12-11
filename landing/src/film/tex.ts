import { CanvasTexture, SRGBColorSpace, LinearFilter } from 'three';

export const C = {
  bg: '#FBFAF6', ground: '#EEF5F1', ground2: '#E6EEE9', ink: '#1F2A2E', ink2: '#55636A', line: '#DCE3DF',
  teal: '#0E8C7A', tealDeep: '#0A7466', coral: '#F26B4F', coralDeep: '#CC4326', ok: '#2E9E6A', okInk: '#1F7A52',
  beacon: '#14A098', anchor: '#E5674F', compass: '#E3A21A', harbor: '#3B82C4', white: '#FFFFFF', mint: '#D7EFE9',
};
export const FONT = "'Inter','Inter Tight',system-ui,sans-serif";
export const MONO = "'JetBrains Mono',ui-monospace,monospace";

export function rr(g: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
}

export interface Canv { c: HTMLCanvasElement; g: CanvasRenderingContext2D; tex: CanvasTexture }
export function makeCanvas(w: number, h: number): Canv {
  const c = document.createElement('canvas'); c.width = w; c.height = h;
  const g = c.getContext('2d')!;
  const tex = new CanvasTexture(c);
  tex.colorSpace = SRGBColorSpace; tex.minFilter = LinearFilter; tex.generateMipmaps = false; tex.anisotropy = 4;
  return { c, g, tex };
}

/* a small pill/label texture. lines: [text, color, sizePx, font?] */
export function labelTex(w: number, h: number, lines: [string, string, number, string?][], o: { bg?: string | null; border?: string; r?: number; align?: 'center' | 'left'; pad?: number; shadow?: boolean } = {}) {
  const k = makeCanvas(w, h); const g = k.g;
  g.clearRect(0, 0, w, h);
  if (o.bg !== null) {
    g.fillStyle = o.bg ?? C.white; rr(g, 2, 2, w - 4, h - 4, o.r ?? h * 0.22); g.fill();
    if (o.border) { g.strokeStyle = o.border; g.lineWidth = 4; g.stroke(); }
  }
  const total = lines.reduce((a, l) => a + l[2] * 1.25, 0);
  let y = (h - total) / 2;
  g.textBaseline = 'middle';
  for (const [t, col, size, font] of lines) {
    g.font = `${font ?? '700'} ${size}px ${FONT}`;
    g.fillStyle = col;
    if ((o.align ?? 'center') === 'center') { g.textAlign = 'center'; g.fillText(t, w / 2, y + size * 0.62); }
    else { g.textAlign = 'left'; g.fillText(t, o.pad ?? 24, y + size * 0.62); }
    y += size * 1.25;
  }
  k.tex.needsUpdate = true;
  return k.tex;
}
