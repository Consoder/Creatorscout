"use client";
import { LinkProvider } from "@astryxdesign/core/Link";
import { Theme } from "@astryxdesign/core/theme";
import NextLink from "next/link";
import { Ask } from "@/components/ask";
import { defaultThemeSlug, themes } from "@/astryx-themes";

export function Providers({ children }: { children: React.ReactNode }) {
  return <Theme theme={themes[defaultThemeSlug]} mode="dark"><LinkProvider component={NextLink}>{children}<Ask /></LinkProvider></Theme>;
}
