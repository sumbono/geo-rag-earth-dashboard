import type { Metadata } from "next";
import localFont from "next/font/local";
import "../tokens.css";
import "./globals.css";

// Self-hosted latin subsets (next/font/local) instead of next/font/google:
// the Google loader fetches fonts.googleapis.com at BUILD time and its CSS
// parse null-crashes when the fetch fails or is rate-limited — that flake
// failed CI three times (2 PR runs + the PR-7 main run) and equally threatens
// Coolify deploys. Same variable names as before, so tokens.css and the
// R-3b layout test are unchanged. Files are Google's variable woff2 (one
// file per family covers both requested weights).
const display = localFont({
  src: [
    { path: "./fonts/SpaceGrotesk-latin.woff2", weight: "500 600", style: "normal" },
  ],
  variable: "--font-display-local",
  display: "swap",
});
const body = localFont({
  src: [{ path: "./fonts/Inter-latin.woff2", weight: "400 500", style: "normal" }],
  variable: "--font-body-local",
  display: "swap",
});
const mono = localFont({
  src: [
    { path: "./fonts/JetBrainsMono-latin.woff2", weight: "400 500", style: "normal" },
  ],
  variable: "--font-mono-local",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Geo-RAG Earth Dashboard",
  description:
    "Natural-language search over Sentinel-2 satellite imagery of the Red Sea coast.",
};

export default function RootLayout({
  children,
}: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      className={`${display.variable} ${body.variable} ${mono.variable}`}
    >
      {/* vars MUST sit on <html>: tokens.css declares its :root font aliases
          with var(--font-*-local), and substitution happens per-element at
          computed-value time — on <body> the :root aliases resolve invalid
          (Ruling R-3b). */}
      <body>{children}</body>
    </html>
  );
}
