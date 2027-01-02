import path from "node:path";
import type { NextConfig } from "next";

const api = process.env.API_URL ?? "http://127.0.0.1:8000";

// Pages get their Content-Security-Policy in proxy.ts.
const config: NextConfig = {
  ...(process.env.VERCEL ? {} : { output: "standalone" as const, outputFileTracingRoot: path.join(__dirname) }),
  distDir: process.env.NEXT_DIST ?? ".next", // browser tests build into their own folder
  // The browser only talks to this origin, so the session cookie stays first-party.
  rewrites: async () => [{ source: "/api/:path*", destination: `${api}/api/:path*` }],
  // Free language models can take a minute to answer.
  experimental: { proxyTimeout: 200_000 },
  // Covers go through our own server: smaller, as WebP, and Open Library never sees the visitor.
  images: { remotePatterns: [{ protocol: "https", hostname: "covers.openlibrary.org", pathname: "/b/id/**" }], formats: ["image/webp"], minimumCacheTTL: 30 * 86400 },
  poweredByHeader: false,
  headers: async () => [{ source: "/(.*)", headers: [
    { key: "X-Frame-Options", value: "DENY" }, { key: "X-Content-Type-Options", value: "nosniff" }, { key: "Referrer-Policy", value: "same-origin" },
    { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=(), payment=(), usb=()" }, { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
    ...(process.env.VERCEL ? [{ key: "Strict-Transport-Security", value: "max-age=63072000; includeSubDomains" }] : []),
  ] }, { source: "/api/:path*", headers: [{ key: "Content-Security-Policy", value: "default-src 'none'; frame-ancestors 'none'" }] }],
};
export default config;
