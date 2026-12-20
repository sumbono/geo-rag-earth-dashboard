/**
 * Task 7: the image-source ring for meta.frame_bounds.
 *
 * MapLibre ImageSource coordinates must start at the TOP-LEFT corner and
 * proceed CLOCKWISE (maplibre-gl 6.13 d.ts: "The coordinates start at the
 * top left corner of the image and proceed in clockwise order"), with four
 * DISTINCT corners — the plan's literal `[[w,s],[e,n],[e,n],[w,s]]` repeats
 * two points and would georeference a degenerate quad (ledgered ruling).
 */

import { describe, expect, it } from "vitest";
import { frameRing } from "../lib/analysis";

describe("frameRing", () => {
  it("builds the 4-corner ring clockwise from top-left", () => {
    // fixture frame_bounds: [w, s, e, n] = [34.5, 16.3, 55.7, 32.2]
    expect(frameRing([34.5, 16.3, 55.7, 32.2])).toEqual([
      [34.5, 32.2], // top-left     [w, n]
      [55.7, 32.2], // top-right    [e, n]
      [55.7, 16.3], // bottom-right [e, s]
      [34.5, 16.3], // bottom-left  [w, s]
    ]);
  });

  it("returns four distinct corners for any non-degenerate bounds", () => {
    const ring = frameRing([10, 20, 30, 40]);
    expect(ring).toHaveLength(4);
    const unique = new Set(ring.map(([lng, lat]) => `${lng},${lat}`));
    expect(unique.size).toBe(4);
  });
});
