import "@astryxdesign/core/reset.css";
import "@astryxdesign/core/astryx.css";
import "./app.css";
import type { Metadata } from "next";
import { Lexend } from "next/font/google";
import { Providers } from "./providers";

const lexend = Lexend({ subsets: ["latin", "latin-ext"], variable: "--font-ui" });
export const metadata: Metadata = { title: "CreatorScout", description: "Find fiction authors, check every fact against its source, and keep track of each relationship." };
export default function Root({ children }: { children: React.ReactNode }) {
  return <html lang="en" data-scroll-behavior="smooth" className={lexend.variable}><body><Providers>{children}</Providers></body></html>;
}
