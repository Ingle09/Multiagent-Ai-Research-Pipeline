# ============================================================
# citation_agent.py — Agent 4
# Orchestrates: citations → visuals → HTML + PDF rendering
# Delegates all rendering to report_renderer.py
# Delegates all visual generation to visuals.py
#
# NEW: _make_output_dir() — creates a structured directory
#      for every report run so files are never mixed together
#
#   output/
#   └── Future_of_AI/
#       └── 2026-05-26_143022/
#           ├── Future_of_AI_20260526_143022.md
#           ├── Future_of_AI_20260526_143022.pdf
#           └── meta.json   ← topic, timestamp, citation count
# ============================================================

import os
import re
import json
import unicodedata
from datetime import datetime

BASE_OUTPUT = os.path.abspath(
    os.getenv("OUTPUT_DIR", os.path.join(os.path.dirname(__file__), "output"))
)

SECTION_ORDER = [
    "Executive Summary", "Background", "Key Findings",
    "Analysis", "Data and Statistics", "Data & Statistics",
    "Conclusion", "Recommendations", "Future Research", "References",
]

# Section heading keyword → visual key
SECTION_VISUAL_MAP = {
    "executive summary": "kpi_scorecard",
    "key finding":       "findings_chart",
    "analysis":          "analysis_chart",
    "data":              "stats_chart",
    "statistic":         "stats_chart",
    "conclusion":        "conclusion_chart",
}

VISUAL_TITLES = {
    "kpi_scorecard":    "Key Performance Indicators",
    "findings_chart":   "Citations per Source",
    "analysis_chart":   "Analysis — Comparative Metrics",
    "stats_chart":      "Key Statistics",
    "conclusion_chart": "Trend Over Time",
    "mindmap":          "Report Outline — Section Flow",
}

VISUAL_INSIGHTS = {
    "kpi_scorecard":
        "Core metrics extracted from the report. Larger values indicate greater scale or impact.",
    "findings_chart":
        "Citation frequency across the entire report for each referenced source.",
    "analysis_chart":
        "Comparative metrics from the analysis section. Highlighted bar marks the peak value.",
    "stats_chart":
        "All quantitative data points from the report.",
    "conclusion_chart":
        "Temporal trend extracted from dated quantitative figures in the report.",
    "mindmap":
        "Concept map of findings, technologies, metrics, and trends.",
}


# ── Text helpers ──────────────────────────────────────────────

def _safe(text: str) -> str:
    return (
        unicodedata.normalize("NFKD", str(text))
        .encode("latin-1", errors="replace")
        .decode("latin-1")
    )


def reorder_sections(report: str) -> str:
    parts    = re.split(r"(?=^## )", report, flags=re.MULTILINE)
    preamble = parts[0] if parts else ""
    sections = parts[1:] if len(parts) > 1 else []

    def key(sec: str) -> int:
        m = re.match(r"^##\s+(.+)", sec)
        if not m:
            return 50
        h = m.group(1).strip()
        for i, name in enumerate(SECTION_ORDER):
            if name.lower() in h.lower():
                return i
        return 49

    sections.sort(key=key)
    return preamble + "".join(sections)


# ── Directory tool ────────────────────────────────────────────

def _slug(text: str, max_len: int = 40) -> str:
    """Convert topic to a safe directory/filename slug."""
    text = re.sub(r"[^\w\s-]", "", text)      # remove special chars
    text = re.sub(r"[\s_-]+", "_", text)       # spaces → underscores
    return text.strip("_")[:max_len]


def _make_output_dir(topic: str, ts: datetime) -> dict:
    """
    Create a structured directory for this report run.

    Structure:
        output/
        └── {topic_slug}/
            └── {YYYY-MM-DD}_{HHMMSS}/
                ├── {topic_slug}_{timestamp}.md
                ├── {topic_slug}_{timestamp}.pdf
                └── meta.json

    Returns a dict with all relevant paths:
        {
            "dir":       full path to the run directory,
            "slug":      filename-safe topic slug,
            "ts_str":    timestamp string e.g. "20260526_143022",
            "date_str":  date string e.g. "2026-05-26",
            "md_path":   full path for the .md file,
            "pdf_path":  full path for the .pdf file,
            "meta_path": full path for meta.json,
        }
    """
    slug     = _slug(topic)
    ts_str   = ts.strftime("%Y%m%d_%H%M%S")
    date_str = ts.strftime("%Y-%m-%d")
    time_str = ts.strftime("%H%M%S")

    # topic folder → run folder
    run_dir = os.path.join(BASE_OUTPUT, slug, f"{date_str}_{time_str}")
    os.makedirs(run_dir, exist_ok=True)

    base_name = f"{slug}_{ts_str}"
    return {
        "dir":       run_dir,
        "slug":      slug,
        "ts_str":    ts_str,
        "date_str":  date_str,
        "md_path":   os.path.join(run_dir, f"{base_name}.md"),
        "pdf_path":  os.path.join(run_dir, f"{base_name}.pdf"),
        "meta_path": os.path.join(run_dir, "meta.json"),
    }


