// ============================================================
// Sidebar.tsx — Past sessions list with download buttons
// ============================================================

import { useState } from "react";
import { Session, downloadSessionMd, downloadSessionPdf } from "../api";
import styles from "./Sidebar.module.css";

interface Props {
  sessions: Session[];
}

export default function Sidebar({ sessions }: Props) {
  const [expanded, setExpanded] = useState<string | null>(null);
  const recent = [...sessions].reverse().slice(0, 8);

  return (
    <aside className={styles.sidebar}>
      <div className={styles.logo}>🤖 Research AI</div>

      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>📚 Past Sessions</h3>
        {recent.length === 0 ? (
          <p className={styles.empty}>No past sessions yet</p>
        ) : (
          <ul className={styles.list}>
            {recent.map((s) => (
              <li key={s.session_id} className={styles.item}>
                <button
                  className={styles.topicBtn}
                  onClick={() =>
                    setExpanded(expanded === s.session_id ? null : s.session_id)
                  }
                >
                  <span className={styles.topicText}>
                    📄 {s.topic.slice(0, 32)}{s.topic.length > 32 ? "…" : ""}
                  </span>
                  <span className={styles.chevron}>
                    {expanded === s.session_id ? "▲" : "▼"}
                  </span>
                </button>

                {expanded === s.session_id && (
                  <div className={styles.detail}>
                    <p className={styles.meta}>
                      📅 {s.timestamp.slice(0, 10)}
                    </p>
                    <p className={styles.meta}>
                      🌐 {s.web_results_count} web &nbsp;|&nbsp; 📎 {s.citations_count} citations
                    </p>
                    <div className={styles.dlRow}>
                      <button
                        className={styles.dlBtn}
                        onClick={() => downloadSessionMd(s.session_id)}
                      >
                        ⬇️ MD
                      </button>
                      <button
                        className={styles.dlBtn}
                        onClick={() => downloadSessionPdf(s.session_id)}
                      >
                        ⬇️ PDF
                      </button>
                    </div>
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className={styles.section}>
        <h3 className={styles.sectionTitle}>📁 RAG Documents</h3>
        <p className={styles.empty}>Drop PDFs or TXTs in /docs for richer reports</p>
      </section>
    </aside>
  );
}
