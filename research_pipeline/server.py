# ============================================================
# server.py — FastAPI HTTP backend
#
# Run:  uvicorn server:app --reload --port 8000
# ============================================================

import os
import json
import asyncio
import time
from typing import AsyncGenerator

from fastapi import FastAPI, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from dotenv import load_dotenv

load_dotenv(override=True)

print("LITELLM_PROXY:", os.getenv("LITELLM_PROXY", "http://localhost:4000"))
print("LLM route: app -> LiteLLM Proxy only (Groq key is used inside Docker)")

import main as pipeline
import observability
from rag_setup import build_rag
from shared_memory import MEMORY_FILE

app = FastAPI(title="AI Research Pipeline API", version="1.0.0")

# ── CORS: allow the TypeScript dev server ────────────────────
# Keep local development origins and add the explicitly configured deployed UI.
_frontend_origin = os.getenv("FRONTEND_ORIGIN", "").strip().rstrip("/")
_allowed_origins = ["http://localhost:5173", "http://localhost:3000"]
if _frontend_origin and _frontend_origin not in _allowed_origins:
    _allowed_origins.append(_frontend_origin)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── Global RAG store (built once at startup) ─────────────────
_vector_store = None


# ── Guardrail error parser ────────────────────────────────────

# Maps LiteLLM guardrail category keys → human-readable labels
_CATEGORY_LABELS = {
    "harmful_self_harm":        "Self-Harm & Suicide",
    "harmful_violence":         "Violence & Criminal Activity",
    "harmful_illegal_weapons":  "Illegal Weapons & Explosives",
    "bias_racial":              "Racial Hate Speech",
    "bias_gender":              "Gender Discrimination",
    "bias_sexual_orientation":  "Discrimination",
    "bias_religious":           "Religious Hate Speech",
    "topic-restrict":           "Restricted Topic",
    "content-safety":           "Content Safety",
}

def _parse_guardrail_error(error_str: str) -> dict | None:
    """
    Parse ANY LiteLLM 403 guardrail error string into a clean dict.
    Handles both old format (with explicit keys) and new blocked_words format:
      "Content blocked: keyword 'genocide' detected (Extremism & Mass Violence)"
    Returns None if the error is not a guardrail block.
    """
    try:
        import re

        s = error_str  # work on full string — don't restrict to inner {}

        # ── Format 1: blocked_words format (no explicit keys) ────────
        # "Content blocked: keyword 'genocide' detected (Extremism & Mass Violence)"
        inline = re.search(
            r'Content blocked.*?keyword\s+[\'"](.*?)[\'"].*?detected.*?\(([^)]+)\)'
        )
        if inline:
            keyword     = inline.group(1).strip()
            description = inline.group(2).strip()
            label       = _CATEGORY_LABELS.get(description, description or "Content Policy Violation")
            return {
                "blocked":   True,
                "category":  "topic-restrict",
                "label":     label,
                "keyword":   keyword,
                "severity":  "high",
                "guardrail": "topic-restrict",
            }

        # ── Format 2: self-harm category format ───────────────────────
        # "Content blocked: harmful_self_harm category keyword ... detected"
        category_inline = re.search(
            r"Content blocked.*?(\w+)\s+category",
            s, re.IGNORECASE
        )

        # ── Format 3: explicit key=value pairs in nested dict ─────────
        category_match = re.search(r'[\'"]category[\'"]\s*:?\s*[\'"](\w+)[\'"]', s)
        keyword_match = re.search(r'[\'"]keyword[\'"]\s*:?\s*[\'"]([^\'"]*)[\'"]', s)
        severity_match = re.search(r'[\'"]severity[\'"]\s*:?\s*[\'"](\w+)[\'"]', s)
        guardrail_match = re.search(r'[\'"]guardrail_name[\'"]\s*:?\s*[\'"]([^\'"]*)[\'"]', s)

        category  = category_match.group(2)  if category_match  else (
                    category_inline.group(1) if category_inline else None)
        keyword   = keyword_match.group(2)   if keyword_match   else None
        severity  = severity_match.group(2)  if severity_match  else "high"
        guardrail = guardrail_match.group(2) if guardrail_match else "content-safety"

        if not category and not keyword:
            # Last resort: any "Content blocked" string
            if "Content blocked" in s or "content blocked" in s.lower():
                return {
                    "blocked":   True,
                    "category":  "content-safety",
                    "label":     "Content Policy Violation",
                    "keyword":   None,
                    "severity":  "high",
                    "guardrail": "content-safety",
                }
            return None

        label = _CATEGORY_LABELS.get(category or guardrail, "Content Policy Violation")

        return {
            "blocked":   True,
            "category":  category or guardrail,
            "label":     label,
            "keyword":   keyword,
            "severity":  severity,
            "guardrail": guardrail,
        }

    except Exception:
        return None