def _write_meta(paths: dict, topic: str, citations: list,
                web_count: int, doc_count: int) -> None:
    """
    Write a meta.json file into the run directory.
    Useful for quickly scanning past reports without opening the PDF.
    """
    meta = {
        "topic":           topic,
        "generated_at":    datetime.now().isoformat(),
        "date":            paths["date_str"],
        "web_results":     web_count,
        "doc_chunks":      doc_count,
        "citations_count": len(citations),
        "citations":       citations,
        "files": {
            "markdown": os.path.basename(paths["md_path"]),
            "pdf":      os.path.basename(paths["pdf_path"]),
        },
    }
    try:
        with open(paths["meta_path"], "w", encoding="utf-8") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
    except Exception as e:
        print(f"    meta.json write error: {e}")


def _print_directory_tree(paths: dict) -> None:
    """Print a clean directory tree of the generated output."""
    run_dir  = paths["dir"]
    topic_dir = os.path.dirname(run_dir)
    base_out  = os.path.dirname(topic_dir)

    slug      = os.path.basename(topic_dir)
    run_name  = os.path.basename(run_dir)
    md_name   = os.path.basename(paths["md_path"])
    pdf_name  = os.path.basename(paths["pdf_path"])

    print(f"\n   📁 {os.path.relpath(base_out)}/")
    print(f"   └── {slug}/")
    print(f"       └── {run_name}/")
    if os.path.exists(paths["md_path"]):
        size = os.path.getsize(paths["md_path"])
        print(f"           ├── {md_name:<45} ({size:,} bytes)")
    if os.path.exists(paths["pdf_path"]):
        size = os.path.getsize(paths["pdf_path"])
        print(f"           ├── {pdf_name:<45} ({size:,} bytes)")
    if os.path.exists(paths["meta_path"]):
        print(f"           └── meta.json")


# ── Citations (deduplicated) ──────────────────────────────────

def renumber_citations(report: str, web_results: list, rag_results: list) -> tuple[str, list]:
    """
    Renumber [Web N] and [Doc N] sequentially (1..M, 1..K) by first appearance
    in the report body using a single re.sub callback, and build ## References
    from the exact same mapping so numbers match everywhere.
    """
    body = report[:report.index("## References")].rstrip() if "## References" in report else report.rstrip()

    web_map: dict[int, int] = {}
    doc_map: dict[int, int] = {}
    url_to_new: dict[str, int] = {}
    doc_to_new: dict[str, int] = {}
    citations: list[str] = []

    def _replace(match: re.Match) -> str:
        kind = match.group(1).lower()
        old_idx = int(match.group(2))

        if kind == "web":
            if old_idx < 1 or old_idx > len(web_results):
                return ""
            if old_idx not in web_map:
                src = web_results[old_idx - 1]
                url = src.get("url", "")
                if url and url in url_to_new:
                    web_map[old_idx] = url_to_new[url]
                else:
                    new_idx = len(url_to_new) + 1 if url else (max(web_map.values(), default=0) + 1)
                    if url:
                        url_to_new[url] = new_idx
                    web_map[old_idx] = new_idx
            return f"[Web {web_map[old_idx]}]"

        if old_idx < 1 or old_idx > len(rag_results):
            return ""
        if old_idx not in doc_map:
            src = rag_results[old_idx - 1]
            name = os.path.basename(src.get("source", "doc"))
            if name in doc_to_new:
                doc_map[old_idx] = doc_to_new[name]
            else:
                new_idx = len(doc_to_new) + 1
                doc_to_new[name] = new_idx
                doc_map[old_idx] = new_idx
        return f"[Doc {doc_map[old_idx]}]"

    renumbered_body = re.sub(r"\[(Web|Doc)\s*(\d+)\]", _replace, body, flags=re.IGNORECASE)
    # Clean any space left if an invalid out-of-range marker was removed
    renumbered_body = re.sub(r"[ \t]+([.,;:])", r"\1", renumbered_body)

    seen_web_new: set[int] = set()
    for old_idx, new_idx in web_map.items():
        if new_idx in seen_web_new:
            continue
        seen_web_new.add(new_idx)
        r = web_results[old_idx - 1]
        citations.append(f"[Web {new_idx}] {r.get('title', 'Web Source')} — {r.get('url', '')}")

    seen_doc_new: set[int] = set()
    for old_idx, new_idx in doc_map.items():
        if new_idx in seen_doc_new:
            continue
        seen_doc_new.add(new_idx)
        r = rag_results[old_idx - 1]
        citations.append(f"[Doc {new_idx}] {os.path.basename(r.get('source', 'doc'))}")

    if not citations and web_results:
        seen_urls: set[str] = set()
        for r in web_results:
            url = r.get("url", "")
            if url and url in seen_urls:
                continue
            seen_urls.add(url)
            idx = len(citations) + 1
            citations.append(f"[Web {idx}] {r.get('title', 'Web Source')} — {url}")

    if citations:
        renumbered_body += "\n\n## References\n" + "\n".join(f"- {c}" for c in citations)

    return renumbered_body, citations


