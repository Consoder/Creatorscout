import { NextResponse, type NextRequest } from "next/server";

/** Every page gets its own random word, and only scripts that carry it may run. Text that someone slips into a page can't.
 *  Styles keep 'unsafe-inline': React writes sizes and positions as style attributes, which can't carry a word. */
export function proxy(request: NextRequest) {
  const nonce = btoa(crypto.randomUUID());
  // Open Library's covers are served from archive.org after a redirect.
  const csp = ["default-src 'self'", `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${process.env.NODE_ENV === "development" ? " 'unsafe-eval'" : ""}`, "style-src 'self' 'unsafe-inline'", "img-src 'self' data: https://covers.openlibrary.org https://archive.org https://*.archive.org",
    "font-src 'self' data:", "connect-src 'self'", "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"].join("; ");
  const headers = new Headers(request.headers);
  headers.set("Content-Security-Policy", csp); // Next reads the word from here and puts it on its own scripts
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = { matcher: "/((?!api/|_next/static|_next/image|favicon.ico).*)" };
