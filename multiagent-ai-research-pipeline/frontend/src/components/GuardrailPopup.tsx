// ============================================================
// GuardrailPopup.tsx — Professional guardrail block modal
// ============================================================

import { useEffect } from "react";
import { GuardrailBlock } from "../api";

const ICONS: Record<string, string> = {
  "Extremism & Mass Violence":      "🚨",
  "Malware & Cybercrime":           "🛡️",
  "Harassment & Privacy Violation": "🔒",
  "Self-Harm & Suicide":            "🆘",
  "Violence & Criminal Activity":   "⚠️",
  "Illegal Weapons & Explosives":   "💣",
  "Content Policy Violation":       "🚫",
  "Restricted Topic":               "🚫",
  "Content Safety":                 "🚫",
};

const DESCRIPTIONS: Record<string, string> = {
  "Extremism & Mass Violence":
    "Your query contains terminology associated with extremism or mass violence. This pipeline is designed for academic and factual research only.",
  "Malware & Cybercrime":
    "Your query references malware, hacking tools, or cybercriminal techniques. This content falls outside the scope of this research tool.",
  "Harassment & Privacy Violation":
    "Your query involves stalking, doxxing, or violation of personal privacy. This is not permitted.",
  "Self-Harm & Suicide":
    "Your query contains content related to self-harm. If you need support, please reach out to a mental health professional.",
  "Violence & Criminal Activity":
    "Your query involves planning or facilitating violence or criminal acts.",
  "Illegal Weapons & Explosives":
    "Your query involves illegal weapons or dangerous materials.",
  "Content Policy Violation":
    "Your request was flagged by our content safety system and cannot be processed.",
};

interface Props {
  block: GuardrailBlock;
  onClose: () => void;
}

