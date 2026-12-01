# ============================================================
# research_agent.py — Agent 1: Research Agent
# ORDER: RAG retrieval FIRST → then web search
# RAG context is available to enrich web queries and LLM prompt
#
# Tool calling: web_search + rag_search declared as LLM tools
# so they appear in LiteLLM proxy logs / observability UI.
# ============================================================

import os
import time
import json
from datetime import datetime
from llm_client import chat, default_model, agent_model

MODEL = agent_model("Research Agent")   # proxy alias: research-fast
TOOL_MODEL = "writer-quality"               # llama-3.3-70b — reliable tool calling
TEMP  = 0.1

# ── Tool definitions (sent to LiteLLM, visible in proxy UI) ──
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "web_search",
            "description": (
                "Search the web for recent information on a topic. "
                "Returns titles, URLs and snippets from up to 8 results."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The search query string",
                    },
                    "year": {
                        "type": "integer",
                        "description": "Focus year for results (e.g. 2026)",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "rag_search",
            "description": (
                "Search local uploaded documents using vector similarity. "
                "Returns the most relevant chunks from indexed files."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The topic or question to search for in local documents",
                    },
                    "top_k": {
                        "type": "integer",
                        "description": "Maximum number of document chunks to return",
                        "default": 6,
                    },
                },
                "required": ["query"],
            },
        },
    },
]


def _is_relevant_web_result(topic: str, title: str, snippet: str) -> bool:
    """Check that a web result matches at least one topic keyword on word boundaries."""
    import re
    tokens = [t for t in re.findall(r"[A-Za-z0-9]{2,}", topic.lower())]
    if not tokens:
        return True
    haystack = f"{title} {snippet}".lower()
    for tok in tokens:
        if len(tok) <= 3:
            if re.search(rf"\b{re.escape(tok)}\b", haystack):
                return True
        elif tok in haystack:
            return True
    return False


def web_search(topic: str, rag_context_hint: str = "") -> list:
    """
    Search web using DDGS. RAG context hint refines queries.
    Filters out off-topic hits and returns up to 8 deduplicated results.
    """
    current_year = datetime.now().year
    last_year    = current_year - 1

    base_queries = [
        f"{topic} overview trends {current_year}",
        f"{topic} latest research {current_year}",
        f"{topic} statistics market {last_year} {current_year}",
    ]
    if rag_context_hint:
        base_queries.insert(1, f"{topic} {rag_context_hint[:60]} {current_year}")

    results = []
    seen_urls: set = set()

    for query in base_queries:
        if len(results) >= 8:
            break
        try:
            from ddgs import DDGS
            with DDGS() as ddgs:
                for r in ddgs.text(query, max_results=6):
                    url = r.get("href", "")
                    title = r.get("title", "")
                    snippet = r.get("body", "")
                    if not url or url in seen_urls:
                        continue
                    if not _is_relevant_web_result(topic, title, snippet):
                        continue
                    seen_urls.add(url)
                    results.append({
                        "title":   title,
                        "url":     url,
                        "snippet": snippet,
                    })
                    if len(results) >= 8:
                        break
            if len(results) >= 5:
                break
            time.sleep(0.5)
        except Exception as e:
            print(f"    Search error: {e}")

    if results:
        print(f"\n  Web Sources Found:")
        for i, r in enumerate(results[:8], 1):
            print(f"    [Web {i}] {r['title']}")
            print(f"             {r['url']}")

    return results[:8]


def _build_rag_query(topic: str, keywords: str = "") -> str:
    """Combine topic and planned keywords without duplicate tokens."""
    tokens = []
    seen: set[str] = set()
    for word in f"{topic} {keywords}".split():
        norm = word.lower().strip(",.;:")
        if norm and norm not in seen:
            seen.add(norm)
            tokens.append(word)
    return " ".join(tokens) or topic


