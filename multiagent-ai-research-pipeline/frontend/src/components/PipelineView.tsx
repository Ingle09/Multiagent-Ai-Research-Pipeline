// ============================================================
// PipelineView.tsx — Topic input + live pipeline progress + results
// ============================================================

import { useState, useRef, useCallback } from "react";
import ReactMarkdown from "react-markdown";
import {
  startRun,
  streamJob,
  checkTopic,
  getCachedReport,
  downloadMd,
  downloadPdf,
  downloadSessionMd,
  downloadSessionPdf,
  GuardrailError,
  GuardrailBlock,
  AgentEvent,
  DoneEvent,
  StreamEvent,
  Session,
  ObservabilityStats,
} from "../api";
import GuardrailPopup from "./GuardrailPopup";
import AgentCards from "./AgentCards";
import MetricsRow from "./MetricsRow";
import TimingsChart from "./TimingsChart";
import WebSources from "./WebSources";
import styles from "./PipelineView.module.css";

interface Props {
  onDone: () => void;
}

type AgentStatus = "waiting" | "running" | "done";
interface AgentState { status: AgentStatus; secs: number; }

const AGENT_ORDER = ["Research Agent", "Writer Agent", "Reviewer Agent", "Citation Agent"];
const initialAgents = (): Record<string, AgentState> =>
  Object.fromEntries(AGENT_ORDER.map((a) => [a, { status: "waiting", secs: 0 }]));

interface CachedView { session: Session; report: string; }