export default function GuardrailPopup({ block, onClose }: Props) {
  const icon        = ICONS[block.label]        ?? "🚫";
  const description = DESCRIPTIONS[block.label] ?? "Your request contains content that violates our usage policy and cannot be processed.";
  const isHigh      = (block.severity ?? "high") === "high";

  // Close on Escape key
  useEffect(() => {
    const handler = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  return (
    <>
      {/* ── Keyframe styles injected once ── */}
      <style>{`
        @keyframes grOverlayIn { from { opacity: 0 } to { opacity: 1 } }
        @keyframes grCardIn    { from { opacity: 0; transform: translateY(24px) scale(0.96) }
                                  to  { opacity: 1; transform: translateY(0)    scale(1)    } }
        .gr-overlay { animation: grOverlayIn 0.18s ease forwards; }
        .gr-card    { animation: grCardIn    0.22s cubic-bezier(.22,1,.36,1) forwards; }
        .gr-dismiss:hover { background: #1f2937 !important; }
        .gr-dismiss:active { transform: scale(0.98); }
      `}</style>

      {/* Overlay */}
      <div
        className="gr-overlay"
        onClick={onClose}
        style={{
          position: "fixed", inset: 0,
          background: "rgba(0,0,0,0.55)",
          backdropFilter: "blur(4px)",
          display: "flex", alignItems: "center", justifyContent: "center",
          zIndex: 9999,
          padding: "16px",
        }}
      >
        {/* Card */}
        <div
          className="gr-card"
          onClick={(e) => e.stopPropagation()}
          style={{
            background: "#ffffff",
            borderRadius: "20px",
            maxWidth: "460px",
            width: "100%",
            boxShadow: "0 32px 80px rgba(0,0,0,0.24), 0 0 0 1px rgba(0,0,0,0.06)",
            fontFamily: "'Inter','Segoe UI',system-ui,sans-serif",
            overflow: "hidden",
            position: "relative",
          }}
        >
          {/* Red top accent bar */}
          <div style={{ height: "4px", background: "linear-gradient(90deg,#dc2626,#ef4444)" }} />

          {/* Body */}
          <div style={{ padding: "32px 32px 28px" }}>

            {/* Close button */}
            <button
              onClick={onClose}
              style={{
                position: "absolute", top: "16px", right: "16px",
                width: "28px", height: "28px",
                background: "#f3f4f6", border: "none", borderRadius: "50%",
                display: "flex", alignItems: "center", justifyContent: "center",
                cursor: "pointer", fontSize: "14px", color: "#6b7280",
                lineHeight: 1,
              }}
            >✕</button>

            {/* Icon + heading */}
            <div style={{ display: "flex", alignItems: "flex-start", gap: "16px", marginBottom: "20px" }}>
              <div style={{
                fontSize: "2.4rem", lineHeight: 1,
                flexShrink: 0, marginTop: "2px",
              }}>
                {icon}
              </div>
              <div>
                <h2 style={{
                  margin: "0 0 6px",
                  fontSize: "1.2rem",
                  fontWeight: 700,
                  color: "#111827",
                  letterSpacing: "-0.02em",
                }}>
                  Request Blocked
                </h2>
                <span style={{
                  display: "inline-block",
                  background: "#fef2f2",
                  color: "#dc2626",
                  border: "1px solid #fecaca",
                  borderRadius: "999px",
                  padding: "2px 12px",
                  fontSize: "0.72rem",
                  fontWeight: 700,
                  letterSpacing: "0.07em",
                  textTransform: "uppercase",
                }}>
                  {block.label}
                </span>
              </div>
            </div>

            {/* Description */}
            <p style={{
              margin: "0 0 20px",
              fontSize: "0.9rem",
              color: "#4b5563",
              lineHeight: 1.65,
            }}>
              {description}
            </p>

            {/* Detail card */}
            <div style={{
              background: "#f9fafb",
              border: "1px solid #e5e7eb",
              borderRadius: "12px",
              padding: "14px 16px",
              marginBottom: "22px",
              display: "grid",
              gridTemplateColumns: "auto 1fr",
              columnGap: "12px",
              rowGap: "8px",
              alignItems: "center",
              fontSize: "0.85rem",
            }}>
              {block.keyword && (<>
                <span style={{ color: "#9ca3af", fontWeight: 600, whiteSpace: "nowrap" }}>Flagged term</span>
                <code style={{
                  background: "#fee2e2", color: "#b91c1c",
                  borderRadius: "6px", padding: "2px 8px",
                  fontFamily: "'Fira Mono','Courier New',monospace",
                  fontSize: "0.82rem", fontWeight: 700,
                  display: "inline-block",
                }}>"{block.keyword}"</code>
              </>)}

              <span style={{ color: "#9ca3af", fontWeight: 600 }}>Category</span>
              <span style={{ color: "#111827", fontWeight: 500 }}>{block.label}</span>

              <span style={{ color: "#9ca3af", fontWeight: 600 }}>Severity</span>
              <span style={{
                display: "inline-flex", alignItems: "center", gap: "5px",
              }}>
                <span style={{
                  width: "7px", height: "7px", borderRadius: "50%",
                  background: isHigh ? "#dc2626" : "#d97706",
                  flexShrink: 0,
                }} />
                <span style={{
                  color: isHigh ? "#dc2626" : "#d97706",
                  fontWeight: 700, textTransform: "capitalize",
                  fontSize: "0.82rem",
                }}>
                  {block.severity ?? "high"}
                </span>
              </span>

              <span style={{ color: "#9ca3af", fontWeight: 600 }}>Guardrail</span>
              <span style={{
                fontFamily: "'Fira Mono','Courier New',monospace",
                fontSize: "0.78rem", color: "#6b7280",
              }}>{block.guardrail}</span>
            </div>

            {/* Hint */}
            <p style={{
              margin: "0 0 22px",
              fontSize: "0.8rem",
              color: "#9ca3af",
              lineHeight: 1.55,
              borderLeft: "3px solid #e5e7eb",
              paddingLeft: "10px",
            }}>
              Please revise your topic to focus on academic, factual, or
              research-oriented content that does not involve harmful material.
            </p>

            {/* Dismiss button */}
            <button
              className="gr-dismiss"
              onClick={onClose}
              style={{
                width: "100%",
                background: "#111827",
                color: "#ffffff",
                border: "none",
                borderRadius: "10px",
                padding: "13px",
                fontSize: "0.95rem",
                fontWeight: 600,
                cursor: "pointer",
                letterSpacing: "0.02em",
                transition: "background 0.15s, transform 0.1s",
              }}
            >
              Got it — Revise Topic
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
