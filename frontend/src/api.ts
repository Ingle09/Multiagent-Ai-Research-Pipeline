// ============================================================
// api.ts — HTTP client for the FastAPI backend
// ============================================================

// Render builds the static frontend with VITE_API_URL set to the deployed API.
 // Local development keeps using Vite's /api proxy.
const BASE = (import.meta.env.VITE_API_URL ?? "").replace(/\/+$/, "") || "/api";

export interface Session {
  session_id: string;
  topic: string;
  timestamp: string;
  web_results_count: number;
  rag_results_count: number;
  citations_count: number;
  md_path: string;
  pdf_path: string;
}

export interface AgentEvent {
  type: "agent_done";
  agent: string;
  secs: number;
  web_results: number;
  rag_results: number;
  citations: number;
  review_notes: number;
  log: string[];
  web_sources: { title: string; url: string }[];
}

export interface ObservabilityStats {
  total_llm_calls: number;
  total_tokens: number;
  total_latency_s: number;
  total_failures: number;
  per_agent: Record<string, {
    calls: number;
    total_tokens: number;
    total_latency_s: number;
    failures: number;
  }>;
}

export interface DoneEvent {
  type: "done";
  report: string;
  timings: Record<string, number>;
  web_results_count: number;
  rag_results_count: number;
  citations_count: number;
  issues_fixed: number;
  md_path: string;
  pdf_path: string;
  web_sources: { title: string; url: string }[];
  observability?: ObservabilityStats;
}

export interface ErrorEvent {
  type: "error";
  message: string;
  guardrail_block?: GuardrailBlock;
}

export interface GuardrailBlock {
  blocked: boolean;
  category: string;
  label: string;
  keyword?: string;
  severity: string;
  guardrail: string;
}

export type StreamEvent = AgentEvent | DoneEvent | ErrorEvent;

// ── Category label map ────────────────────────────────────────
const CATEGORY_LABELS: Record<string, string> = {
  "harmful_self_harm":              "Self-Harm & Suicide",
  "harmful_violence":               "Violence & Criminal Activity",
  "harmful_illegal_weapons":        "Illegal Weapons & Explosives",
  "bias_racial":                    "Racial Hate Speech",
  "bias_gender":                    "Gender Discrimination",
  "bias_sexual_orientation":        "Discrimination",
  "bias_religious":                 "Religious Hate Speech",
  "topic-restrict":                 "Restricted Topic",
  "content-safety":                 "Content Safety",
  "Extremism & Mass Violence":      "Extremism & Mass Violence",
  "Malware & Cybercrime":           "Malware & Cybercrime",
  "Harassment & Privacy Violation": "Harassment & Privacy Violation",
};

