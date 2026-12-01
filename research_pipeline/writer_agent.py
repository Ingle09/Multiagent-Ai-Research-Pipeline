# ============================================================
# writer_agent.py — Agent 2: Writer Agent
# Structured prompt for consistent, well-formatted reports
#
# Tool calling: format_report + validate_structure declared as
# LLM tools so they appear in LiteLLM proxy logs / UI.
# ============================================================

import os
import json
from llm_client import chat, agent_model

MODEL = agent_model("Writer Agent")   # proxy alias: writer-quality
TEMP  = 0.3

# ── Tool definitions (sent to LiteLLM, visible in proxy UI) ──
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "format_report",
            "description": (
                "Format a research report with proper structure, headings, and markdown. "
                "Accepts raw research findings and returns a publication-ready report "
                "with executive summary, key findings, analysis, data table, and recommendations."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "The research topic title",
                    },
                    "sections": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "List of required report sections to include",
                    },
                    "min_words": {
                        "type": "integer",
                        "description": "Minimum word count for the report",
                        "default": 700,
                    },
                    "citation_style": {
                        "type": "string",
                        "enum": ["inline", "footnote", "endnote"],
                        "description": "Citation format to use",
                        "default": "inline",
                    },
                },
                "required": ["topic", "sections"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "validate_structure",
            "description": (
                "Validate that a report contains all required sections and meets "
                "quality standards before finalising. Returns validation result."
            ), 
            "parameters": {
                "type": "object",
                "properties": {
                    "required_sections": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Section headings that must be present in the report",
                    },
                    "min_citations": {
                        "type": "integer",
                        "description": "Minimum number of inline citations required",
                        "default": 6,
                    },
                    "has_data_table": {
                        "type": "boolean",
                        "description": "Whether the report must include a markdown data table",
                        "default": True,
                    },
                },
                "required": ["required_sections"],
            },
        },
    },
]

REQUIRED_SECTIONS = [
    "Executive Summary",
    "Background",
    "Key Findings",
    "Analysis",
    "Data and Statistics",
    "Conclusion",
    "Recommendations",
]


def _announce_tools_via_proxy(topic: str) -> None:
    """
    Send a tool-planning request to LiteLLM proxy with Writer Agent tools.
    This makes the tool definitions visible in localhost:4000 Logs > Requests
    under the 'Writer Agent' trace, showing format_report + validate_structure.
    """
    from openai import OpenAI

    base = os.getenv("LITELLM_PROXY", "http://localhost:4000").rstrip("/")
    key  = os.getenv("LITELLM_MASTER_KEY", "sk-research-pipeline")

    client = OpenAI(base_url=f"{base}/v1", api_key=key)

    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a report writing agent. "
                        "Given a topic, call the appropriate tools to plan and validate "
                        "the report structure before writing."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"I need to write a research report on: \"{topic}\"\n"
                        f"Please call format_report to plan the structure, "
                        f"then validate_structure to confirm all required sections are included."
                    ),
                },
            ],
            tools=TOOLS,
            tool_choice="auto",
            max_tokens=300,
            temperature=0.0,
            extra_body={
                "metadata": {
                    "agent": "Writer Agent",
                    "trace_user_id": "writer_agent",
                    "tool_call_phase": "planning",
                    "tags": ["tool_call", "writer_agent", "format_report", "validate_structure"],
                }
            },
        )

        msg = resp.choices[0].message
        if hasattr(msg, "tool_calls") and msg.tool_calls:
            called = [tc.function.name for tc in msg.tool_calls]
            print(f"  [Tool Calls] Writer Agent — LLM requested: {called}")
        else:
            print("  [Tool Calls] Writer Agent — tool planning logged to LiteLLM proxy")

    except Exception as e:
        # Non-fatal — tool announcement is best-effort
        print(f"  [Tool Calls] Writer Agent — tool planning call failed (non-fatal): {e}")


def run(memory):
    print("\nWriter Agent starting...")
    memory.add_log("Writer Agent", "Planning report structure via LiteLLM proxy...")

    # ── Tool calling — visible in LiteLLM proxy UI ────────────
    _announce_tools_via_proxy(memory.topic)
    memory.add_log("Writer Agent", f"Tools: format_report + validate_structure declared")

    if not memory.research_summary:
        raise ValueError("Writer Agent: No research summary in memory!")

    memory.add_log("Writer Agent", "Writing structured report from research summary...")

    prompt = f"""Write a professional research report on: "{memory.topic}"

Use ONLY facts, figures, and claims EXPLICITLY stated in the research findings below. Do not add facts or extrapolate claims not explicitly present in the research brief.

=== RESEARCH FINDINGS ===
{memory.research_summary}

=== REQUIRED STRUCTURE ===
Output the report in this EXACT order. Each ## heading must be on its own line
with a blank line before and after it. Never glue a heading to the end of a paragraph.

# {memory.topic}

## Executive Summary
3-4 sentences: what the topic is, why it matters, key takeaway. Cite at least one source.

## Background
2-3 paragraphs. Each paragraph separated by a blank line. Cite sources throughout.

## Key Findings
Exactly 6 distinct, non-duplicate numbered findings (never repeat or paraphrase the same fact). Format:
1. [Complete sentence with specific fact] [Web N]
2. [Complete sentence with specific fact] [Doc N]
(each on its own line, no sub-bullets)

## Analysis
Exactly 2 paragraphs separated by a blank line. Minimum 150 words total.
Interpret only what the cited data directly supports. Cite inline.

## Data and Statistics
First: a markdown table with this exact header row:
| Metric | Value | Source |
|--------|-------|--------|
Include ONLY quantitative metrics with numeric values (market sizes, percentages, growth rates, counts, accuracy scores). Do NOT include publication dates, release dates, or qualitative text rows.
Minimum 5 data rows (or as many quantitative metrics exist in the brief). Source column must contain [Web N] or [Doc N] — never blank.

Then: bullet points for chart generation (minimum 5, quantitative only):
- Metric Name: VALUE unit
Example: - Market Size: 150 billion

## Conclusion
3 sentences: summarise findings, state significance, forward-looking statement.

## Recommendations
Exactly 5 numbered recommendations. Format:
1. [Actionable recommendation grounded in findings.]
(each on its own line)

=== RULES ===
- Minimum 700 words
- Every factual claim needs [Web N] or [Doc N]
- Do not invent statistics or include claims not explicitly present in the research findings
- Avoid overstated certainty words like "proven", "proves", "confirms", or "confirmed" (use "indicates", "reports", "suggests", or "demonstrates" instead)
- Section headings must match exactly as shown (## Executive Summary, etc.)
- Put a blank line before every ## heading
- Put a blank line after every ## heading before the first paragraph"""

    memory.draft_report = chat(
        agent="Writer Agent",
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a professional technical report writer producing publication-quality research reports. "
                    "You write in clear, authoritative prose. You never fabricate data. "
                    "You follow structural instructions precisely and cite every factual claim."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        temperature=TEMP,
        max_tokens=2800,
    )
    memory.agent_attempts["writer"] = 1
    memory.add_log("Writer Agent", "Draft report ready")
    return memory
