"use client";

import type { AnalysisRegionProperties } from "../../lib/analysis";

/**
 * Selected region's latest stats straight from the shipped feature
 * properties (Plan 2 Task 8): `stats_year` and `null_years` are shown as
 * shipped — the honesty surface, not re-derived numbers.
 */

export interface RegionDetailProps {
  region: AnalysisRegionProperties | null;
}

function num(value: unknown, digits = 1): string {
  return typeof value === "number" ? value.toFixed(digits) : "—";
}

export default function RegionDetail({ region }: RegionDetailProps) {
  if (!region) {
    return (
      <section aria-label="Region detail" style={styles.section}>
        <p style={styles.muted}>
          Click a map outline or a ranking row to inspect a region.
        </p>
      </section>
    );
  }
  return (
    <section aria-label="Region detail" style={styles.section}>
      <h2 style={styles.h2}>Region</h2>
      <h3 style={styles.name}>{region.region_name}</h3>
      <dl style={styles.dl}>
        <div style={styles.pair}>
          <dt style={styles.dt}>Stats year</dt>
          <dd style={styles.dd}>{num(region.stats_year, 0)}</dd>
        </div>
        <div style={styles.pair}>
          <dt style={styles.dt}>Missing years</dt>
          <dd style={styles.dd}>{num(region.null_years, 0)}</dd>
        </div>
        <div style={styles.pair}>
          <dt style={styles.dt}>Mean temp</dt>
          <dd style={styles.dd}>{num(region.mean_c)} °C</dd>
        </div>
        <div style={styles.pair}>
          <dt style={styles.dt}>Warming rate</dt>
          <dd style={styles.dd}>{num(region.warming_rate_c_per_yr, 3)} °C/yr</dd>
        </div>
      </dl>
    </section>
  );
}

const styles: Record<string, React.CSSProperties> = {
  section: { padding: "14px 16px" },
  h2: {
    margin: "0 0 6px",
    fontSize: 13,
    fontWeight: 700,
    letterSpacing: "0.04em",
    textTransform: "uppercase",
    color: "#94a3b8",
  },
  name: { margin: "0 0 8px", fontSize: 17, fontWeight: 650, color: "#e2e8f0" },
  dl: { margin: 0, display: "grid", gap: 6 },
  pair: { display: "flex", justifyContent: "space-between", gap: 12 },
  dt: { color: "#94a3b8", fontSize: 13 },
  dd: {
    margin: 0,
    color: "#e2e8f0",
    fontSize: 13,
    fontWeight: 600,
    fontVariantNumeric: "tabular-nums",
  },
  muted: { color: "#94a3b8", fontSize: 13, margin: 0 },
};