def format_citations(web_results: list, rag_results: list, report: str) -> list:
    """Return deduplicated sequentially-numbered citations matching first appearance."""
    _, citations = renumber_citations(report, web_results, rag_results)
    return citations


def verify_citations(report: str, citations: list) -> str:
    if "## References" in report:
        report = report[:report.index("## References")].rstrip()
    report = reorder_sections(report)
    if citations:
        report += "\n\n## References\n" + "\n".join(f"- {c}" for c in citations)
    return report


# ── Main run ──────────────────────────────────────────────────

def run(memory):
    print("\nCitation Agent starting...")
    os.makedirs(BASE_OUTPUT, exist_ok=True)

    # ── Build structured output directory for this run ────────
    run_ts   = datetime.now()
    paths    = _make_output_dir(memory.topic, run_ts)
    memory.add_log("Citation Agent", f"Output directory: {paths['dir']}")
    print(f"  Output dir: {paths['dir']}")

    from report_renderer import fix_markdown_structure
    from report_quality import enrich_report

    # ── Reorder & enrich body before sequential renumbering ───
    raw = memory.final_report or memory.draft_report
    if "## References" in raw:
        raw = raw[:raw.index("## References")].rstrip()
    raw = reorder_sections(raw)
    raw = enrich_report(
        raw,
        memory.research_summary or "",
        memory.web_results,
        memory.rag_results,
    )

    # ── Sequential citation renumbering + References build ────
    memory.add_log("Citation Agent", "Renumbering citations and building references...")
    raw, memory.citations = renumber_citations(
        raw,
        memory.web_results,
        memory.rag_results,
    )
    memory.add_log("Citation Agent", f"Built {len(memory.citations)} unique sequential citations")
    memory.report_with_citations = fix_markdown_structure(raw)

    # ── Generate section visuals (semantic selection) ─────────
    memory.add_log("Citation Agent", "Generating section visuals (semantic)...")
    from visuals import generate_all
    section_visuals = generate_all(
        memory.report_with_citations,
        memory.topic,
        headings=getattr(memory, "final_headings", None),
    )
    memory.add_log("Citation Agent", f"Generated {len(section_visuals)} visuals")

    # ── Render Markdown into structured directory ─────────────
    memory.add_log("Citation Agent", "Saving Markdown report...")
    from report_renderer import save_markdown, save_pdf as render_pdf

    md_path = save_markdown(
        memory.report_with_citations,
        memory.topic,
        section_visuals,
        SECTION_VISUAL_MAP,
        VISUAL_TITLES,
        VISUAL_INSIGHTS,
        output_path=paths["md_path"],   # ← pass exact path
    )

    # ── Render PDF into structured directory ──────────────────
    memory.add_log("Citation Agent", "Rendering PDF report...")
    pdf_path = render_pdf(
        memory.report_with_citations,
        memory.topic,
        section_visuals,
        memory.citations,
        SECTION_VISUAL_MAP,
        VISUAL_TITLES,
        VISUAL_INSIGHTS,
        output_path=paths["pdf_path"],  # ← pass exact path
    )

    # ── Write meta.json ───────────────────────────────────────
    _write_meta(
        paths,
        topic=memory.topic,
        citations=memory.citations,
        web_count=len(memory.web_results),
        doc_count=len(memory.rag_results),
    )

    if md_path:  memory.add_log("Citation Agent", f"Saved: {md_path}")
    if pdf_path: memory.add_log("Citation Agent", f"Saved: {pdf_path}")

    memory.save_session(md_path=md_path or paths["md_path"],
                        pdf_path=pdf_path or paths["pdf_path"])
    memory.agent_attempts["citation"] = 1

    # ── Print final directory tree ────────────────────────────
    print("\n" + "=" * 60)
    print("   YOUR REPORT IS READY!")
    print("=" * 60)
    _print_directory_tree(paths)
    if not md_path and not pdf_path:
        print("   ⚠️  No output files generated — check errors above")
    print("=" * 60)

    memory.add_log("Citation Agent", "Done")
    return memory