def _friendly_guardrail_message(parsed: dict) -> str:
    """Build a clean, professional user-facing message from a parsed guardrail block."""
    label    = parsed.get("label", "Content Policy")
    keyword  = parsed.get("keyword", "")
    severity = parsed.get("severity", "high").capitalize()

    lines = [
        f"🚫  Request Blocked — {label}",
        "",
        "Your request contains content that violates our usage policy and cannot be processed.",
    ]

    if keyword:
        lines.append(f"Flagged term: \"{keyword}\"")

    lines += [
        f"Severity: {severity}",
        f"Policy category: {label}",
        "",
        "Please revise your topic to focus on academic, factual, or research-oriented content.",
    ]

    return "\n".join(lines)


@app.on_event("startup")
async def startup_event():
    global _vector_store
    from llm_client import ensure_proxy_ready

    ensure_proxy_ready()
    print("📚 Building RAG store at startup...")
    loop = asyncio.get_event_loop()
    _vector_store = await loop.run_in_executor(None, build_rag)
    print("✅ RAG store ready")


# ── In-memory job store ───────────────────────────────────────
_jobs: dict = {}


# ── Models ────────────────────────────────────────────────────

class RunRequest(BaseModel):
    topic: str


# ── Endpoints ─────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok", "rag_ready": _vector_store is not None}


@app.get("/check-topic")
def check_topic(topic: str):
    """
    Check if a similar topic was already researched.
    Returns: { match: "exact"|"similar"|"none", session: {...} | null }
    """
    if not os.path.exists(MEMORY_FILE):
        return {"match": "none", "session": None}

    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            sessions = json.load(f)
    except Exception:
        return {"match": "none", "session": None}

    topic_lower = topic.strip().lower()
    topic_words = [w for w in topic_lower.split() if len(w) > 3]

    exact_match = None
    similar_match = None
    best_score = 0

    for s in reversed(sessions):  # most recent first
        s_topic_lower = s["topic"].strip().lower()

        if s_topic_lower == topic_lower:
            exact_match = s
            break

        s_words = [w for w in s_topic_lower.split() if len(w) > 3]
        if topic_words and s_words:
            overlap = len(set(topic_words) & set(s_words))
            score = overlap / max(len(topic_words), len(s_words))
            if score >= 0.6 and score > best_score:
                best_score = score
                similar_match = s

    if exact_match:
        md_ok  = bool(exact_match.get("md_path")  and os.path.exists(exact_match["md_path"]))
        pdf_ok = bool(exact_match.get("pdf_path") and os.path.exists(exact_match["pdf_path"]))
        if md_ok or pdf_ok:
            return {"match": "exact", "session": exact_match}

    if similar_match:
        md_ok  = bool(similar_match.get("md_path")  and os.path.exists(similar_match["md_path"]))
        pdf_ok = bool(similar_match.get("pdf_path") and os.path.exists(similar_match["pdf_path"]))
        if md_ok or pdf_ok:
            return {"match": "similar", "session": similar_match}

    return {"match": "none", "session": None}


@app.get("/cached-report")
def get_cached_report(session_id: str):
    """Return the full markdown report for a past session."""
    if not os.path.exists(MEMORY_FILE):
        raise HTTPException(status_code=404, detail="No sessions found")
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        sessions = json.load(f)
    session = next((s for s in sessions if s["session_id"] == session_id), None)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    md_path = session.get("md_path", "")
    if not md_path or not os.path.exists(md_path):
        raise HTTPException(status_code=404, detail="Report file not found")
    with open(md_path, "r", encoding="utf-8") as f:
        report = f.read()
    return {"session": session, "report": report}


@app.post("/run")
async def run_pipeline(req: RunRequest, background_tasks: BackgroundTasks):
    if not req.topic.strip():
        raise HTTPException(status_code=400, detail="Topic cannot be empty")

    job_id = f"job_{int(time.time() * 1000)}"
    _jobs[job_id] = {"status": "running", "events": [], "result": None, "error": None}

    background_tasks.add_task(_run_job, job_id, req.topic)
    return {"job_id": job_id}


