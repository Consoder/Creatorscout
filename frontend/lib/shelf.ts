import type { Work } from "./types";

export type Book = { key: string | number; title: string; caption: string; tall: number; thick: number; href?: string; fictional?: boolean; cloth?: React.CSSProperties };
export type Placed = Book & { x: number; w: number; h: number };
export const DEPTH = { x: 20, y: 11 };
/** Room a book needs to rise without leaving the drawing. */
export const LIFT = 38;

/** Stands books side by side until the shelf is full. A full shelf ends exactly at its right edge: each book takes a share of the space left over. */
export function place(books: Book[], width: number, height: number): Placed[] {
  const out: Placed[] = [], room = height - LIFT - DEPTH.y - 2;
  let x = 1, full = false;
  for (const b of books) {
    const clamp = (n: number) => Math.min(1, Math.max(0, n)), w = Math.round(21 + clamp(b.thick) * 23), h = Math.round(room * (0.55 + 0.45 * clamp(b.tall)));
    if (x + w + DEPTH.x > width) { full = true; break; }
    out.push({ ...b, x, w, h });
    x += w + 2;
  }
  const spare = width - DEPTH.x - (x - 2), n = out.length;
  if (full) out.forEach((b, i) => { b.x += Math.floor((spare * i) / n); b.w += Math.floor((spare * (i + 1)) / n) - Math.floor((spare * i) / n); });
  return out;
}
/** How far a book rises for a pointer this many pixels away. */
export const rise = (distance: number) => LIFT * Math.exp(-((distance / 46) ** 2));
export const fit = (title: string, h: number) => { const n = Math.floor((h - 22) / 7); return title.length <= n ? title : `${title.slice(0, Math.max(1, n - 1)).trimEnd()}…`; };

/** An author's own works. Newer ones stand taller. */
export function workBooks(works: Work[]): Book[] {
  const years = works.flatMap((w) => (w.year ? [w.year] : [])), lo = Math.min(...years), hi = Math.max(...years);
  return works.map((w) => ({ key: w.id, title: w.title, caption: w.year ? String(w.year) : "Year unknown", tall: w.year && hi > lo ? 0.25 + (0.75 * (w.year - lo)) / (hi - lo) : 0.35, thick: w.series ? 0.7 : 0.35 }));
}
