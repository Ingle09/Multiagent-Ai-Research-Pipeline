# ============================================================
# observability.py — UI summary only
#
# Full observability is EXTERNAL (no agent code changes):
#   - Prometheus: litellm/config.yaml → http://localhost:4000/metrics
#   - Langfuse:   uncomment callbacks in litellm/config.yaml
#
# Optional local JSONL: set OBS_LOCAL_LOGGING=true in .env
# ============================================================

import json
import os
from datetime import datetime
from typing import Optional

OBS_LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "observability_log.jsonl")
_session_metrics: list = []


def _local_logging_enabled() -> bool:
    return os.getenv("OBS_LOCAL_LOGGING", "false").strip().lower() in ("1", "true", "yes")


def record_llm_call(
    agent: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_s: float,
    success: bool,
    error: Optional[str] = None,
):
    """Only logs locally when OBS_LOCAL_LOGGING=true. Otherwise use Docker metrics."""
    if not _local_logging_enabled():
        return
    entry = {
        "timestamp": datetime.now().isoformat(),
        "agent": agent,
        "model": model,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": prompt_tokens + completion_tokens,
        "latency_s": round(latency_s, 3),
        "success": success,
        "error": error,
    }
    _session_metrics.append(entry)
    try:
        with open(OBS_LOG_FILE, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
    except Exception:
        pass


def get_session_summary() -> dict:
    proxy = os.getenv("LITELLM_PROXY", "http://localhost:4000").rstrip("/")
    summary = {
        "litellm_proxy": proxy,
        "metrics_url": f"{proxy}/metrics",
        "health_url": f"{proxy}/health/liveliness",
        "observability_mode": "external",
        "observability_note": (
            "Metrics: Prometheus (docker compose --profile observability). "
            "Traces: enable langfuse in litellm/config.yaml. "
            "Local JSONL: set OBS_LOCAL_LOGGING=true."
        ),
    }
    if _session_metrics:
        per_agent = {}
        for m in _session_metrics:
            per_agent.setdefault(m["agent"], []).append(m)
        summary.update({
            "total_llm_calls": len(_session_metrics),
            "total_tokens": sum(m["total_tokens"] for m in _session_metrics),
            "total_latency_s": round(sum(m["latency_s"] for m in _session_metrics), 2),
            "total_failures": sum(1 for m in _session_metrics if not m["success"]),
            "per_agent": {
                agent: {
                    "calls": len(calls),
                    "total_tokens": sum(c["total_tokens"] for c in calls),
                    "total_latency_s": round(sum(c["latency_s"] for c in calls), 2),
                    "failures": sum(1 for c in calls if not c["success"]),
                }
                for agent, calls in per_agent.items()
            },
        })
    return summary


def print_session_summary():
    s = get_session_summary()
    print("\n" + "=" * 60)
    print("   Observability (external LiteLLM Proxy)")
    print("=" * 60)
    print(f"   Proxy   : {s.get('litellm_proxy')}")
    print(f"   Metrics : {s.get('metrics_url')}")
    if s.get("total_llm_calls"):
        print(f"   Local calls : {s['total_llm_calls']}  tokens : {s['total_tokens']:,}")
    else:
        print("   Local logging off — use /metrics or Langfuse")
    print("=" * 60)


def reset_session():
    global _session_metrics
    _session_metrics = []


def groq_chat(client, agent, model, messages, temperature=0.3, max_tokens=1500):
    from llm_client import chat
    return chat(agent, messages, model=model, temperature=temperature, max_tokens=max_tokens)
