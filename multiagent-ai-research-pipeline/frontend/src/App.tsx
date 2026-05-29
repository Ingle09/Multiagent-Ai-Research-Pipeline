// ============================================================
// App.tsx — Main application shell
// Layout: Sidebar (past sessions) + Main content area
// ============================================================

import { useState, useEffect, useCallback } from "react";
import Sidebar from "./components/Sidebar";
import PipelineView from "./components/PipelineView";
import { getSessions, Session } from "./api";
import styles from "./App.module.css";

export default function App() {
  const [sessions, setSessions] = useState<Session[]>([]);
  const [refreshTrigger, setRefreshTrigger] = useState(0);

  const fetchSessions = useCallback(async () => {
    try {
      const data = await getSessions();
      setSessions(data);
    } catch {
      // silently ignore — backend may not be ready yet
    }
  }, []);

  useEffect(() => {
    fetchSessions();
  }, [fetchSessions, refreshTrigger]);

  const onPipelineDone = () => {
    // Refresh sidebar after a run completes
    setRefreshTrigger((n) => n + 1);
  };

  return (
    <div className={styles.layout}>
      <Sidebar sessions={sessions} />
      <main className={styles.main}>
        <header className={styles.header}>
          <h1>🤖 AI Research Agent Pipeline</h1>
          <p>4 AI agents — Research → Write → Review → Cite</p>
        </header>
        <PipelineView onDone={onPipelineDone} />
      </main>
    </div>
  );
}
