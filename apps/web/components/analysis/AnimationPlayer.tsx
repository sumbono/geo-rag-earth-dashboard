"use client";

/**
 * Animation player (Plan 2 Task 9): the shipped mp4 with native controls,
 * looping like the scrubber's play mode, plus a download link. Renders
 * nothing when no animation_url is shipped (honest absence, not a broken
 * player).
 */

export interface AnimationPlayerProps {
  animationUrl: string | null;
}

export default function AnimationPlayer({ animationUrl }: AnimationPlayerProps) {
  if (!animationUrl) return null;
  return (
    <section aria-label="Animation" style={styles.section}>
      <h2 style={styles.h2}>Animation</h2>
      <video controls loop playsInline src={animationUrl} style={styles.video}>
        Your browser does not support the video tag.
      </video>
      <p style={styles.downloadRow}>
        <a href={animationUrl} download style={styles.download}>
          Download mp4
        </a>
      </p>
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
  video: { width: "100%", borderRadius: 8, background: "#000" },
  downloadRow: { margin: "8px 0 0", textAlign: "right" },
  download: { fontSize: 13, color: "#38bdf8" },
};