// ── Observability Panel ───────────────────────────────────────
function ObservabilityPanel({ obs }: { obs: ObservabilityStats }) {
  return (
    <div className={styles.obsBox}>
      <h3>🔭 LLM Observability</h3>
      <div className={styles.obsSummary}>
        <div className={styles.obsTile}><span className={styles.obsVal}>{obs.total_llm_calls}</span><span className={styles.obsLbl}>LLM Calls</span></div>
        <div className={styles.obsTile}><span className={styles.obsVal}>{obs.total_tokens.toLocaleString()}</span><span className={styles.obsLbl}>Total Tokens</span></div>
        <div className={styles.obsTile}><span className={styles.obsVal}>{obs.total_latency_s}s</span><span className={styles.obsLbl}>Total Latency</span></div>
        <div className={styles.obsTile}><span className={styles.obsVal} style={{ color: obs.total_failures > 0 ? "#dc2626" : "#059669" }}>{obs.total_failures}</span><span className={styles.obsLbl}>Failures</span></div>
      </div>
      <h4 className={styles.obsSubtitle}>Per-Agent Breakdown</h4>
      <table className={styles.obsTable}>
        <thead><tr><th>Agent</th><th>Calls</th><th>Tokens</th><th>Latency</th><th>Failures</th></tr></thead>
        <tbody>
          {Object.entries(obs.per_agent).map(([agent, s]) => (
            <tr key={agent}>
              <td>{agent}</td><td>{s.calls}</td>
              <td>{s.total_tokens.toLocaleString()}</td>
              <td>{s.total_latency_s}s</td>
              <td style={{ color: s.failures > 0 ? "#dc2626" : "#059669" }}>{s.failures}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── Main Component ────────────────────────────────────────────
export default function PipelineView({ onDone }: Props) {
  const [topic, setTopic]           = useState("");
  const [running, setRunning]       = useState(false);
  const [checking, setChecking]     = useState(false);
  const [error, setError]           = useState<string | null>(null);
  const [guardrailBlock, setGuardrailBlock] = useState<GuardrailBlock | null>(null);

  const [cachePrompt, setCachePrompt] = useState<{ match: "exact"|"similar"; session: Session } | null>(null);
  const [cachedView, setCachedView]   = useState<CachedView | null>(null);
  const [agents, setAgents]           = useState<Record<string, AgentState>>(initialAgents());
  const [webCount, setWebCount]       = useState<number | null>(null);
  const [docCount, setDocCount]       = useState<number | null>(null);
  const [citCount, setCitCount]       = useState<number | null>(null);
  const [issueCount, setIssueCount]   = useState<number | null>(null);
  const [totalTime, setTotalTime]     = useState<number | null>(null);
  const [log, setLog]                 = useState<string[]>([]);
  const [webSources, setWebSources]   = useState<{ title: string; url: string }[]>([]);
  const [result, setResult]           = useState<DoneEvent | null>(null);
  const [jobId, setJobId]             = useState<string | null>(null);
  const [activeTab, setActiveTab]     = useState<"report"|"timings"|"observability">("report");
  const cleanupRef = useRef<(() => void) | null>(null);

  const resetState = () => {
    setAgents(initialAgents());
    setWebCount(null); setDocCount(null); setCitCount(null);
    setIssueCount(null); setTotalTime(null);
    setLog([]); setWebSources([]);
    setResult(null); setJobId(null);
    setError(null); setGuardrailBlock(null);
    setActiveTab("report");
    setCachedView(null); setCachePrompt(null);
  };

  const handleEvent = useCallback((event: StreamEvent) => {
    if (event.type === "agent_done") {
      const e = event as AgentEvent;
      setAgents((prev) => ({ ...prev, [e.agent]: { status: "done", secs: e.secs } }));
      const idx = AGENT_ORDER.indexOf(e.agent);
      if (idx >= 0 && idx + 1 < AGENT_ORDER.length)
        setAgents((prev) => ({ ...prev, [AGENT_ORDER[idx + 1]]: { status: "running", secs: 0 } }));
      if (e.agent === "Research Agent") { setWebCount(e.web_results); setDocCount(e.rag_results); setWebSources(e.web_sources); }
      if (e.agent === "Reviewer Agent") setIssueCount(e.review_notes);
      if (e.agent === "Citation Agent") setCitCount(e.citations);
      setLog(e.log);
    }
    if (event.type === "done") {
      const e = event as DoneEvent;
      setResult(e); setTotalTime(e.timings["Total"] ?? null);
      setCitCount(e.citations_count); setIssueCount(e.issues_fixed);
      setRunning(false); onDone();
    }
    if (event.type === "error") {
      const e = event as any;
      // ── Guardrail block → popup; everything else → inline error ──
      if (e.guardrail_block) {
        setGuardrailBlock(e.guardrail_block as GuardrailBlock);
      } else {
        setError(e.message ?? "An unexpected error occurred.");
      }
      setRunning(false);
    }
  }, [onDone]);

  const startPipeline = async (topicStr: string) => {
    cleanupRef.current?.();
    resetState();
    setRunning(true);
    setAgents((prev) => ({ ...prev, "Research Agent": { status: "running", secs: 0 } }));
    try {
      const id = await startRun(topicStr.trim());
      setJobId(id);
      cleanupRef.current = streamJob(id, handleEvent, () => setRunning(false));
    } catch (e) {
      setRunning(false);
      // ── GuardrailError → popup ────────────────────────────
      if (e instanceof GuardrailError) {
        setGuardrailBlock(e.guardrailBlock);
      } else {
        setError(e instanceof Error ? e.message : "Failed to start pipeline");
      }
    }
  };

  const loadCached = async (session: Session) => {
    setCachePrompt(null);
    try {
      const data = await getCachedReport(session.session_id);
      setCachedView(data); onDone();
    } catch {
      setError("Could not load cached report. Running fresh pipeline instead.");
      await startPipeline(topic);
    }
  };

  const handleRun = async () => {
    if (!topic.trim() || running || checking) return;
    setChecking(true); setCachePrompt(null); setCachedView(null);
    setError(null); setGuardrailBlock(null);
    try {
      const check = await checkTopic(topic.trim());
      if (check.match === "exact" && check.session)   { setCachePrompt({ match: "exact",   session: check.session }); setChecking(false); return; }
      if (check.match === "similar" && check.session) { setCachePrompt({ match: "similar", session: check.session }); setChecking(false); return; }
    } catch { /* run normally */ }
    setChecking(false);
    await startPipeline(topic);
  };

  const showProgress = running || result !== null || error !== null;

  return (
    <div className={styles.container}>

      {/* ── Guardrail Popup (modal overlay) ────────────────── */}
      {guardrailBlock && (
        <GuardrailPopup
          block={guardrailBlock}
          onClose={() => { setGuardrailBlock(null); setRunning(false); }}
        />
      )}

      {/* Topic input */}
      <div className={styles.inputRow}>
        <input
          type="text"
          placeholder="e.g. Future of Electric Vehicles 2026"
          value={topic}
          onChange={(e) => { setTopic(e.target.value); setCachePrompt(null); setCachedView(null); }}
          onKeyDown={(e) => e.key === "Enter" && handleRun()}
          disabled={running || checking}
        />
        <button
          className={styles.runBtn}
          onClick={handleRun}
          disabled={running || checking || !topic.trim()}
        >
          {checking ? "🔍 Checking…" : running ? "⏳ Running…" : "🚀 Run Research"}
        </button>
      </div>

      {/* Cache confirmation dialog */}
      {cachePrompt && (
        <div className={styles.cacheBox}>
          <div className={styles.cacheIcon}>{cachePrompt.match === "exact" ? "✅" : "🔍"}</div>
          <div className={styles.cacheInfo}>
            <p className={styles.cacheTitle}>
              {cachePrompt.match === "exact" ? "This exact topic was already researched!" : "A similar topic was found in past sessions:"}
            </p>
            <p className={styles.cacheTopic}>📄 {cachePrompt.session.topic}</p>
            <p className={styles.cacheMeta}>
              📅 {cachePrompt.session.timestamp.slice(0, 10)} &nbsp;|&nbsp;
              🌐 {cachePrompt.session.web_results_count} web &nbsp;|&nbsp;
              📎 {cachePrompt.session.citations_count} citations
            </p>
          </div>
          <div className={styles.cacheActions}>
            <button className={styles.cacheUseBtn}   onClick={() => loadCached(cachePrompt.session)}>📂 Use Cached Report</button>
            <button className={styles.cacheFreshBtn} onClick={() => { setCachePrompt(null); startPipeline(topic); }}>🔄 Run Fresh</button>
          </div>
        </div>
      )}

      {error && <div className={styles.errorBox}>❌ {error}</div>}

      {/* Cached report view */}
      {cachedView && (
        <>
          <hr className="divider" />
          <div className={styles.cachedBanner}>
            📂 Loaded from cache — {cachedView.session.topic} ({cachedView.session.timestamp.slice(0, 10)})
          </div>
          <div className={styles.tabs}><button className={styles.tabActive}>📄 Report</button></div>
          <div className={styles.reportBox}>
            <ReactMarkdown>{cachedView.report}</ReactMarkdown>
            <div className={styles.dlRow}>
              <button className={styles.dlBtn} onClick={() => downloadSessionMd(cachedView.session.session_id)}>⬇️ Download Markdown</button>
              <button className={styles.dlBtn} onClick={() => downloadSessionPdf(cachedView.session.session_id)}>⬇️ Download PDF</button>
            </div>
          </div>
        </>
      )}

      {/* Live pipeline progress */}
      {showProgress && (
        <>
          <hr className="divider" />
          <h2 className={styles.sectionTitle}>🔄 Pipeline Progress</h2>
          <AgentCards agents={agents} />
          <hr className="divider" />
          <MetricsRow webCount={webCount} docCount={docCount} citCount={citCount} issueCount={issueCount} totalTime={totalTime} />
          <hr className="divider" />
          <div className={styles.logRow}>
            <div className={styles.logBox}>
              <h3>📋 Agent Log</h3>
              <pre className={styles.logPre}>{log.length > 0 ? log.join("\n") : "Waiting for agents…"}</pre>
            </div>
            <div className={styles.sourcesBox}>
              <h3>🌐 Web Sources</h3>
              <WebSources sources={webSources} />
            </div>
          </div>
        </>
      )}

      {/* Final result */}
      {result && (
        <>
          <hr className="divider" />
          <div className={styles.successBanner}>✅ Pipeline complete in {result.timings["Total"]}s!</div>
          <div className={styles.tabs}>
            <button className={activeTab === "report"  ? styles.tabActive : styles.tab} onClick={() => setActiveTab("report")}>📄 Report</button>
            <button className={activeTab === "timings" ? styles.tabActive : styles.tab} onClick={() => setActiveTab("timings")}>📊 Timings</button>
            {result.observability && (
              <button className={activeTab === "observability" ? styles.tabActive : styles.tab} onClick={() => setActiveTab("observability")}>🔭 Observability</button>
            )}
          </div>
          {activeTab === "report" && (
            <div className={styles.reportBox}>
              <ReactMarkdown>{result.report}</ReactMarkdown>
              <div className={styles.dlRow}>
                <button className={styles.dlBtn} onClick={() => jobId && downloadMd(jobId)}>⬇️ Download Markdown</button>
                <button className={styles.dlBtn} onClick={() => jobId && downloadPdf(jobId)}>⬇️ Download PDF</button>
              </div>
            </div>
          )}
          {activeTab === "timings" && (
            <div className={styles.timingsBox}>
              <h3>⏱️ Agent Timing Breakdown</h3>
              <TimingsChart timings={result.timings} />
            </div>
          )}
          {activeTab === "observability" && result.observability && (
            <ObservabilityPanel obs={result.observability} />
          )}
        </>
      )}
    </div>
  );
}
