# ============================================================
# reviewer_agent.py — Agent 3: Reviewer Agent
# Single-pass review + fix
# Extracts and stores finalized headings for mindmap generation
# ============================================================

import re
from llm_client import chat, default_model, agent_model

MODEL = agent_model("Reviewer Agent")   # override via REVIEWER_AGENT_MODEL in .env
TEMP  = 0.1                              # near-deterministic for editing tasks

# Prompt delimiter patterns the LLM sometimes echoes back
_PROMPT_NOISE = re.compile(
    r"(===\s*VERIFIED FACTS.*?===|"
    r"===\s*DRAFT REPORT.*?===|"
    r"===\s*REVIEW CHECKLIST.*?===|"
    r"===\s*OUTPUT FORMAT.*?===|"
    r"===\s*GROUND TRUTH.*?===|"
    r"===\s*RESEARCH FINDINGS.*?===|"
    r"ISSUES:\s*\n.*?(?=\n#|\Z)|"
    r"IMPROVED REPORT:\s*\n?)",
    re.IGNORECASE | re.DOTALL,
)

_SECTION_NOISE = re.compile(
    r"^(===.*?===|ISSUES:|IMPROVED REPORT:|REVIEW CHECKLIST:|OUTPUT FORMAT:)\s*$",
    re.IGNORECASE | re.MULTILINE,
)


def _sanitize_report(text: str) -> str:
    """
    Remove any leaked prompt delimiters or meta-text from the LLM output.
    Keeps only the actual markdown report content.
    """
    if not text:
        return text

    # If the report starts with a prompt delimiter block, strip everything
    # before the first # heading
    first_heading = re.search(r"^#\s+\S", text, re.MULTILINE)
    if first_heading and first_heading.start() > 0:
        # Check if the text before the heading looks like prompt noise
        preamble = text[:first_heading.start()]
        if re.search(r"===|VERIFIED FACTS|IMPROVED REPORT|ISSUES:", preamble, re.I):
            text = text[first_heading.start():]

    # Remove any remaining === ... === delimiter lines
    text = _SECTION_NOISE.sub("", text)

    # Remove inline prompt noise blocks
    text = re.sub(
        r"===\s*(?:VERIFIED FACTS|DRAFT REPORT|REVIEW CHECKLIST|"
        r"OUTPUT FORMAT|GROUND TRUTH|RESEARCH FINDINGS)[^\n]*===",
        "", text, flags=re.IGNORECASE
    )

    # Clean up excessive blank lines left by removals
    text = re.sub(r"\n{4,}", "\n\n\n", text)
    return text.strip()


def extract_headings(report: str) -> list:
    """Extract all ## headings from the report (excluding References)."""
    headings = []
    for line in report.split("\n"):
        m = re.match(r"^##\s+(.+)$", line.strip())
        if m:
            h = m.group(1).strip()
            if "reference" not in h.lower():
                headings.append(h)
    return headings


def run(memory):
    print("\nReviewer Agent starting...")
    memory.add_log("Reviewer Agent", "Reviewing and improving draft report...")

    if not memory.draft_report:
        raise ValueError("Reviewer Agent: No draft report in memory!")

    prompt = f"""Review and improve this research report. Return the complete corrected version.

GROUND TRUTH (only these facts are valid):
{memory.research_summary[:4000]}

DRAFT:
{memory.draft_report}

CHECKLIST — fix every failure:
1. CITATIONS: every factual claim has [Web N] or [Doc N]
2. NO HALLUCINATION: remove any claim, number, or extrapolation not explicitly present in GROUND TRUTH
3. NO DUPLICATE FINDINGS: ensure all numbered items in Key Findings are distinct (remove or replace repeats/paraphrases)
4. CALIBRATED LANGUAGE: replace overstated words ("proven", "proves", "confirms", "confirmed") with "indicates", "suggests", "reports", or "demonstrates"
5. SECTIONS: all 7 present with exact headings —
   Executive Summary / Background / Key Findings / Analysis / Data and Statistics / Conclusion / Recommendations
6. ANALYSIS: 2+ paragraphs, 150+ words, never empty
7. DATA TABLE: Metric | Value | Source — keep ONLY quantitative metric rows (remove publication dates, release dates, or non-numeric rows); Source never blank, always [Web N] or [Doc N]
8. CHART BULLETS: quantitative lines as "- Label: VALUE unit" in Data and Statistics
9. SPACING: blank line before every ## heading, blank line after every ## heading
10. LENGTH: 600+ words

OUTPUT — respond with exactly this structure, nothing before the # title:

ISSUES:
- issue 1
- issue 2

IMPROVED REPORT:
# {memory.topic}
[full corrected report]"""

    content = chat(
        agent="Reviewer Agent",
        model=MODEL,
        messages=[
            {
                "role": "system",
                "content": (
                    "You are a senior editor and fact-checker. Your job is to review research reports "
                    "for accuracy, completeness, and structure. You fix issues directly — you do not "
                    "summarise or truncate. You always return the full corrected report."
                ),
            },
            {"role": "user", "content": prompt},
        ],
        temperature=TEMP,
        max_tokens=3500,
    )

    # Parse response
    issues   = []
    improved = memory.draft_report  # fallback to draft if parsing fails

    if "ISSUES:" in content and "IMPROVED REPORT:" in content:
        parts          = content.split("IMPROVED REPORT:", 1)
        issues_section = parts[0].replace("ISSUES:", "").strip()
        improved       = parts[1].strip()
        issues = [
            ln.lstrip("- ").strip()
            for ln in issues_section.split("\n")
            if ln.strip().startswith("-")
        ]
    elif "IMPROVED REPORT:" in content:
        improved = content.split("IMPROVED REPORT:", 1)[1].strip()

    # ── Sanitize: strip any leaked prompt delimiters from the report ──
    improved = _sanitize_report(improved)

    memory.review_notes  = issues
    memory.final_report  = improved
    memory.agent_attempts["reviewer"] = 1

    # ── Extract finalized headings for mindmap ────────────────
    memory.final_headings = extract_headings(improved)
    memory.add_log("Reviewer Agent", f"Fixed {len(issues)} issues, extracted {len(memory.final_headings)} headings")
    return memory
