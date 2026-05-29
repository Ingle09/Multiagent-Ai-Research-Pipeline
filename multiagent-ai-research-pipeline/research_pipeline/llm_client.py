# ============================================================
# llm_client.py — ALL LLM calls go to LiteLLM Proxy only
# App → http://localhost:4000/v1/chat/completions → Proxy → Groq
# ============================================================

import os
import time
from typing import Optional

_ALIAS_BY_AGENT = {
    "Research Agent" : "research-fast",
    "Writer Agent"   : "writer-quality",
    "Reviewer Agent" : "reviewer-fast",
}

def default_model() -> str:
    return os.getenv("LITELLM_MODEL") or "writer-quality"

def agent_model(agent_name: str) -> str:
    key = agent_name.upper().replace(" ", "_") + "_MODEL"
    raw = os.getenv(key) or default_model()
    return _resolve_proxy_model(agent_name, raw)

def _resolve_proxy_model(agent: str, model: str) -> str:
    if model and not model.startswith("groq/"):
        return model
    return _ALIAS_BY_AGENT.get(agent, "writer-quality")

def agent_cooldown(label: str = ""):
    sec = float(os.getenv("AGENT_COOLDOWN_SEC", "15"))
    if sec <= 0:
        return
    tag = f" ({label})" if label else ""
    print(f"  [LLM] Cooling down {sec:.0f}s before next agent{tag}...")
    time.sleep(sec)

def _proxy_base() -> str:
    return os.getenv("LITELLM_PROXY", "http://localhost:4000").rstrip("/")

def _proxy_key() -> str:
    return os.getenv("LITELLM_MASTER_KEY", "sk-research-pipeline")

def ensure_proxy_ready(retries: int = 18, delay: float = 5.0) -> None:
    """
    Wait for LiteLLM Proxy to become reachable.
    Retries up to `retries` times with `delay` seconds between attempts.
    Default: 18 x 5s = 90 seconds total — enough for Docker cold-start.
    """
    import urllib.request
    import urllib.error

    base = _proxy_base()
    url  = f"{base}/v1/models"
    req  = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {_proxy_key()}"}
    )

    last_error = None
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                if resp.status == 200:
                    print(f"  [LLM] LiteLLM Proxy ready at {base}")
                    return
                last_error = f"HTTP {resp.status}"
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                # Proxy is up but key is wrong — no point retrying
                raise RuntimeError(
                    f"LiteLLM Proxy returned {e.code} at {base}.\n"
                    f"Check LITELLM_MASTER_KEY in .env matches config.yaml master_key."
                ) from e
            last_error = str(e)
        except Exception as e:
            last_error = str(e)

        print(f"  [LLM] Waiting for LiteLLM Proxy... ({attempt}/{retries}) — {last_error}")
        time.sleep(delay)

    raise RuntimeError(
        f"LiteLLM Proxy not reachable at {base} after {int(retries * delay)}s.\n"
        f"Make sure Docker is running:  docker compose up -d\n"
        f"Check logs:                   docker compose logs litellm\n"
        f"Last error: {last_error}"
    )

def chat(
    agent: str,
    messages: list,
    model: Optional[str] = None,
    temperature: float = 0.3,
    max_tokens: int = 3500,
    client=None,
) -> str:
    """Always call LiteLLM Proxy — never Groq directly."""
    model = _resolve_proxy_model(agent, model or agent_model(agent))
    return _proxy_chat(agent, model, messages, temperature, max_tokens)

def _proxy_chat(
    agent: str,
    model: str,
    messages: list,
    temperature: float,
    max_tokens: int
) -> str:
    """Send request to LiteLLM Proxy via OpenAI SDK."""
    from openai import OpenAI

    base = _proxy_base()
    client = OpenAI(
        base_url = f"{base}/v1",
        api_key  = _proxy_key()
    )

    try:
        resp = client.chat.completions.create(
            model       = model,
            messages    = messages,
            temperature = temperature,
            max_tokens  = max_tokens,
            extra_body  = {
                "metadata": {
                    "agent"         : agent,
                    "trace_user_id" : agent.replace(" ", "_").lower(),
                }
            },
        )
        return resp.choices[0].message.content or ""

    except Exception as e:
        raise RuntimeError(
            f"LiteLLM Proxy call failed ({base}).\n"
            f"Is Docker running? Run: docker compose up -d\n"
            f"Original error: {e}"
        ) from e
