// ============================================================
// WebSources.tsx — List of web sources found by Research Agent
// ============================================================

import styles from "./WebSources.module.css";

interface Source {
  title: string;
  url: string;
}

interface Props {
  sources: Source[];
}

export default function WebSources({ sources }: Props) {
  if (sources.length === 0) {
    return <p className={styles.empty}>Waiting for research agent…</p>;
  }

  return (
    <ul className={styles.list}>
      {sources.map((s, i) => (
        <li key={i} className={styles.item}>
          <span className={styles.badge}>Web {i + 1}</span>
          <div className={styles.info}>
            <p className={styles.title}>{s.title.slice(0, 60)}{s.title.length > 60 ? "…" : ""}</p>
            <a
              href={s.url}
              target="_blank"
              rel="noopener noreferrer"
              className={styles.url}
            >
              {s.url.slice(0, 50)}…
            </a>
          </div>
        </li>
      ))}
    </ul>
  );
}
