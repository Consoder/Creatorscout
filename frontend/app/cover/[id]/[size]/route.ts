import sharp from "sharp";

const WIDE: Record<string, number> = { s: 64, m: 360 }, MONTH = 30 * 86400, MOST = 3_000_000;
const none = (status: number, seconds: number) => new Response(null, { status, headers: { "Cache-Control": `public, max-age=${seconds}, s-maxage=${seconds}` } });

/** A book cover from Open Library, made small and sent as WebP from our own address. Only a number can be asked for, never an address. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string; size: string }> }) {
  const { id, size } = await params;
  if (!/^\d{1,12}$/.test(id) || !Object.hasOwn(WIDE, size)) return none(404, MONTH);
  try {
    const r = await fetch(`https://covers.openlibrary.org/b/id/${id}-M.jpg?default=false`, { signal: AbortSignal.timeout(12_000), headers: { "User-Agent": "CreatorScout/0.1" } });
    if (r.status === 404) return none(404, 86400);
    if (!r.ok || Number(r.headers.get("content-length")) > MOST) return none(502, 60);
    const raw = await r.arrayBuffer();
    if (raw.byteLength > MOST) return none(502, 60);
    const small = await sharp(raw, { limitInputPixels: 20_000_000 }).resize({ width: WIDE[size], withoutEnlargement: true }).webp({ quality: 75 }).toBuffer();
    return new Response(new Uint8Array(small), { headers: { "Content-Type": "image/webp", "Cache-Control": `public, max-age=${MONTH}, s-maxage=${MONTH}, immutable` } });
  } catch { return none(502, 60); } // Open Library is slow or down: the page shows a plain book instead
}
