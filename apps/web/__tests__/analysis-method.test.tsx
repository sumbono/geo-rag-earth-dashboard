/**
 * Task 9 — Review Focus #2: the honesty panel must be manifest-verbatim.
 *
 * Two layers of guard:
 * 1. Differential render: two different meta fixtures produce output that
 *    differs EXACTLY by the prop values (nothing extra leaks in from the
 *    component; nothing fails to propagate from the props).
 * 2. Source scan: MethodPanel.tsx contains no prose-length string literals
 *    — limitation copy cannot hide in the TSX even if a future edit tried.
 */

import { cleanup, render, screen } from "@testing-library/react";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";
import MethodPanel from "../components/analysis/MethodPanel";
import AnimationPlayer from "../components/analysis/AnimationPlayer";
import type { AnalysisMeta } from "../lib/analysis";

const META_A: AnalysisMeta = {
  years: [2002, 2026],
  frame_bounds: [34.5, 16.3, 55.7, 32.2],
  generated_at: "2026-12-19T00:00:00Z",
  selection_method: "Selection method A — governorate medians",
  known_limitations: [
    "Limitation A1: clouds introduce gaps",
    "Limitation A2: mixed sensor drift",
  ],
  not_used: "Google Earth Engine",
  sensors: ["Landsat 5", "Landsat 7", "Landsat 8", "Landsat 9"],
  lst_method: "LST method A — single-channel",
  attribution: "Attribution A — Landsat/USGS; geoBoundaries",
};

const META_B: AnalysisMeta = {
  years: [2002, 2026],
  frame_bounds: [34.5, 16.3, 55.7, 32.2],
  generated_at: "2026-06-01T12:34:56Z",
  selection_method: "Selection method B — something else entirely",
  known_limitations: ["Limitation B1: only one limitation here"],
  not_used: "Nothing was excluded in fixture B",
  sensors: ["Sensor B only"],
  lst_method: "LST method B — different algorithm",
  attribution: "Attribution B — different credits line",
};

afterEach(cleanup);

function renderText(meta: AnalysisMeta): string {
  const { container } = render(<MethodPanel meta={meta} />);
  return container.textContent ?? "";
}

describe("MethodPanel (manifest-verbatim)", () => {
  it("output differs exactly by the prop values across two fixtures", () => {
    const textA = renderText(META_A);
    cleanup();
    const textB = renderText(META_B);

    // every fixture-A value reaches the output, and vice versa
    const valuesA = [
      META_A.generated_at,
      META_A.selection_method,
      ...META_A.known_limitations,
      META_A.not_used,
      ...(META_A.sensors ?? []),
      META_A.lst_method as string,
      META_A.attribution,
    ];
    const valuesB = [
      META_B.generated_at,
      META_B.selection_method,
      ...META_B.known_limitations,
      META_B.not_used,
      ...(META_B.sensors ?? []),
      META_B.lst_method as string,
      META_B.attribution,
    ];
    for (const v of valuesA) expect(textA).toContain(v);
    for (const v of valuesB) expect(textB).toContain(v);

    // fixture-A-only values must NOT appear in B's output (and vice versa):
    // proves nothing is hardcoded to one fixture and nothing fails to render.
    for (const v of valuesA) {
      if (!valuesB.some((b) => b.includes(v) || v.includes(b))) {
        expect(textB).not.toContain(v);
      }
    }
    for (const v of valuesB) {
      if (!valuesA.some((a) => a.includes(v) || v.includes(a))) {
        expect(textA).not.toContain(v);
      }
    }
  });

  it("renders every known_limitations entry as a list item", () => {
    render(<MethodPanel meta={META_A} />);
    for (const limitation of META_A.known_limitations) {
      const el = screen.getByText(limitation);
      expect(el.tagName).toBe("LI");
    }
    expect(
      screen.getByRole("heading", { name: /known limitations/i }),
    ).toBeInTheDocument();
  });

  it("MethodPanel.tsx contains no prose-length string literals (anti-hardcode)", () => {
    // cwd is apps/web under vitest (same root npm run test uses)
    const src = readFileSync(
      resolve(process.cwd(), "components/analysis/MethodPanel.tsx"),
      "utf8",
    )
      // strip comments so only real code literals are scanned
      .replace(/\/\*[\s\S]*?\*\//g, "")
      .replace(/\/\/.*$/gm, "");
    // pair quotes sequentially (shortest match), THEN filter by length —
    // a `"{30,}"` pattern would mis-pair across adjacent literals.
    const literals = src.match(/"[^"]*"|'[^']*'|`[^`]*`/g) ?? [];
    const prose = literals.filter((s) => s.length - 2 >= 30);
    expect(prose).toEqual([]);
  });
});

describe("AnimationPlayer", () => {
  it("renders a looping video with controls and a download link", () => {
    const url = "/api/analysis-assets/animation/land_analysis_ksa.mp4";
    const { container } = render(<AnimationPlayer animationUrl={url} />);
    const video = container.querySelector("video");
    expect(video).toBeTruthy();
    expect(video?.hasAttribute("controls")).toBe(true);
    expect(video?.loop).toBe(true);
    expect(video?.getAttribute("src")).toBe(url);
    const link = screen.getByRole("link", { name: /download mp4/i });
    expect(link).toHaveAttribute("href", url);
  });

  it("renders nothing when no animation is shipped", () => {
    const { container } = render(<AnimationPlayer animationUrl={null} />);
    expect(container.querySelector("video")).toBeNull();
    expect(screen.queryByRole("link")).toBeNull();
  });
});
