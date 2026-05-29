// ============================================================
// MetricsRow.tsx — 5 metric tiles (web, doc, cite, issues, time)
// ============================================================

import styles from "./MetricsRow.module.css";

interface Props {
  webCount: number | null;
  docCount: number | null;
  citCount: number | null;
  issueCount: number | null;
  totalTime: number | null;
}

function Tile({ label, value }: { label: string; value: string | number | null }) {
  return (
    <div className={styles.tile}>
      <div className={styles.value}>{value ?? "—"}</div>
      <div className={styles.label}>{label}</div>
    </div>
  );
}

export default function MetricsRow({ webCount, docCount, citCount, issueCount, totalTime }: Props) {
  return (
    <div className={styles.row}>
      <Tile label="🌐 Web Results"  value={webCount} />
      <Tile label="📄 Doc Chunks"   value={docCount} />
      <Tile label="📎 Citations"    value={citCount} />
      <Tile label="🔧 Issues Fixed" value={issueCount} />
      <Tile label="⏱️ Total Time"   value={totalTime != null ? `${totalTime}s` : null} />
    </div>
  );
}
