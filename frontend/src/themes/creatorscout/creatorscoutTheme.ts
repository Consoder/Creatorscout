import { defineTheme } from "@astryxdesign/core/theme";
import { neutralTheme } from "@astryxdesign/theme-neutral";

/** Cyanotype: Prussian blue, paper white and hairlines. Change the look here, not in components. */
export const creatorscoutTheme = defineTheme({
  name: "creatorscout",
  extends: neutralTheme,
  tokens: {
    "--color-accent": ["#173f8f", "#ffffff"],
    "--color-on-accent": ["#ffffff", "#0b2152"],
    "--color-accent-muted": ["#dfe7f7", "#24509f"],
    "--color-text-accent": ["#173f8f", "#ffffff"],
    "--color-icon-accent": ["#173f8f", "#ffffff"],
    "--color-text-primary": ["#0b1733", "#ffffff"],
    "--color-text-secondary": ["#4b5875", "#c5d6ff"],
    "--color-icon-secondary": ["#5d6a88", "#c5d6ff"],
    "--color-background-body": ["#eef2f9", "#0e2a66"],
    "--color-background-muted": ["#eef2f9", "#1d428c"],
    "--color-border": ["#0b173321", "#ffffff26"],
    "--color-border-control": ["#b9c4da", "#7f9bd6"],
    "--color-border-emphasized": ["#b9c4da", "#5f7bb8"],
    "--color-info-muted": ["#dfe7f7", "#1d428c"],
    "--color-on-info-muted": ["#12306d", "#dbe6ff"],
    "--color-background-card": ["#ffffff", "#14367d"],
    "--color-background-popover": ["#ffffff", "#1a3f8c"],
    "--color-background-surface": ["#ffffff", "#0b2256"],
    "--font-family-body": "var(--font-ui, system-ui), system-ui, sans-serif",
    "--font-family-heading": "var(--font-ui, system-ui), system-ui, sans-serif",
    "--color-error-muted": ["#ffc4be", "#5b1f2e"],
    "--color-background-green": ["#dcefe3", "#2b422b"],
    "--color-background-orange": ["#fdead8", "#503424"],
    "--color-background-gray": ["#e6ebf5", "#2a4a8f"],
    "--radius-container": "6px",
    "--radius-element": "5px",
    "--radius-inner": "3px",
    "--radius-page": "10px",
  },
  components: { badge: { base: { borderRadius: "3px" } } },
});
