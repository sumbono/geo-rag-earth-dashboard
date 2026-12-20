"use client";

import { useEffect, useRef } from "react";

/**
 * Year scrubber for the land-analysis explorer (Plan 2 Task 7).
 *
 * A range input over the manifest's years (year-valued — the shipped
 * contract is consecutive 2002–2026) plus a play/pause button that advances
 * every 400 ms, wrapping after the last year so the scrub loops like the
 * companion `<video>`. Every emission — manual drag or play tick — goes
 * through `onYearChange`; the explorer swaps the frame image immediately and
 * debounces ranking/series refetches to committed years only (rate-limit
 * contract in the plan's Global Constraints).
 */

const PLAY_INTERVAL_MS = 400;

export interface YearScrubberProps {
  years: number[];
  year: number;
  onYearChange: (year: number) => void;
  playing: boolean;
  onPlayingChange: (playing: boolean) => void;
}

export default function YearScrubber({
  years,
  year,
  onYearChange,
  playing,
  onPlayingChange,
}: YearScrubberProps) {
  // Mirror the latest props for the interval without re-arming on every tick
  // beyond the natural year change (the effect deps below stay minimal).
  const yearRef = useRef(year);
  yearRef.current = year;
  const onYearChangeRef = useRef(onYearChange);
  onYearChangeRef.current = onYearChange;

  useEffect(() => {
    if (!playing || years.length === 0) return;
    const id = setInterval(() => {
      const idx = years.indexOf(yearRef.current);
      const next = years[(idx + 1) % years.length]; // wrap: last → first
      onYearChangeRef.current(next);
    }, PLAY_INTERVAL_MS);
    return () => clearInterval(id);
  }, [playing, years]);

  const min = years[0];
  const max = years[years.length - 1];

  return (
    <div className="analysis-scrubber" style={styles.root}>
      <button
        type="button"
        onClick={() => onPlayingChange(!playing)}
        aria-pressed={playing}
        style={styles.button}
      >
        {playing ? "Pause" : "Play"}
      </button>
      <label htmlFor="analysis-year" style={styles.label}>
        Year
      </label>
      <input
        id="analysis-year"
        type="range"
        min={min}
        max={max}
        step={1}
        value={year}
        onChange={(e) => {
          const next = Number(e.target.value);
          if (years.includes(next)) onYearChange(next);
        }}
        style={styles.range}
      />
      <output htmlFor="analysis-year" style={styles.output}>
        {year}
      </output>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  root: {
    display: "flex",
    alignItems: "center",
    gap: 12,
    padding: "10px 14px",
    background: "rgba(15, 23, 42, 0.82)",
    color: "#e2e8f0",
    borderRadius: 10,
    fontSize: 14,
  },
  button: {
    padding: "6px 14px",
    borderRadius: 6,
    border: "1px solid #334155",
    background: "#0b6f8f",
    color: "#fff",
    cursor: "pointer",
    font: "inherit",
  },
  label: { fontWeight: 600 },
  range: { flex: 1, minWidth: 160, accentColor: "#0b6f8f" },
  output: { fontVariantNumeric: "tabular-nums", fontWeight: 700, minWidth: 44 },
};
