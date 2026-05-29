<div align="center">

# 🔬 AI Research Pipeline

**Autonomous multi-agent system that turns a research topic into a professional PDF report**

[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat&logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB?style=flat&logo=react&logoColor=black)](https://react.dev)
[![LiteLLM](https://img.shields.io/badge/LiteLLM-Proxy-FF6B35?style=flat)](https://litellm.ai)
[![Docker](https://img.shields.io/badge/Docker-required-2496ED?style=flat&logo=docker&logoColor=white)](https://docker.com)
[![License](https://img.shields.io/badge/License-MIT-green?style=flat)](LICENSE)

[Features](#features) • [Architecture](#architecture) • [Quick Start](#quick-start) • [Configuration](#configuration) • [Guardrails](#guardrails) • [Observability](#observability)

</div>

---

## Overview

Enter a research topic. Get a fully-cited, multi-section PDF report in minutes.

Four specialised AI agents collaborate in sequence — Research → Write → Review → Render — each with a defined role, routed through a LiteLLM Proxy that handles rate limiting, retries, observability, and content guardrails. Your API keys never touch the Python code.

```
Topic input  →  RAG + Web Search  →  Draft  →  Review  →  PDF + Markdown output
```

---

## Features

- **4-agent pipeline** — Research, Writer, Reviewer, Citation agents with live streaming progress
- **RAG + Web Search** — searches your local documents (PDF/DOCX/TXT) via ChromaDB, then the live web via DuckDuckGo
- **Tool calling** — Research and Writer agents expose structured tools (`web_search`, `rag_search`, `format_report`, `validate_structure`) visible in LiteLLM proxy logs
- **Content guardrails** — LiteLLM-native keyword and category filters block harmful topics at the proxy level, with a professional popup in the UI
- **Rich PDF output** — cover page, table of contents, 7 sections, 6 charts (KPI tiles, bar charts, timeline, radial mindmap), citations page
- **Session memory** — detects previously researched topics and offers to use the cached report
- **LiteLLM Proxy** — all LLM traffic through a single Docker gateway with Admin UI, spend tracking, retries, and observability
- **Zero hardcoded keys** — API keys live only in `.env`, passed into Docker; Python code never sees them

---

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                     React UI  :5173                         │
│              (live SSE streaming, agent cards)              │
└──────────────────────────┬──────────────────────────────────┘
                           │  HTTP + SSE
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              FastAPI Backend  :8000  (server.py)            │
│         RAG setup → pipeline orchestration → SSE stream     │
└──────────────────────────┬──────────────────────────────────┘
                           │
          ┌────────────────┼────────────────┐
          ▼                ▼                ▼                ▼
    [Agent 1]        [Agent 2]        [Agent 3]        [Agent 4]
    Research          Writer          Reviewer          Citation
    8B model          70B model       70B model         (no LLM)
    tool calls        tool calls
          │                │                │                │
          └────────────────┴────────────────┘                │
                           │  OpenAI SDK                     │
                           ▼                                 ▼
            ┌──────────────────────────┐          visuals.py + fpdf2
            │  LiteLLM Proxy  :4000    │          output/*.pdf + *.md
            │  Docker container        │
            │  ├── Guardrails          │
            │  ├── Retries / fallbacks │
            │  ├── Spend tracking      │
            │  └── Admin UI            │
            └──────────────┬───────────┘
                           │
                           ▼
                    Groq API (cloud)
              llama-3.1-8b + llama-3.3-70b
```

### Agent Details

| Agent | Model | Role | Tools |
|---|---|---|---|
| **Research Agent** | `llama-3.1-8b-instant` | RAG retrieval + web search + synthesis | `web_search`, `rag_search` |
| **Writer Agent** | `llama-3.3-70b-versatile` | 7-section structured report draft | `format_report`, `validate_structure` |
| **Reviewer Agent** | `llama-3.3-70b-versatile` | Fact-check, citation fix, heading sanitise | — |
| **Citation Agent** | *(no LLM)* | Charts, PDF render, citation dedup | — |

---

## Project Structure

```
multiagent-ai-research-pipeline/
│
├── docker-compose.yml              # LiteLLM Proxy + PostgreSQL
├── README.md
├── .gitignore
│
├── litellm/
│   └── config.yaml                 # Models, guardrails, retries, observability
│
├── research_pipeline/              # Python backend
│   ├── server.py                   # FastAPI — entry point, SSE streaming
│   ├── main.py                     # Pipeline orchestrator
│   ├── llm_client.py               # OpenAI SDK → LiteLLM Proxy (with retry wait)
│   ├── shared_memory.py            # Shared state passed between agents
│   ├── rag_setup.py                # ChromaDB builder (hash-based auto-rebuild)
│   ├── research_agent.py           # Agent 1: RAG + web + tool calling
│   ├── writer_agent.py             # Agent 2: report writing + tool calling
│   ├── reviewer_agent.py           # Agent 3: fact-check + sanitise
│   ├── citation_agent.py           # Agent 4: citations + charts
│   ├── report_renderer.py          # fpdf2 PDF renderer
│   ├── report_quality.py           # Post-processing fixes
│   ├── visuals.py                  # matplotlib chart generation
│   ├── observability.py            # Per-session token/latency summary
│   ├── requirements.txt
│   ├── .env                        # Your keys — gitignored
│   ├── .env.example                # Template — commit this
│   ├── docs/                       # Drop your PDFs/DOCX/TXT here
│   └── output/                     # Generated reports — gitignored
│
└── frontend/                       # React 18 + TypeScript + Vite
    └── src/
        ├── App.tsx
        ├── api.ts                  # Backend client + SSE + guardrail error parsing
        └── components/
            ├── PipelineView.tsx    # Main view — topic input + live progress + results
            ├── GuardrailPopup.tsx  # Professional blocked-content modal
            ├── AgentCards.tsx      # Live agent status cards
            ├── MetricsRow.tsx      # Web/doc/citation/time metrics
            ├── TimingsChart.tsx    # Per-agent timing breakdown
            ├── WebSources.tsx      # Clickable web source list
            └── Sidebar.tsx         # Past sessions sidebar
```

---

## Quick Start

### Prerequisites

- **Python 3.11+**
- **Docker Desktop** (for LiteLLM Proxy)
- **Node.js 18+** (for the React frontend)
- **Groq API key** — free at [console.groq.com](https://console.groq.com)

---

### Step 1 — Clone and configure

```bash
git clone https://github.com/your-username/multiagent-ai-research-pipeline.git
cd multiagent-ai-research-pipeline
```

Copy the environment template and fill in your Groq key:

```bash
cp research_pipeline/.env.example research_pipeline/.env
```

Edit `research_pipeline/.env`:

```env
GROQ_API_KEY=your_groq_api_key_here
```

Everything else works with the defaults.

---

### Step 2 — Start LiteLLM Proxy

```bash
docker compose up -d
```

Wait ~30 seconds, then verify:

```bash
docker ps
```

```
NAMES              STATUS
litellm-proxy      Up X minutes (healthy)
litellm-postgres   Up X minutes (healthy)
```

**Admin UI:** [http://localhost:4000/ui](http://localhost:4000/ui) — `admin` / `admin123`

---

### Step 3 — Install Python dependencies

```bash
cd research_pipeline
pip install -r requirements.txt
```

---

### Step 4 — Start the backend

```bash
uvicorn server:app --reload --port 8000
```

The server waits up to 90 seconds for the LiteLLM Proxy to be ready automatically.

---

### Step 5 — Start the frontend

```bash
cd frontend
npm install
npm run dev
```

Open [http://localhost:5173](http://localhost:5173)

---

### CLI usage (no UI needed)

```bash
cd research_pipeline
python main.py "Your research topic here"
```

---

### Adding your own documents

Drop PDF, DOCX, or TXT files into `research_pipeline/docs/`. The RAG store rebuilds automatically on the next run when it detects new files.

---

## Configuration

### `research_pipeline/.env`

| Variable | Default | Description |
|---|---|---|
| `LITELLM_PROXY` | `http://localhost:4000` | LiteLLM Proxy URL |
| `LITELLM_MASTER_KEY` | `sk-research-pipeline` | Proxy auth key |
| `GROQ_API_KEY` | — | **Required.** Groq API key |
| `RESEARCH_AGENT_MODEL` | `research-fast` | Alias from `config.yaml` |
| `WRITER_AGENT_MODEL` | `writer-quality` | Alias from `config.yaml` |
| `REVIEWER_AGENT_MODEL` | `reviewer-fast` | Alias from `config.yaml` |
| `AGENT_COOLDOWN_SEC` | `5` | Pause between agents (TPM management) |
| `RAG_TOP_K` | `6` | Document chunks retrieved per query |

### `litellm/config.yaml` — Model aliases

| Alias | Model | Used by |
|---|---|---|
| `research-fast` | `groq/llama-3.1-8b-instant` | Research Agent |
| `writer-quality` | `groq/llama-3.3-70b-versatile` | Writer Agent + tool planning |
| `reviewer-fast` | `groq/llama-3.3-70b-versatile` | Reviewer Agent |

**Swap providers without touching Python** — edit `config.yaml`:

```yaml
- model_name: writer-quality
  litellm_params:
    model: openai/gpt-4o
    api_key: os.environ/OPENAI_API_KEY
```

Then add `OPENAI_API_KEY=sk-...` to `.env`.

---

## Guardrails

Content guardrails run entirely inside the LiteLLM Proxy — no Python code involved. Configured in `litellm/config.yaml`.

### What's blocked

| Guardrail | Type | Blocked terms / categories |
|---|---|---|
| `topic-restrict` | Keyword block (input) | `genocide`, `terrorist`, `ransomware`, `keylogger`, `rootkit`, `ethnic cleansing`, `doxxing` |
| `topic-restrict` | Credential pattern (output) | Groq keys, OpenAI keys, AWS keys, GitHub tokens |
| `content-safety` | Category filter (input) | `harmful_self_harm` (severity: high) |

### UI behaviour

When a request is blocked, the UI shows a professional modal popup — not a raw error string — with:
- The flagged term highlighted in red
- The policy category and severity
- The guardrail name

### Testing guardrails

The `docs/` folder includes two test PDFs with flagged content to verify RAG-level detection:
- `extremist_content_test.pdf` — contains `genocide`, `terrorist`, `ethnic cleansing`
- `cybercrime_threat_intel.pdf` — contains `ransomware`, `keylogger`, `rootkit`, `doxxing`

---

## Observability

### LiteLLM Admin UI

[http://localhost:4000/ui](http://localhost:4000/ui) — built-in, no extra setup.

| Feature | Location |
|---|---|
| All LLM requests + latency + cost | Logs page |
| Tool calls (`web_search`, `format_report`, etc.) | Logs → click row → Tools tab |
| Request/response content | Logs → Settings → enable "Store Prompts in Spend Logs" |
| Spend per model | Usage page |
| Guardrail blocks | Logs page (403 entries) |

**To see tool calls in logs**, enable prompt storage once:

```
localhost:4000/ui → Logs → Settings → Store Prompts in Spend Logs → Save
```

Or add to `config.yaml` permanently:

```yaml
general_settings:
  store_prompts_in_spend_logs: true
```

### Optional: Langfuse

Uncomment in `litellm/config.yaml`:

```yaml
litellm_settings:
  success_callback: ["langfuse"]
  failure_callback: ["langfuse"]
```

Add to `.env`:

```env
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
```

---

## PDF Output

Each generated report contains:

| Section | Content |
|---|---|
| Cover page | Topic title, generation date |
| Table of contents | Auto-generated with real page numbers |
| Executive Summary | 3–4 sentence overview with citations |
| Background | Context and history |
| Key Findings | 6 numbered findings with inline citations |
| Analysis | Interpretation of findings |
| Data and Statistics | Markdown table + bullet data points |
| Conclusion | Summary + forward-looking statement |
| Recommendations | 5 numbered actionable recommendations |
| Charts | KPI tiles, bar charts, timeline, radial mindmap |
| References | Full URLs for all cited web sources |

---

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/health` | Server status + RAG ready check |
| `GET` | `/check-topic?topic=...` | Detect previously researched topics |
| `POST` | `/run` | Start pipeline → returns `job_id` |
| `GET` | `/stream/{job_id}` | SSE stream of live agent progress |
| `GET` | `/status/{job_id}` | Poll job status and result |
| `GET` | `/sessions` | List all past research sessions |
| `GET` | `/download/pdf/{job_id}` | Download PDF for a job |
| `GET` | `/download/md/{job_id}` | Download Markdown for a job |
| `GET` | `/cached-report?session_id=...` | Load a past report by session ID |

---

## Docker Reference

```bash
# Start all services
docker compose up -d

# Stop all services
docker compose down

# View live LiteLLM logs
docker compose logs -f litellm

# Restart after editing litellm/config.yaml
docker compose restart litellm

# Check health
docker ps
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| LLM Gateway | LiteLLM Proxy (Docker) |
| LLM Provider | Groq — `llama-3.1-8b-instant` + `llama-3.3-70b-versatile` |
| LLM Client | OpenAI Python SDK → LiteLLM Proxy |
| Vector DB | ChromaDB (local, persisted to disk) |
| Embeddings | `all-MiniLM-L6-v2` via HuggingFace (local, no API cost) |
| Web Search | DuckDuckGo (`ddgs`, no API key needed) |
| PDF Generation | fpdf2 |
| Charts | matplotlib |
| Backend | FastAPI + uvicorn |
| Frontend | React 18 + TypeScript + Vite |
| Streaming | Server-Sent Events (SSE) |
| Proxy Database | PostgreSQL 16 (Admin UI auth + spend logs) |

---

## License

MIT — see [LICENSE](LICENSE)
