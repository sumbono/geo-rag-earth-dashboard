"use client";

import { useEffect, useMemo, useState } from "react";
import { fetchSeries, type SeriesResponse } from "../../lib/analysis";

/**
 * 25-year mean-temperature line for one region (Plan 2 Task 8).
 *
 * Dataviz contract: single series → no legend, direct end label; 2px line
 * in the validated dark-surface hue #0891b2 (L-band/chroma/contrast all
 * PASS vs #0f172a); recessive grid in text tokens (never series color for
 * text); null years are GAPS (separate path segments) — never interpolated
 * zeros — with a data-derived annotation naming them; crosshair + readout
 * on hover; a <details> table view carries every value (including
 * "no data") for accessibility.
 */

const W = 320;
const H = 168;
const PAD_L = 34;
const PAD_R = 16;
const PAD_T = 16;
const PAD_B = 26;
const LINE = "#0891b2"; // validated: dark surface #0f172a, all checks PASS
const GRID = "#1e293b";
const INK = "#e2e8f0";
const MUTED = "#94a3b8";

export interface SeriesChartProps {
  regionId: string | null;
}

export default function SeriesChart({ regionId }: SeriesChartProps) {
  const [series, setSeries] = useState<SeriesResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hoverYear, setHoverYear] = useState<number | null>(null);

  useEffect(() => {
    if (!regionId) {
      setSeries(null);
      return;
    }
    let cancelled = false;
    setError(null);
    setSeries(null);
    fetchSeries(regionId)
      .then((s) => {
        if (!cancelled) setSeries(s);
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setError(
            `failed to load series: ${e instanceof Error ? e.message : String(e)}`,
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [regionId]);

  const geom = useMemo(() => {
    if (!series || series.points.length === 0) return null;
    const points = series.points;
    const years = points.map((p) => p.year);
    const minYear = Math.min(...years);
    const maxYear = Math.max(...years);
    const values = points
      .map((p) => p.mean_c)
      .filter((v): v is number => v != null);
    const nullYears = points.filter((p) => p.mean_c == null).map((p) => p.year);

    // Deferred minor #4: an all-null series must never reach the scale math
    // (Math.min() of [] is Infinity → NaN coordinates). Honest empty state
    // instead — unreachable with shipped data (max 1 null year/region).
    if (values.length === 0) {
      return { empty: true as const, nullYears, minYear, maxYear };
    }

    const minV = Math.min(...values) - 1;
    const maxV = Math.max(...values) + 1;
    const x = (year: number) =>
      PAD_L +
      ((year - minYear) / Math.max(1, maxYear - minYear)) * (W - PAD_L - PAD_R);
    const y = (v: number) =>
      H - PAD_B - ((v - minV) / Math.max(1, maxV - minV)) * (H - PAD_T - PAD_B);

    // contiguous non-null runs → one polyline each (the gap at nulls)
    const segments: string[] = [];
    let run: string[] = [];
    for (const p of points) {
      if (p.mean_c == null) {
        if (run.length > 1) segments.push(run.join(" "));
        run = [];
      } else {
        run.push(`${x(p.year).toFixed(1)},${y(p.mean_c).toFixed(1)}`);
      }
    }
    if (run.length > 1) segments.push(run.join(" "));

    const last = [...points].reverse().find((p) => p.mean_c != null);
    return {
      empty: false as const,
      points,
      x,
      y,
      segments,
      nullYears,
      last,
      minV,
      maxV,
      minYear,
      maxYear,
    };
  }, [series]);

  if (!regionId) {
    return <p style={styles.muted}>Select a region to see its 25-year series.</p>;
  }
  if (error) {
    return (
      <p role="status" style={styles.error}>
        {error}
      </p>
    );
  }
  if (!series || !geom) {
    return <p style={styles.muted}>Loading series…</p>;
  }

  // Deferred minor #4: all years null → honest empty state (never a chart
  // with NaN/Infinity geometry).
  if (geom.empty) {
    return (
      <section aria-label="Series" style={styles.section}>
        <h2 style={styles.h2}>Mean temperature · {series.region_name}</h2>
        <p style={styles.muted}>
          No data for this region — every year in the source composite is a
          gap.
        </p>
        <p style={styles.annotation}>
          {geom.nullYears.length} year{geom.nullYears.length > 1 ? "s" : ""}{" "}
          missing data ({geom.nullYears.join(", ")}).
        </p>
      </section>
    );
  }

  const hovered = hoverYear != null ? series.points.find((p) => p.year === hoverYear) : null;

  return (
    <section aria-label="Series" style={styles.section}>
      <h2 style={styles.h2}>Mean temperature · {series.region_name}</h2>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        role="img"
        aria-label={`Mean temperature ${series.region_name} ${geom.minYear} to ${geom.maxYear}`}
        style={styles.svg}
        onMouseMove={(e) => {
          const rect = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const px = ((e.clientX - rect.left) / rect.width) * W;
          const t =
            (px - PAD_L) / Math.max(1, W - PAD_L - PAD_R); // 0..1
          const years = geom.points.map((p) => p.year);
          const idx = Math.round(t * (years.length - 1));
          setHoverYear(years[Math.min(years.length - 1, Math.max(0, idx))]);
        }}
        onMouseLeave={() => setHoverYear(null)}
      >
        {/* recessive grid + y labels (text tokens) */}
        {[0, 0.5, 1].map((f) => {
          const v = geom.minV + f * (geom.maxV - geom.minV);
          const yy = geom.y(v);
          return (
            <g key={f}>
              <line x1={PAD_L} x2={W - PAD_R} y1={yy} y2={yy} stroke={GRID} strokeWidth={1} />
              <text x={PAD_L - 6} y={yy + 3} textAnchor="end" fontSize={9} fill={MUTED}>
                {v.toFixed(0)}
              </text>
            </g>
          );
        })}
        {/* x labels: first / mid / last year */}
        {[geom.points[0].year, geom.points[Math.floor(geom.points.length / 2)].year, geom.points[geom.points.length - 1].year].map(
          (yr) => (
            <text key={yr} x={geom.x(yr)} y={H - 8} textAnchor="middle" fontSize={9} fill={MUTED}>
              {yr}
            </text>
          ),
        )}
        {/* the line: one polyline per contiguous run → gaps at nulls */}
        {geom.segments.map((seg, i) => (
          <polyline
            key={i}
            points={seg}
            fill="none"
            stroke={LINE}
            strokeWidth={2}
            strokeLinejoin="round"
            strokeLinecap="round"
          />
        ))}
        {/* direct end label (single series — no legend) */}
        {geom.last && (
          <text
            x={Math.min(geom.x(geom.last.year) + 6, W - PAD_R - 2)}
            y={geom.y(geom.last.mean_c as number) - 7}
            fontSize={10}
            fill={INK}
            textAnchor="end"
          >
            Mean °C
          </text>
        )}
        {/* crosshair + marker on hover */}
        {hovered && (
          <g>
            <line
              x1={geom.x(hovered.year)}
              x2={geom.x(hovered.year)}
              y1={PAD_T}
              y2={H - PAD_B}
              stroke={MUTED}
              strokeWidth={1}
              strokeDasharray="3 3"
            />
            {hovered.mean_c != null && (
              <circle
                cx={geom.x(hovered.year)}
                cy={geom.y(hovered.mean_c)}
                r={4.5}
                fill={LINE}
                stroke="#0f172a"
                strokeWidth={2}
              />
            )}
          </g>
        )}
      </svg>
      <p style={styles.readout} aria-live="polite">
        {hovered
          ? `${hovered.year} — ${
              hovered.mean_c == null ? "no data" : `${hovered.mean_c.toFixed(1)} °C`
            }`
          : "\u00a0"}
      </p>
      {geom.nullYears.length > 0 && (
        <p style={styles.annotation}>
          {geom.nullYears.length} year
          {geom.nullYears.length > 1 ? "s" : ""} missing data (
          {geom.nullYears.join(", ")}) — gap in the line, not a zero.
        </p>
      )}
      <details style={styles.details}>
        <summary style={styles.summary}>Data table</summary>
        <table style={styles.table}>
          <thead>
            <tr>
              <th scope="col">Year</th>
              <th scope="col">Mean °C</th>
            </tr>
          </thead>
          <tbody>
            {series.points.map((p) => (
              <tr key={p.year}>
                <td>{p.year}</td>
                <td>{p.mean_c == null ? "no data" : p.mean_c.toFixed(1)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </section>
  );
}

const styles: Record<string, React.CSSProperties> = {
  section: { padding: "14px 16px", borderBottom: "1px solid #1e293b" },
  h2: {
    margin: "0 0 8px",
    fontSize: 13,
    fontWeight: 700,
    letterSpacing: "0.04em",
    textTransform: "uppercase",
    color: "#94a3b8",
  },
  svg: { width: "100%", height: "auto", display: "block" },
  readout: {
    margin: "2px 0 0",
    minHeight: 18,
    fontSize: 12,
    color: INK,
    fontVariantNumeric: "tabular-nums",
  },
  annotation: { margin: "6px 0 0", fontSize: 12, color: "#fbbf24" },
  details: { marginTop: 8 },
  summary: { fontSize: 12, color: MUTED, cursor: "pointer" },
  table: {
    width: "100%",
    borderCollapse: "collapse",
    fontSize: 12,
    color: INK,
    marginTop: 6,
  },
  muted: { color: MUTED, fontSize: 13, margin: "6px 0" },
  error: { color: "#f87171", fontSize: 13, margin: "6px 0" },
};