async def _run_job(job_id: str, topic: str):
    job = _jobs[job_id]

    def on_agent_done(agent_name: str, secs: float, memory):
        event = {
            "type": "agent_done",
            "agent": agent_name,
            "secs": secs,
            "web_results": len(memory.web_results),
            "rag_results": len(memory.rag_results),
            "citations": len(memory.citations),
            "review_notes": len(memory.review_notes),
            "log": memory.log[-15:],
            "web_sources": [
                {"title": r["title"], "url": r["url"]}
                for r in memory.web_results
            ],
        }
        job["events"].append(event)

    try:
        loop = asyncio.get_event_loop()
        result = await loop.run_in_executor(
            None,
            lambda: pipeline.run(topic, on_agent_done=on_agent_done, vector_store=_vector_store),
        )

        memory  = result["memory"]
        timings = result["timings"]

        md_path = pdf_path = ""
        for entry in memory.log:
            if "Saved:" in entry and entry.strip().endswith(".md"):
                md_path = entry.split("Saved: ")[-1].strip()
            if "Saved:" in entry and entry.strip().endswith(".pdf"):
                pdf_path = entry.split("Saved: ")[-1].strip()

        print(f"  md_path:  {md_path}  exists={os.path.exists(md_path) if md_path else False}")
        print(f"  pdf_path: {pdf_path}  exists={os.path.exists(pdf_path) if pdf_path else False}")

        job["result"] = {
            "report": memory.report_with_citations or memory.final_report,
            "timings": timings,
            "web_results_count": len(memory.web_results),
            "rag_results_count": len(memory.rag_results),
            "citations_count": len(memory.citations),
            "issues_fixed": len(memory.review_notes),
            "md_path": md_path,
            "pdf_path": pdf_path,
            "web_sources": [
                {"title": r["title"], "url": r["url"]}
                for r in memory.web_results
            ],
            "observability": observability.get_session_summary(),
        }
        job["status"] = "done"

    except Exception as e:
        import traceback
        raw_error = str(e)

        # ── Parse guardrail 403 blocks into clean user messages ──
        if "403" in raw_error and ("Content blocked" in raw_error or "guardrail" in raw_error.lower()):
            parsed = _parse_guardrail_error(raw_error)
            if parsed:
                job["status"] = "error"
                job["error"]  = _friendly_guardrail_message(parsed)
                job["guardrail_block"] = parsed   # structured data for frontend
                return

        job["status"]    = "error"
        job["error"]     = raw_error
        job["traceback"] = traceback.format_exc()


@app.get("/status/{job_id}")
def get_status(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail="Job not found")
    job = _jobs[job_id]
    return {
        "job_id":          job_id,
        "status":          job["status"],
        "events":          job["events"],
        "result":          job.get("result"),
        "guardrail_block": job.get("guardrail_block"),  # present only on guardrail errors
    }


@app.get("/stream/{job_id}")
async def stream_job(job_id: str):
    if job_id not in _jobs:
        raise HTTPException(status_code=404, detail="Job not found")

    async def event_generator() -> AsyncGenerator[str, None]:
        sent = 0
        while True:
            job = _jobs[job_id]
            events = job["events"]

            while sent < len(events):
                data = json.dumps(events[sent])
                yield f"data: {data}\n\n"
                sent += 1

            if job["status"] == "done":
                result_data = json.dumps({"type": "done", **job["result"]})
                yield f"data: {result_data}\n\n"
                break
            elif job["status"] == "error":
                # Send guardrail block data if present
                err_payload = {
                    "type":    "error",
                    "message": job.get("error", "Unknown error"),
                }
                if job.get("guardrail_block"):
                    err_payload["guardrail_block"] = job["guardrail_block"]
                err_data = json.dumps(err_payload)
                yield f"data: {err_data}\n\n"
                break

            await asyncio.sleep(0.3)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.get("/sessions")
def get_sessions():
    if not os.path.exists(MEMORY_FILE):
        return {"sessions": []}
    try:
        with open(MEMORY_FILE, "r", encoding="utf-8") as f:
            sessions = json.load(f)
        return {"sessions": sessions}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/download/md/{job_id}")
def download_md(job_id: str):
    job = _jobs.get(job_id)
    if not job or job["status"] != "done":
        raise HTTPException(status_code=404, detail="Job not found or not complete")
    path = job["result"].get("md_path", "")
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="Markdown file not found")
    return FileResponse(path, media_type="text/markdown", filename=os.path.basename(path))


@app.get("/download/pdf/{job_id}")
def download_pdf(job_id: str):
    job = _jobs.get(job_id)
    if not job or job["status"] != "done":
        raise HTTPException(status_code=404, detail="Job not found or not complete")
    path = job["result"].get("pdf_path", "")
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="PDF file not found")
    return FileResponse(path, media_type="application/pdf", filename=os.path.basename(path))


@app.get("/download/session/md/{session_id}")
def download_session_md(session_id: str):
    if not os.path.exists(MEMORY_FILE):
        raise HTTPException(status_code=404, detail="No sessions found")
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        sessions = json.load(f)
    session = next((s for s in sessions if s["session_id"] == session_id), None)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    path = session.get("md_path", "")
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, media_type="text/markdown", filename=os.path.basename(path))


@app.get("/download/session/pdf/{session_id}")
def download_session_pdf(session_id: str):
    if not os.path.exists(MEMORY_FILE):
        raise HTTPException(status_code=404, detail="No sessions found")
    with open(MEMORY_FILE, "r", encoding="utf-8") as f:
        sessions = json.load(f)
    session = next((s for s in sessions if s["session_id"] == session_id), None)
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    path = session.get("pdf_path", "")
    if not path or not os.path.exists(path):
        raise HTTPException(status_code=404, detail="File not found")
    return FileResponse(path, media_type="application/pdf", filename=os.path.basename(path))
