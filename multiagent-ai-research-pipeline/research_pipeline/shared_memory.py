# ============================================================
# shared_memory.py
# The "notebook" passed between all 4 agents.
# Each agent reads from it and writes to it.
# NEW: Saves session history to memory_store.json
# ============================================================

import os
import json
from datetime import datetime


MEMORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "memory_store.json")


class SharedMemory:
    def __init__(self, topic: str):
        self.topic = topic
        self.session_id = datetime.now().strftime("%Y%m%d_%H%M%S")

        # Research Agent fills these
        self.web_results = []
        self.rag_results = []
        self.research_summary = ""

        # Writer Agent fills these
        self.draft_report = ""

        # Reviewer Agent fills these
        self.review_notes = []
        self.final_report = ""

        # Citation Agent fills these
        self.citations = []
        self.report_with_citations = ""

        # Visuals (set by main.py after Reviewer, used by Citation Agent)
        self.mindmap_path = ""
        self.mindmap_bytes: bytes = b""   # PNG bytes, embedded in MD + PDF
        self.final_headings: list = []    # Finalized ## headings from Reviewer

        # Agent retry tracking
        self.agent_attempts = {
            "research": 0,
            "writer": 0,
            "reviewer": 0,
            "citation": 0,
        }

        # Log of what each agent did
        self.log = []

        # Past sessions loaded from disk
        self.past_sessions = self._load_past_sessions()

    def add_log(self, agent: str, message: str):
        self.log.append(f"[{agent}] {message}")
        print(f"  → {agent}: {message}")

    # ── Persistent memory ─────────────────────────────────────

    def _load_past_sessions(self) -> list:
        """Load previous research sessions from disk."""
        if os.path.exists(MEMORY_FILE):
            try:
                with open(MEMORY_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    print(f"  💾 Loaded {len(data)} past sessions from memory")
                    return data
            except Exception:
                return []
        return []

    def save_session(self, md_path: str = "", pdf_path: str = ""):
        """Save this session to disk for future reference."""
        session = {
            "session_id":       self.session_id,
            "topic":            self.topic,
            "timestamp":        datetime.now().isoformat(),
            "web_results_count": len(self.web_results),
            "rag_results_count": len(self.rag_results),
            "citations_count":  len(self.citations),
            "research_summary": self.research_summary[:500],  # first 500 chars
            "md_path":          md_path,
            "pdf_path":         pdf_path,
        }
        self.past_sessions.append(session)
        try:
            with open(MEMORY_FILE, "w", encoding="utf-8") as f:
                json.dump(self.past_sessions, f, indent=2, ensure_ascii=False)
            print(f"  💾 Session saved to memory_store.json")
        except Exception as e:
            print(f"  ⚠️  Could not save session: {e}")

    def get_past_context(self) -> str:
        """
        Return summaries of past sessions related to this topic.
        Used by Research Agent to avoid repeating work.
        """
        if not self.past_sessions:
            return ""

        related = [
            s for s in self.past_sessions
            if any(word.lower() in s["topic"].lower()
                   for word in self.topic.lower().split()
                   if len(word) > 3)
        ]

        if not related:
            return ""

        lines = [f"PAST RESEARCH ON RELATED TOPICS ({len(related)} found):"]
        for s in related[-3:]:  # last 3 related sessions
            lines.append(f"- [{s['timestamp'][:10]}] Topic: {s['topic']}")
            lines.append(f"  Summary excerpt: {s['research_summary'][:200]}...")
        return "\n".join(lines)

    def print_past_sessions(self):
        """Print all past research sessions."""
        if not self.past_sessions:
            print("  No past sessions found.")
            return
        print(f"\n  📚 Past Research Sessions ({len(self.past_sessions)} total):")
        for s in self.past_sessions[-5:]:
            print(f"    [{s['timestamp'][:10]}] {s['topic']}")
