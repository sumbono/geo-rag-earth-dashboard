"use client";

import { useEffect, useState } from "react";
import {
  fetchRanking,
  type RankingMetric,
  type RankingResponse,
} from "../../lib/analysis";

/**
 * Ranked regions for one COMMITTED year (Plan 2 Task 8). The five-metric
 * toggle mirrors the API allowlist exactly (fresh-review Finding 3). NULL
 * values render as "no data" — never 0 (honesty contract: absence is not
 * magnitude). Clicking a row selects the region (shared explorer state).
 */

const METRICS: { id: RankingMetric; label: string }[] = [
  { id: "mean_c", label: "Mean" },
  { id: "anomaly_c", label: "Anomaly" },
  { id: "warming_rate_c_per_yr", label: "Warming rate" },
  { id: "built_mean_c", label: "Built-up" },
  { id: "green_mean_c", label: "Green" },
];

export interface RankingsPanelProps {
  year: number;
  onSelect: (regionId: string) => void;
  selectedRegionId: string | null;
}

function formatValue(value: number | null): string {
  return value == null ? "no data" : value.toFixed(1);
}

export default function RankingsPanel({
  year,
  onSelect,
  selectedRegionId,
}: RankingsPanelProps) {
  const [metric, setMetric] = useState<RankingMetric>("mean_c");
  const [data, setData] = useState<RankingResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setError(null);
    fetchRanking(year, metric)
      .then((r) => {
        if (!cancelled) setData(r);
      })
      .catch((e: unknown) => {
        if (!cancelled) {
          setError(
            `failed to load rankings: ${
              e instanceof Error ? e.message : String(e)
            }`,
          );
        }
      });
    return () => {
      cancelled = true;
    };
  }, [year, metric]);

  return (
    <section aria-label="Rankings" style={styles.section}>
      <h2 style={styles.h2}>Rankings · {year}</h2>
      <div role="group" aria-label="Metric" style={styles.toggle}>
        {METRICS.map((m) => (
          <button
            key={m.id}
            type="button"
            aria-pressed={metric === m.id}
            onClick={() => setMetric(m.id)}
            style={{
              ...styles.metricButton,
              ...(metric === m.id ? styles.metricActive : null),
            }}
          >
            {m.label}
          </button>
        ))}
      </div>
      {error && (
        <p role="status" style={styles.error}>
          {error}
        </p>
      )}
      {!error && !data && <p style={styles.muted}>Loading rankings…</p>}
      {data && (
        <ol style={styles.list}>
          {data.rows.map((row) => (
            <li key={row.region_id}>
              <button
                type="button"
                onClick={() => onSelect(row.region_id)}
                aria-pressed={selectedRegionId === row.region_id}
                style={{
                  ...styles.row,
                  ...(selectedRegionId === row.region_id
                    ? styles.rowSelected
                    : null),
                }}
              >
                <span style={styles.rowName}>{row.region_name}</span>
                <span
                  style={{
                    ...styles.rowValue,
                    ...(row.value == null ? styles.noData : null),
                  }}
                >
                  {formatValue(row.value)}
                </span>
              </button>
            </li>
          ))}
        </ol>
      )}
    </section>
  );
}

const styles: Record<string, React.CSSProperties> = {
  section: { padding: "14px 16px", borderBottom: "1px solid #1e293b" },
  h2: {
    margin: "0 0 10px",
    fontSize: 13,
    fontWeight: 700,
    letterSpacing: "0.04em",
    textTransform: "uppercase",
    color: "#94a3b8",
  },
  toggle: { display: "flex", flexWrap: "wrap", gap: 6, marginBottom: 10 },
  metricButton: {
    padding: "4px 10px",
    borderRadius: 999,
    border: "1px solid #334155",
    background: "transparent",
    color: "#cbd5e1",
    fontSize: 12,
    cursor: "pointer",
    font: "inherit",
  },
  metricActive: {
    background: "#0b6f8f",
    borderColor: "#0b6f8f",
    color: "#fff",
  },
  list: { listStyle: "none", margin: 0, padding: 0, maxHeight: 260, overflowY: "auto" },
  row: {
    display: "flex",
    justifyContent: "space-between",
    gap: 12,
    width: "100%",
    padding: "6px 8px",
    border: "1px solid transparent",
    borderRadius: 6,
    background: "transparent",
    color: "#e2e8f0",
    font: "inherit",
    fontSize: 13,
    textAlign: "left",
    cursor: "pointer",
  },
  rowSelected: { borderColor: "#0b6f8f", background: "rgba(11, 111, 143, 0.18)" },
  rowName: { overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" },
  rowValue: { fontVariantNumeric: "tabular-nums", fontWeight: 600 },
  noData: { color: "#94a3b8", fontWeight: 400, fontStyle: "italic" },
  error: { color: "#f87171", fontSize: 13, margin: "6px 0 0" },
  muted: { color: "#94a3b8", fontSize: 13, margin: "6px 0 0" },
};
