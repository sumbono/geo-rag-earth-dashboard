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
import AnimationPlayer from "./AnimationPlayer";
import MethodPanel from "./MethodPanel";
import RankingsPanel from "./RankingsPanel";
import RegionDetail from "./RegionDetail";
import SeriesChart from "./SeriesChart";
import YearScrubber from "./YearScrubber";

/**
 * Land-analysis explorer shell (Plan 2 Task 7+8): loads the three
 * file-backed fixtures once, keeps `?year=&region=` shareable, swaps the
 * frame overlay immediately on scrub, and degrades a missing-fixtures 404
 * to an honest inline notice (never a crash).
 *
 * Two clocks by design: `year` drives the map overlay (immediate, local);
 * `committedYear` is the debounced (350 ms) value that ranking/series
 * refetches bind to — never per raw input event (rate-limit contract in
 * the plan's Global Constraints; play ticks at 400 ms each commit).
 */
export default function AnalysisExplorer() {
  const [meta, setMeta] = useState<AnalysisMeta | null>(null);
  const [regions, setRegions] = useState<RegionsFC | null>(null);
  const [frames, setFrames] = useState<FramesResponse | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [year, setYear] = useState<number | null>(null);
  const [committedYear, setCommittedYear] = useState<number | null>(null);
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
        const startYear =
          urlYear != null && m.years.includes(urlYear)
            ? urlYear
            : m.years[m.years.length - 1];
        setMeta(m);
        setRegions(r);
        setFrames(f);
        setYear(startYear);
        setCommittedYear(startYear);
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

  // Commit the year for panel refetches: coalesce rapid scrub input;
  // play ticks (400 ms) each land past this 350 ms debounce.
  useEffect(() => {
    if (year === null) return;
    const t = setTimeout(() => setCommittedYear(year), 350);
    return () => clearTimeout(t);
  }, [year]);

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
  const selectedProps =
    regions.features.find((f) => f.properties.region_id === selectedRegion)
      ?.properties ?? null;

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
      <aside style={styles.side} aria-label="Analysis panels">
        {committedYear !== null && (
          <RankingsPanel
            year={committedYear}
            onSelect={setSelectedRegion}
            selectedRegionId={selectedRegion}
          />
        )}
        <SeriesChart regionId={selectedRegion} />
        <RegionDetail region={selectedProps} />
        <MethodPanel meta={meta} />
        <AnimationPlayer animationUrl={frames.animation_url ?? null} />
      </aside>
    </div>
  );
}

const styles: Record<string, React.CSSProperties> = {
  shell: {
    position: "relative",
    display: "flex",
    width: "100%",
    height: "calc(100vh - 56px)",
    background: "#0f172a",
  },
  mapWrap: { position: "relative", flex: 1, minWidth: 0 },
  side: {
    width: 340,
    maxWidth: "42vw",
    overflowY: "auto",
    borderLeft: "1px solid #1e293b",
    background: "#0f172a",
    color: "#e2e8f0",
  },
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
