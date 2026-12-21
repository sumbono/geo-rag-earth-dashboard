/**
 * Task 7: YearScrubber emits year changes (manual + play ticks) and the
 * analysis URL state (`?year=&region=`) round-trips through lib/urlState.
 */

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import YearScrubber from "../components/analysis/YearScrubber";
import { buildUrlState, parseUrlState } from "../lib/urlState";

const YEARS = Array.from({ length: 25 }, (_, i) => 2002 + i);

afterEach(() => {
  vi.useRealTimers();
});

describe("YearScrubber", () => {
  it("emits year changes from the range input", () => {
    const onYearChange = vi.fn();
    render(
      <YearScrubber
        years={YEARS}
        year={2002}
        onYearChange={onYearChange}
        playing={false}
        onPlayingChange={vi.fn()}
      />,
    );
    fireEvent.change(screen.getByRole("slider", { name: /year/i }), {
      target: { value: "2010" },
    });
    expect(onYearChange).toHaveBeenCalledWith(2010);
  });

  it("toggles play via the button", () => {
    const onPlayingChange = vi.fn();
    render(
      <YearScrubber
        years={YEARS}
        year={2002}
        onYearChange={vi.fn()}
        playing={false}
        onPlayingChange={onPlayingChange}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /play/i }));
    expect(onPlayingChange).toHaveBeenCalledWith(true);
  });

  it("advances the year every 400ms while playing, wrapping after the last", () => {
    vi.useFakeTimers();
    const onYearChange = vi.fn();
    render(
      <YearScrubber
        years={YEARS}
        year={2026}
        onYearChange={onYearChange}
        playing
        onPlayingChange={vi.fn()}
      />,
    );
    vi.advanceTimersByTime(400);
    expect(onYearChange).toHaveBeenCalledWith(2002); // 2026 wraps → 2002
    vi.advanceTimersByTime(400);
    expect(onYearChange.mock.calls.length).toBeGreaterThanOrEqual(2);
  });
});

describe("analysis URL state", () => {
  it("round-trips year and region", () => {
    const qs = buildUrlState({ year: 2010, region: "abc123" });
    expect(qs).toBe("?year=2010&region=abc123");
    expect(parseUrlState(qs)).toEqual({ year: 2010, region: "abc123" });
  });

  it("drops malformed year, keeps region (tolerant by contract)", () => {
    expect(parseUrlState("?year=not-a-year&region=x")).toEqual({ region: "x" });
    expect(parseUrlState("?year=2010.5")).toEqual({});
  });

  it("leaves dashboard fields untouched (Door-1 parity)", () => {
    expect(buildUrlState({ q: "water" })).toBe("?q=water");
    expect(parseUrlState("?q=water")).toEqual({ q: "water" });
  });
});