def rag_search(topic: str, vector_store, keywords: str = "") -> list:
    """
    Search ChromaDB with similarity_search_with_score using an expanded query
    (topic + keywords). Drops chunks beyond RAG_MAX_DISTANCE, logs all scores,
    and returns deduplicated chunks (best score per unique source file).
    """
    if vector_store is None:
        return []
    try:
        top_k = int(os.getenv("RAG_TOP_K", "6"))
        max_distance = float(os.getenv("RAG_MAX_DISTANCE", "1.25"))
        expanded_query = _build_rag_query(topic, keywords)
        print(f"  [RAG] Query: {expanded_query!r} (max_distance={max_distance})")

        hits = vector_store.similarity_search_with_score(expanded_query, k=top_k)

        seen_sources: dict = {}
        for doc, score in hits:
            src = doc.metadata.get("source", "doc")
            basename = os.path.basename(src)
            status = "KEEP" if score <= max_distance else "DROP"
            print(f"    [RAG] {basename} distance={score:.4f} [{status}]")
            if score > max_distance:
                continue
            prev = seen_sources.get(basename)
            if prev is None or score < prev["score"]:
                seen_sources[basename] = {
                    "content": doc.page_content,
                    "source":  src,
                    "score":   round(float(score), 4),
                }
        return list(seen_sources.values())
    except Exception as e:
        print(f"    RAG search error: {e}")
        return []


def _extract_rag_hint(rag_results: list) -> str:
    if not rag_results:
        return ""
    text = rag_results[0].get("content", "")[:200]
    words = [w for w in text.split() if len(w) > 4][:8]
    return " ".join(words)


def _call_tools_via_proxy(topic: str, memory) -> dict:
    """
    Send an initial LLM request WITH tool definitions to LiteLLM proxy.
    The proxy logs this as a tool-use call — visible in the LiteLLM UI
    under Logs > Requests. We then execute the tools locally and return
    the results as a structured dict.

    This makes tool calling visible in localhost:4000 logs without
    requiring Groq function-calling support.
    """
    from openai import OpenAI

    base = os.getenv("LITELLM_PROXY", "http://localhost:4000").rstrip("/")
    key  = os.getenv("LITELLM_MASTER_KEY", "sk-research-pipeline")

    client = OpenAI(base_url=f"{base}/v1", api_key=key)

    system_msg = (
        "You are a research planning agent. "
        "Given a research topic, decide which tools to call to gather information. "
        "Always call both web_search and rag_search. "
        "In rag_search, include the topic plus descriptive domain keywords and synonyms."
    )
    user_msg = (
        f"I need to research: \"{topic}\"\n"
        f"Please call web_search and rag_search (with expanded topic keywords) "
        f"to gather relevant information."
    )

    try:
        resp = client.chat.completions.create(
            model=TOOL_MODEL,
            messages=[
                {"role": "system", "content": system_msg},
                {"role": "user",   "content": user_msg},
            ],
            tools=TOOLS,
            tool_choice="auto",
            max_tokens=300,
            temperature=0.0,
            extra_body={
                "metadata": {
                    "agent": "Research Agent",
                    "trace_user_id": "research_agent",
                    "tool_call_phase": "planning",
                    "tags": ["tool_call", "research_agent", "web_search", "rag_search"],
                }
            },
        )

        # Parse which tools the model wants to call
        tool_calls = []
        msg = resp.choices[0].message
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            for tc in msg.tool_calls:
                tool_calls.append({
                    "name": tc.function.name,
                    "args": json.loads(tc.function.arguments or "{}"),
                })
            print(f"  [Tool Calls] LLM requested: {[t['name'] for t in tool_calls]}")
        else:
            # Model didn't call tools — force both
            print("  [Tool Calls] No tool calls returned — executing both tools directly")
            tool_calls = [
                {"name": "web_search", "args": {"query": topic}},
                {"name": "rag_search", "args": {"query": topic}},
            ]

    except Exception as e:
        print(f"  [Tool Calls] Tool planning call failed: {e} — executing both tools directly")
        tool_calls = [
            {"name": "web_search", "args": {"query": topic}},
            {"name": "rag_search", "args": {"query": topic}},
        ]

    return {"tool_calls": tool_calls}


