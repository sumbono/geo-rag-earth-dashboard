"use client";

import { useEffect, useRef, useState } from "react";
import {
  fetchFrames,
  fetchMeta,
  fetchRegions,
  type AnalysisMeta,
  type FramesResponse,
  type RegionsFC,
} from "../../lib/analysis";
import { parseUrlState, replaceUrlState } from "../../lib/urlState";
import AnalysisMap from "./AnalysisMap";
import YearScrubber from "./YearScrubber";

/**
 * Land-analysis explorer shell (Plan 2 Task 7): loads the three file-backed
 * fixtures once, keeps `?year=&region=` shareable, swaps the frame overlay
 * immediately on scrub, and degrades a missing-fixtures 404 to an honest
 * inline notice (never a crash). Ranking/series panels arrive in Task 8 —
 * they refetch on the committed (debounced) year only.
 */
export default function AnalysisExplorer() {
  const [meta, setMeta] = useState<AnalysisMeta | null>(null);
  const [regions, setRegions] = useState<RegionsFC | null>(null);
  const [frames, setFrames] = useState<FramesResponse | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const [selectedRegion, setSelectedRegion] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);

  // URL state captured BEFORE any replace can overwrite it (mount-once).
  const initialUrl = useRef(
    typeof window === "undefined"
      ? {}
      : parseUrlState(window.location.search),
  );

  useEffect(() => {
    let cancelled = false;
    Promise.all([fetchMeta(), fetchRegions(), fetchFrames()])
      .then(([m, r, f]) => {
        if (cancelled) return;
        const urlYear = initialUrl.current.year;
        const urlRegion = initialUrl.current.region;
        setMeta(m);
        setRegions(r);
        setFrames(f);
        setYear(
          urlYear != null && m.years.includes(urlYear)
            ? urlYear
            : m.years[m.years.length - 1],
        );
        setSelectedRegion(urlRegion ?? null);
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        const status = (error as { status?: number }).status;
        // The analysis endpoints only 404 when the fixtures are absent —
        // honest copy, straight from the API contract.
        setNotice(
          status === 404
            ? "analysis fixtures not installed"
            : `failed to load analysis data: ${
                error instanceof Error ? error.message : String(error)
              }`,
        );
      });
    return () => {
      cancelled = true;
    };
  }, []);

  // Shareable URL: mirror year/region on every committed change.
  useEffect(() => {
    if (year === null || !meta) return;
    replaceUrlState({ year, region: selectedRegion });
  }, [year, selectedRegion, meta]);

  if (notice) {
    return (
      <p role="status" style={styles.notice}>
        {notice}
      </p>
    );
  }
  if (!meta || !regions || !frames || year === null) {
    return (
      <p role="status" style={styles.notice}>
        Loading land analysis…
      </p>
    );
  }

  const frameUrl =
    frames.frames.find((f) => f.year === year)?.url ?? null;

  return (
    <div style={styles.shell}>
      <div style={styles.mapWrap}>
        <AnalysisMap
          frameUrl={frameUrl}
          frameBounds={meta.frame_bounds}
          regions={regions}
          onRegionClick={setSelectedRegion}
        />
        <div style={styles.scrubberOverlay}>
          <YearScrubber
            years={meta.years}
            year={year}
            onYearChange={setYear}
            playing={playing}
            onPlayingChange={setPlaying}
          />
        </div>
      </div>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  shell: {
    position: "relative",
    width: "100%",
    height: "calc(100vh - 56px)",
    background: "#0f172a",
  },
  mapWrap: { position: "absolute", inset: 0 },
  scrubberOverlay: {
    position: "absolute",
    left: 16,
    right: 16,
    bottom: 16,
    display: "flex",
    justifyContent: "center",
    pointerEvents: "none",
  },
  notice: {
    padding: 24,
    color: "#e2e8f0",
    fontFamily: "inherit",
    fontSize: 15,
  },
};
