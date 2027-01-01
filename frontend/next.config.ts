import path from "node:path";
import type { NextConfig } from "next";

const api = process.env.API_URL ?? "http://127.0.0.1:8000";

// Next puts small scripts in the page itself, so 'unsafe-inline' stays; nothing may load from, post to or be framed by another site.
// Open Library's covers are served from archive.org after a redirect.
const CSP = ["default-src 'self'", "script-src 'self' 'unsafe-inline'", "style-src 'self' 'unsafe-inline'", "img-src 'self' data: https://covers.openlibrary.org https://archive.org https://*.archive.org", "font-src 'self' data:", "connect-src 'self'", "object-src 'none'", "base-uri 'self'", "form-action 'self'", "frame-ancestors 'none'"].join("; ");

const config: NextConfig = {
  ...(process.env.VERCEL ? {} : { output: "standalone" as const, outputFileTracingRoot: path.join(__dirname) }),
  distDir: process.env.NEXT_DIST ?? ".next", // browser tests build into their own folder
  // The browser only talks to this origin, so the session cookie stays first-party.
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  // Free language models can take a minute to answer.
  experimental: { proxyTimeout: 200_000 },
  poweredByHeader: false,
  headers: async () => [{ source: "/(.*)", headers: [
    { key: "X-Frame-Options", value: "DENY" }, { key: "X-Content-Type-Options", value: "nosniff" }, { key: "Referrer-Policy", value: "same-origin" },
    { key: "Content-Security-Policy", value: CSP }, { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" }, { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
    ...(process.env.VERCEL ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }] : []),
  ] }],
};
export default config;