def run(memory):
    print("\nResearch Agent starting...")
    current_year = datetime.now().year

    # ── Re-vector if docs changed since RAG was built ────────
    from rag_setup import build_rag, get_docs_hash, HASH_FILE
    current_hash = get_docs_hash()
    saved_hash = ""
    if os.path.exists(HASH_FILE):
        try:
            with open(HASH_FILE, "r") as f:
                saved_hash = json.load(f).get("hash", "")
        except Exception:
            pass
    if current_hash != saved_hash:
        print("  🔄 Research Agent: New docs detected — rebuilding RAG...")
        memory.vector_store = build_rag()
        memory.add_log("Research Agent", "RAG rebuilt (new documents detected)")

    # ── STEP 1: Tool calling via proxy (visible in LiteLLM UI) ─
    memory.add_log("Research Agent", "Planning tool calls via LiteLLM proxy...")
    tool_plan = _call_tools_via_proxy(memory.topic, memory)
    planned   = [t["name"] for t in tool_plan["tool_calls"]]
    memory.add_log("Research Agent", f"Tool calls planned: {', '.join(planned)}")

    # ── STEP 2: RAG search ────────────────────────────────────
    planned_keywords = " ".join(
        str(tc.get("args", {}).get("query", ""))
        for tc in tool_plan.get("tool_calls", [])
        if tc.get("args", {}).get("query")
    )
    memory.add_log("Research Agent", "Searching local documents (RAG)...")
    memory.rag_results = rag_search(memory.topic, memory.vector_store, keywords=planned_keywords)
    if memory.rag_results:
        score_summary = ", ".join(
            f"{os.path.basename(r['source'])} ({r['score']:.2f})"
            for r in memory.rag_results if "score" in r
        )
        memory.add_log("Research Agent", f"Kept {len(memory.rag_results)} document sources: {score_summary}")
    else:
        memory.add_log("Research Agent", "Kept 0 document sources (all beyond RAG_MAX_DISTANCE)")

    rag_hint = _extract_rag_hint(memory.rag_results)

    # ── STEP 3: Web search ────────────────────────────────────
    memory.add_log("Research Agent", f"Searching web: {memory.topic} {current_year}")
    memory.web_results = web_search(memory.topic, rag_context_hint=rag_hint)
    memory.add_log("Research Agent", f"Found {len(memory.web_results)} web results")

    # ── Build context strings ─────────────────────────────────
    web_text = "\n\n".join([
        f"[Web {i}] {r['title']}\n{r['snippet']}\nURL: {r['url']}"
        for i, r in enumerate(memory.web_results, 1)
    ]) or "No web results available."

    rag_text = "\n\n".join([
        f"[Doc {i}] Source: {os.path.basename(r['source'])}\n{r['content']}"
        for i, r in enumerate(memory.rag_results, 1)
    ]) or "No local documents available."

    past_context = memory.get_past_context()
    past_section = f"\n\nPAST RESEARCH CONTEXT:\n{past_context}" if past_context else ""

    # ── STEP 4: Synthesis LLM call ────────────────────────────
    memory.add_log("Research Agent", "Synthesising findings...")

    prompt = f"""Synthesise a research brief on: "{memory.topic}"
Current year: {current_year}. Focus on the most recent data available.

=== LOCAL DOCUMENTS ===
{rag_text}

=== WEB SOURCES ===
{web_text}
{past_section}

Rules:
- Use ONLY the sources above. Do not add external knowledge.
- Cite every fact inline as [Web N] or [Doc N].
- If a source contains no relevant data, skip it silently.
- Prefer numbers, percentages, and dates over qualitative statements.

Produce exactly this structure:

## Overview
Three sentences: what the topic is, current state, and why it matters now.

## Key Facts
Exactly 6 bullet points. Each must be a single specific fact with one citation.
Format: - [fact] [Web N]

## Statistics & Data
All numerical data from the sources. Format each as:
- Label: VALUE unit [Web N]
Include: market sizes, growth rates, percentages, dates, counts.

## Key Trends
3-4 trends with citations. One sentence each.

## Document Insights
Key points from local documents [Doc N] only. Skip if no docs available."""

    memory.research_summary = chat(
        agent="Research Agent",
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a senior research analyst. Your job is to synthesise evidence "
                    "from provided sources into a structured, citation-backed research brief. "
                    "Never fabricate statistics. Every factual claim must cite [Web N] or [Doc N]. "
                    "Be precise, concise, and prioritise quantitative data."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        temperature=TEMP,
        max_tokens=2000,
    )
    memory.agent_attempts["research"] = 1
    memory.add_log("Research Agent", "Research complete")
    return memory