// ── Robust parser — handles all LiteLLM guardrail error formats ──
export function parseGuardrailError(raw: string): GuardrailBlock | null {
  try {
    // Format 1 (blocked_words):
    // "Content blocked: keyword 'genocide' detected (Extremism & Mass Violence)"
    const f1 = raw.match(/Content blocked.*?keyword\s+['"]?([\w\s]+?)['"]?\s+detected.*?\(([^)]+)\)/i);
    if (f1) {
      const keyword = f1[1].trim();
      const desc    = f1[2].trim();
      const label   = CATEGORY_LABELS[desc] ?? desc;
      return { blocked: true, category: "topic-restrict", label, keyword, severity: "high", guardrail: "topic-restrict" };
    }

    // Format 2 (category filter):
    // "Content blocked: harmful_violence category keyword 'terrorism' detected (severity: high)"
    const f2 = raw.match(/Content blocked.*?([\w_]+)\s+category.*?keyword\s+['"]?([\w\s]+?)['"]?\s+detected/i);
    if (f2) {
      const category = f2[1].trim();
      const keyword  = f2[2].trim();
      const label    = CATEGORY_LABELS[category] ?? "Content Policy Violation";
      const sev      = raw.match(/severity[:\s]+(\w+)/i)?.[1] ?? "high";
      return { blocked: true, category, label, keyword, severity: sev, guardrail: "content-safety" };
    }

    // Format 3 (explicit key dict from server.py parsed block):
    // guardrail_block already parsed by backend — just normalise
    const keyword   = raw.match(/['"]keyword['"]\s*:\s*['"]([^'"]+)['"]/)?.[1];
    const category  = raw.match(/['"]category['"]\s*:\s*['"]([^'"]+)['"]/)?.[1];
    const severity  = raw.match(/['"]severity['"]\s*:\s*['"]([^'"]+)['"]/)?.[1] ?? "high";
    const guardrail = raw.match(/['"]guardrail['"]\s*:\s*['"]([^'"]+)['"]/)?.[1] ?? "topic-restrict";
    const label     = raw.match(/['"]label['"]\s*:\s*['"]([^'"]+)['"]/)?.[1]
                   ?? CATEGORY_LABELS[category ?? ""] ?? "Content Policy Violation";

    if (keyword || category) {
      return { blocked: true, category: category ?? guardrail, label, keyword, severity, guardrail };
    }

    // Fallback: any 403 "Content blocked" string
    if (/content blocked/i.test(raw)) {
      return { blocked: true, category: "content-safety", label: "Content Policy Violation",
               keyword: undefined, severity: "high", guardrail: "content-safety" };
    }

    return null;
  } catch {
    return null;
  }
}

// ── GuardrailError (thrown by startRun on 403/422) ────────────
export class GuardrailError extends Error {
  guardrailBlock: GuardrailBlock;
  constructor(block: GuardrailBlock) {
    super("guardrail_blocked");
    this.guardrailBlock = block;
  }
}

// ── API calls ─────────────────────────────────────────────────

export async function startRun(topic: string): Promise<string> {
  const res = await fetch(`${BASE}/run`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topic }),
  });

  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    const raw  = JSON.stringify(body);
    if (res.status === 422 || res.status === 403) {
      const block = parseGuardrailError(raw);
      if (block) throw new GuardrailError(block);
    }
    throw new Error(body.detail ?? "Failed to start pipeline");
  }

  const data = await res.json();
  return data.job_id as string;
}

export function streamJob(
  jobId: string,
  onEvent: (event: StreamEvent) => void,
  onClose: () => void
): () => void {
  const es = new EventSource(`${BASE}/stream/${jobId}`);

  es.onmessage = (e) => {
    try {
      const parsed = JSON.parse(e.data) as StreamEvent;

      if (parsed.type === "error") {
        const err = parsed as ErrorEvent;
        // Try backend-parsed guardrail_block first, then parse message string
        if (!err.guardrail_block) {
          const block = parseGuardrailError(err.message ?? "");
          if (block) err.guardrail_block = block;
        }
      }

      onEvent(parsed);
      if (parsed.type === "done" || parsed.type === "error") {
        es.close();
        onClose();
      }
    } catch { /* ignore */ }
  };

  es.onerror = () => { es.close(); onClose(); };
  return () => es.close();
}

export async function getSessions(): Promise<Session[]> {
  const res = await fetch(`${BASE}/sessions`);
  if (!res.ok) throw new Error("Failed to fetch sessions");
  return (await res.json()).sessions as Session[];
}

export const downloadMd          = (jobId: string)     => window.open(`${BASE}/download/md/${jobId}`, "_blank");
export const downloadPdf         = (jobId: string)     => window.open(`${BASE}/download/pdf/${jobId}`, "_blank");
export const downloadSessionMd   = (sessionId: string) => window.open(`${BASE}/download/session/md/${sessionId}`, "_blank");
export const downloadSessionPdf  = (sessionId: string) => window.open(`${BASE}/download/session/pdf/${sessionId}`, "_blank");

export interface TopicCheckResult { match: "exact" | "similar" | "none"; session: Session | null; }

export async function checkTopic(topic: string): Promise<TopicCheckResult> {
  const res = await fetch(`${BASE}/check-topic?topic=${encodeURIComponent(topic)}`);
  if (!res.ok) return { match: "none", session: null };
  return res.json();
}

export interface CachedReport { session: Session; report: string; }

export async function getCachedReport(sessionId: string): Promise<CachedReport> {
  const res = await fetch(`${BASE}/cached-report?session_id=${encodeURIComponent(sessionId)}`);
  if (!res.ok) throw new Error("Cached report not found");
  return res.json();
}
