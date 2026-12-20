"use client";

import type { AnalysisMeta } from "../../lib/analysis";

/**
 * Honesty panel (Plan 2 Task 9, Review Focus #2): renders ONLY from the
 * `meta` prop — the shipped manifest served by GET /analysis/meta. No
 * limitation, sensor, method, or attribution string exists in this file's
 * code (the test scans for prose-length literals); the two-fixture
 * differential test proves every value tracks the prop.
 *
 * Timestamps and method text are shown verbatim — no reformatting, so what
 * ships is exactly what the manifest says.
 */

export interface MethodPanelProps {
  meta: AnalysisMeta;
}

export default function MethodPanel({ meta }: MethodPanelProps) {
  return (
    <section aria-label="Method and sources" style={styles.section}>
      <h2 style={styles.h2}>Method</h2>
      <dl style={styles.dl}>
        <div style={styles.pair}>
          <dt style={styles.dt}>Generated</dt>
          <dd style={styles.dd}>{meta.generated_at}</dd>
        </div>
        {meta.sensors && meta.sensors.length > 0 && (
          <div style={styles.pair}>
            <dt style={styles.dt}>Sensors</dt>
            <dd style={styles.dd}>{meta.sensors.join(", ")}</dd>
          </div>
        )}
        {typeof meta.lst_method === "string" && (
          <div style={styles.pair}>
            <dt style={styles.dt}>LST method</dt>
            <dd style={styles.dd}>{meta.lst_method}</dd>
          </div>
        )}
        <div style={styles.pair}>
          <dt style={styles.dt}>Not used</dt>
          <dd style={styles.dd}>{meta.not_used}</dd>
        </div>
        <div style={styles.pair}>
          <dt style={styles.dt}>Data &amp; sources</dt>
          <dd style={styles.dd}>{meta.attribution}</dd>
        </div>
      </dl>

      <h3 style={styles.h3}>Selection</h3>
      <p style={styles.p}>{meta.selection_method}</p>

      <h3 style={styles.h3}>Known limitations</h3>
      <ul style={styles.ul}>
        {meta.known_limitations.map((limitation) => (
          <li key={limitation} style={styles.li}>
            {limitation}
          </li>
        ))}
      </ul>
    </section>
  );
}

const styles: Record<string, React.CSSProperties> = {
  section: { padding: "14px 16px", borderTop: "1px solid #1e293b" },
  h2: {
    margin: "0 0 8px",
    fontSize: 13,
    fontWeight: 700,
    letterSpacing: "0.04em",
    textTransform: "uppercase",
    color: "#94a3b8",
  },
  h3: {
    margin: "12px 0 4px",
    fontSize: 12,
    fontWeight: 700,
    color: "#cbd5e1",
  },
  dl: { margin: 0, display: "grid", gap: 6 },
  pair: { display: "flex", justifyContent: "space-between", gap: 12 },
  dt: { color: "#94a3b8", fontSize: 12, flexShrink: 0 },
  dd: {
    margin: 0,
    color: "#e2e8f0",
    fontSize: 12,
    textAlign: "right",
    fontVariantNumeric: "tabular-nums",
  },
  p: { margin: "0 0 4px", fontSize: 13, color: "#e2e8f0", lineHeight: 1.45 },
  ul: { margin: 0, paddingLeft: 18, display: "grid", gap: 4 },
  li: { fontSize: 13, color: "#e2e8f0", lineHeight: 1.45 },
};
