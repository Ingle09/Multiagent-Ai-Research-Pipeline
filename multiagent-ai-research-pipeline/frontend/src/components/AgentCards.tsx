// ============================================================
// AgentCards.tsx — 4 agent status cards (waiting/running/done)
// ============================================================

import styles from "./AgentCards.module.css";

type AgentStatus = "waiting" | "running" | "done";

interface AgentState {
  status: AgentStatus;
  secs: number;
}

interface Props {
  agents: Record<string, AgentState>;
}

const AGENT_META: Record<string, { icon: string; label: string }> = {
  "Research Agent": { icon: "🔍", label: "Research Agent" },
  "Writer Agent":   { icon: "✍️",  label: "Writer Agent" },
  "Reviewer Agent": { icon: "🔎", label: "Reviewer Agent" },
  "Citation Agent": { icon: "📎", label: "Citation Agent" },
};

export default function AgentCards({ agents }: Props) {
  return (
    <div className={styles.grid}>
      {Object.entries(AGENT_META).map(([key, { icon, label }]) => {
        const state = agents[key] ?? { status: "waiting", secs: 0 };
        return (
          <div
            key={key}
            className={`${styles.card} ${styles[state.status]}`}
          >
            <div className={styles.icon}>{icon}</div>
            <div className={styles.name}>{label}</div>
            <div className={styles.status}>
              {state.status === "waiting" && (
                <span className={styles.waiting}>Waiting…</span>
              )}
              {state.status === "running" && (
                <span className={styles.running}>
                  <span className={styles.spinner} /> Running…
                </span>
              )}
              {state.status === "done" && (
                <span className={styles.done}>
                  ✓ Done
                  <span className={styles.timing}>{state.secs}s</span>
                </span>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}
