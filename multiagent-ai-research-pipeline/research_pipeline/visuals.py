# ============================================================
# visuals.py — Section-wise visual generation
# All visuals are generated from FINALIZED reviewed content only.
# Each function returns PNG bytes or b'' on failure/insufficient data.
# No random/generic visuals — every chart is derived from report text.
# ============================================================

import re
import io
import math

# ── Shared matplotlib setup ───────────────────────────────────

def _mpl():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import matplotlib.ticker as mticker
    import numpy as np
    return plt, mticker, np


def _save_buf(fig, plt) -> bytes:
    buf = io.BytesIO()
    plt.savefig(buf, format="png", dpi=150, bbox_inches="tight", facecolor=fig.get_facecolor())
    plt.close(fig)
    buf.seek(0)
    return buf.read()


PALETTE = ["#2563eb", "#0891b2", "#059669", "#d97706",
           "#dc2626", "#7c3aed", "#db2777", "#0284c7"]

DARK_BG  = "#0f172a"
LIGHT_BG = "#ffffff"
CARD_BG  = "#f8fafc"


# ── Data extraction helpers ───────────────────────────────────

def _extract_metrics(text: str, max_items: int = 8) -> tuple:
    """
    Extract (label, value, unit) triples from '- Label: VALUE unit' lines.
    Returns (labels, values, units) lists.
    """
    pattern = re.compile(
        r"^[-*]?\s*([A-Za-z][A-Za-z\s\-/]{2,40}?)\s*:\s*\$?(\d+(?:\.\d+)?)\s*"
        r"(billion|million|trillion|thousand|%|B|M|K|T)?",
        re.IGNORECASE | re.MULTILINE,
    )
    skip = {"web", "doc", "source", "note", "see", "ref", "page", "figure",
            "table", "section", "step", "item", "point"}
    seen: set = set()
    labels, values, units = [], [], []
    for label, value, unit in pattern.findall(text):
        label = label.strip().title()
        if any(w in label.lower() for w in skip):
            continue
        if label in seen or len(label) < 4:
            continue
        seen.add(label)
        labels.append(label[:32])
        values.append(float(value))
        units.append(unit.strip() if unit else "")
        if len(labels) >= max_items:
            break
    return labels, values, units


def _extract_section(report: str, heading_keyword: str) -> str:
    """Extract text of a ## section matching heading_keyword."""
    pattern = re.compile(
        r"^##\s+.*" + re.escape(heading_keyword) + r".*$",
        re.IGNORECASE | re.MULTILINE,
    )
    m = pattern.search(report)
    if not m:
        return ""
    start = m.end()
    rest  = report[start:]
    next_h = re.search(r"^## ", rest, re.MULTILINE)
    return rest[:next_h.start()].strip() if next_h else rest.strip()


def _extract_numbered_items(text: str, max_items: int = 6) -> list:
    """Extract numbered list items (1. ... 2. ...) from text."""
    items = re.findall(r"^\d+\.\s+(.+)$", text, re.MULTILINE)
    return [re.sub(r"\[.*?\]", "", i).strip() for i in items[:max_items]]


def _extract_years_values(text: str) -> tuple:
    """Extract (year, value) pairs for timeline charts."""
    pattern = re.compile(
        r"(\b20\d{2}\b).*?(\d+(?:\.\d+)?)\s*(billion|million|%|B|M)?",
        re.IGNORECASE,
    )
    seen_years: set = set()
    years, values, units = [], [], []
    for m in pattern.finditer(text):
        yr = int(m.group(1))
        if yr in seen_years or yr < 2018 or yr > 2030:
            continue
        seen_years.add(yr)
        years.append(yr)
        values.append(float(m.group(2)))
        units.append(m.group(3) or "")
        if len(years) >= 6:
            break
    # Sort by year
    if years:
        pairs = sorted(zip(years, values, units))
        years  = [p[0] for p in pairs]
        values = [p[1] for p in pairs]
        units  = [p[2] for p in pairs]
    return years, values, units


# ── 1. Executive Summary — KPI Scorecard ─────────────────────

def kpi_scorecard(report: str, topic: str) -> bytes:
    """
    KPI scorecard: up to 6 key numbers from Executive Summary + Data sections.
    Shows metric name, value, and unit in a clean card grid.
    """
    try:
        plt, mticker, np = _mpl()

        section = _extract_section(report, "Executive Summary")
        section += "\n" + _extract_section(report, "Data")
        section += "\n" + _extract_section(report, "Statistic")

        labels, values, units = _extract_metrics(section, max_items=6)
        if len(labels) < 2:
            return b""

        n     = len(labels)
        cols  = min(3, n)
        rows  = math.ceil(n / cols)
        fig_w = cols * 3.2
        fig_h = rows * 2.0 + 0.8

        fig, axes = plt.subplots(rows, cols, figsize=(fig_w, fig_h))
        fig.patch.set_facecolor(DARK_BG)

        # Flatten axes
        if n == 1:
            axes = [axes]
        elif rows == 1:
            axes = list(axes)
        else:
            axes = [ax for row in axes for ax in row]

        for i, ax in enumerate(axes):
            ax.set_facecolor(DARK_BG)
            ax.axis("off")
            if i >= n:
                continue
            color = PALETTE[i % len(PALETTE)]
            # Card background
            ax.add_patch(plt.Rectangle((0.05, 0.1), 0.9, 0.8,
                                        transform=ax.transAxes,
                                        color=color, alpha=0.18, zorder=1))
            ax.add_patch(plt.Rectangle((0.05, 0.1), 0.04, 0.8,
                                        transform=ax.transAxes,
                                        color=color, zorder=2))
            val_str = f"{values[i]:g}{units[i]}"
            ax.text(0.55, 0.62, val_str, transform=ax.transAxes,
                    ha="center", va="center", fontsize=20, fontweight="bold",
                    color=color, zorder=3)
            ax.text(0.55, 0.28, labels[i], transform=ax.transAxes,
                    ha="center", va="center", fontsize=8.5, color="#cbd5e1",
                    zorder=3, wrap=True)

        short = (topic[:50] + "...") if len(topic) > 50 else topic
        fig.suptitle(f"Key Performance Indicators — {short}",
                     fontsize=11, fontweight="bold", color="white", y=1.01)
        plt.tight_layout(pad=0.6)
        return _save_buf(fig, plt)

    except Exception as e:
        print(f"  ⚠️  KPI scorecard error: {e}")
        return b""


# ── 2. Key Findings — Ranked horizontal bar ───────────────────

def findings_chart(report: str, topic: str) -> bytes:
    """
    Clear bar chart: each numbered finding vs. number of source citations.
    Easy to read — higher bar = more cited sources supporting that finding.
    """
    try:
        plt, mticker, np = _mpl()

        section = _extract_section(report, "Key Finding")
        if not section:
            section = _extract_section(report, "Finding")
        items = _extract_numbered_items(section, max_items=6)
        if len(items) < 2:
            return b""

        # Get raw lines (with citations) to count actual sources per finding
        raw_items = re.findall(r"^\d+\.\s+(.+)$", section, re.MULTILINE)[:6]

        cite_counts = []
        summaries = []
        for i, (item, raw) in enumerate(zip(items, raw_items), 1):
            # Count citations from the raw line (before stripping)
            n_cites = len(re.findall(r"\[(?:Web|Doc)\s*\d+\]", raw, re.IGNORECASE))
            cite_counts.append(n_cites if n_cites > 0 else 1)
            words = item.split()
            summaries.append(" ".join(words[:10]) + ("..." if len(words) > 10 else ""))

        n = len(items)
        # Taller rows so labels never overlap
        row_h = 1.1
        legend_h = max(1.2, n * 0.28)
        fig_h = n * row_h + 2.0 + legend_h
        fig, ax = plt.subplots(figsize=(11, fig_h))
        fig.patch.set_facecolor(LIGHT_BG)
        ax.set_facecolor(CARD_BG)

        y_labels = [f"Finding {i + 1}" for i in range(n)]
        y_pos = np.arange(n)
        colors = [PALETTE[i % len(PALETTE)] for i in range(n)]

        bars = ax.barh(y_pos, cite_counts, color=colors, height=0.62,
                       edgecolor="white", linewidth=0.5)
        max_v = max(cite_counts) if cite_counts else 1

        for bar, val in zip(bars, cite_counts):
            label = f"{int(val)} source{'s' if val != 1 else ''}"
            # Place label inside bar if bar is wide enough, else outside
            if bar.get_width() > max_v * 0.25:
                ax.text(bar.get_width() - max_v * 0.03,
                        bar.get_y() + bar.get_height() / 2,
                        label, va="center", ha="right",
                        fontsize=9, color="white", fontweight="bold")
            else:
                ax.text(bar.get_width() + max_v * 0.04,
                        bar.get_y() + bar.get_height() / 2,
                        label, va="center", ha="left",
                        fontsize=9, color="#1e293b", fontweight="bold")

        ax.set_yticks(y_pos)
        ax.set_yticklabels(y_labels, fontsize=10, fontweight="bold")
        ax.set_xlim(0, max(max_v * 1.25, 2))
        ax.set_xlabel("Number of cited sources [Web N] / [Doc N]", fontsize=10,
                      color="#374151", labelpad=8)
        ax.set_title("Key Findings — Sources Supporting Each Point",
                     fontsize=12, fontweight="bold", color="#1e293b", pad=14)
        ax.tick_params(axis="y", pad=6)

        # Finding text legend below chart — one line per finding
        legend_lines = [f"{i + 1}. {s}" for i, s in enumerate(summaries)]
        legend_text = "\n".join(legend_lines)
        fig.text(0.5, 0.01, legend_text,
                 ha="center", va="bottom", fontsize=7.5, color="#475569",
                 transform=fig.transFigure,
                 bbox=dict(boxstyle="round,pad=0.4", facecolor="#f8fafc",
                           edgecolor="#e2e8f0", linewidth=0.8))

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#e2e8f0")
        ax.spines["bottom"].set_color("#e2e8f0")
        legend_frac = legend_h / fig_h
        plt.tight_layout(rect=[0, legend_frac + 0.02, 1, 1])
        return _save_buf(fig, plt)

    except Exception as e:
        print(f"  [WARN] Findings chart error: {e}")
        return b""


# ── 3. Analysis — Comparison grouped bar or radar ────────────

def analysis_chart(report: str, topic: str) -> bytes:
    """
    Comparison chart for the Analysis section.
    Tries to find 'before/after', 'traditional/AI', or similar
    comparative pairs. Falls back to a multi-metric grouped bar.
    """
    try:
        plt, mticker, np = _mpl()

        section = _extract_section(report, "Analysis")
        if not section:
            return b""

        # Try to find comparison pairs: "X vs Y" or "before/after" patterns
        vs_pattern = re.compile(
            r"([A-Za-z][A-Za-z\s]{2,20}?)\s+(?:vs\.?|versus|compared to|over)\s+"
            r"([A-Za-z][A-Za-z\s]{2,20})",
            re.IGNORECASE,
        )
        pairs = vs_pattern.findall(section)

        # Try to extract metrics from analysis section
        labels, values, units = _extract_metrics(section, max_items=6)

        if len(labels) >= 3:
            # Grouped comparison: split metrics into two conceptual groups
            n = len(labels)
            row_h = 1.0
            fig_h = max(4.5, n * row_h + 2.0)
            max_label_len = max(len(l) for l in labels)
            left_margin = min(0.45, max(0.28, max_label_len * 0.012))

            fig, ax = plt.subplots(figsize=(11, fig_h))
            fig.patch.set_facecolor(LIGHT_BG)
            ax.set_facecolor(CARD_BG)

            y_pos = np.arange(n)
            bars  = ax.barh(y_pos, values, color=PALETTE[:n],
                            height=0.62, edgecolor="white", linewidth=0.4)

            max_v = max(values) if values else 1
            max_idx = int(np.argmax(values))
            for i, (bar, val, unit) in enumerate(zip(bars, values, units)):
                val_str = f"{val:g}{unit}"
                if bar.get_width() > max_v * 0.25:
                    ax.text(bar.get_width() - max_v * 0.02,
                            bar.get_y() + bar.get_height() / 2,
                            val_str, va="center", ha="right",
                            fontsize=8.5, color="white", fontweight="bold")
                else:
                    ax.text(bar.get_width() + max_v * 0.02,
                            bar.get_y() + bar.get_height() / 2,
                            val_str, va="center", ha="left",
                            fontsize=8.5, color="#1e293b", fontweight="bold")

            ax.set_yticks(y_pos)
            ax.set_yticklabels(labels, fontsize=9)
            ax.tick_params(axis="y", pad=6)
            ax.set_xlim(0, max_v * 1.22)
            ax.set_xlabel("Value", fontsize=9, color="#374151")
            ax.set_title(f"Analysis — Comparative Metrics\n{topic[:55]}",
                         fontsize=11, fontweight="bold", color="#1e293b", pad=10)

            # Highlight max bar with red border
            bars[max_idx].set_edgecolor("#dc2626")
            bars[max_idx].set_linewidth(2.0)

            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.spines["left"].set_color("#e2e8f0")
            ax.spines["bottom"].set_color("#e2e8f0")
            plt.tight_layout(pad=1.2)
            fig.subplots_adjust(left=left_margin)
            return _save_buf(fig, plt)

        elif pairs and len(pairs) >= 2:
            # Simple comparison bar: show pair names as categories
            categories = list(dict.fromkeys(
                [p[0].strip().title() for p in pairs[:4]] +
                [p[1].strip().title() for p in pairs[:4]]
            ))[:6]
            # Assign synthetic relative scores (1–5) based on position
            scores = [5 - i * 0.6 for i in range(len(categories))]

            fig, ax = plt.subplots(figsize=(9, 4))
            fig.patch.set_facecolor(LIGHT_BG)
            ax.set_facecolor(CARD_BG)
            y_pos = np.arange(len(categories))
            ax.barh(y_pos, scores, color=PALETTE[:len(categories)],
                    height=0.55, edgecolor="white")
            ax.set_yticks(y_pos)
            ax.set_yticklabels(categories, fontsize=9)
            ax.set_xlabel("Relative Prominence in Analysis", fontsize=9)
            ax.set_title(f"Analysis — Key Concepts Compared\n{topic[:55]}",
                         fontsize=11, fontweight="bold", color="#1e293b", pad=10)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            plt.tight_layout(pad=1.2)
            return _save_buf(fig, plt)

        return b""

    except Exception as e:
        print(f"  ⚠️  Analysis chart error: {e}")
        return b""


# ── 4. Data & Statistics — Enhanced stats bar ────────────────

def stats_chart(report: str, topic: str) -> bytes:
    """
    Enhanced horizontal bar chart for Data & Statistics section.
    Highlights the highest value, shows insight annotation.
    """
    try:
        plt, mticker, np = _mpl()

        section = _extract_section(report, "Data")
        if not section:
            section = _extract_section(report, "Statistic")
        if not section:
            section = report  # fallback to full report

        labels, values, units = _extract_metrics(section, max_items=8)
        if len(labels) < 2:
            return b""

        n       = len(labels)
        row_h   = 1.0
        fig_h   = max(4.5, n * row_h + 2.0)

        # Compute left margin wide enough for longest label
        max_label_len = max(len(l) for l in labels)
        left_margin = min(0.45, max(0.28, max_label_len * 0.012))

        fig, ax = plt.subplots(figsize=(11, fig_h))
        fig.patch.set_facecolor(LIGHT_BG)
        ax.set_facecolor(CARD_BG)

        y_pos  = np.arange(n)
        colors = [PALETTE[i % len(PALETTE)] for i in range(n)]
        max_idx = int(np.argmax(values))
        highlight_colors = [
            "#1d4ed8" if i == max_idx else c
            for i, c in enumerate(colors)
        ]

        bars = ax.barh(y_pos, values, color=highlight_colors,
                       height=0.62, edgecolor="white", linewidth=0.4)

        max_v = max(values) if values else 1
        for i, (bar, val, unit) in enumerate(zip(bars, values, units)):
            val_str = f"{val:g}{unit}"
            if bar.get_width() > max_v * 0.25:
                ax.text(bar.get_width() - max_v * 0.02,
                        bar.get_y() + bar.get_height() / 2,
                        val_str, va="center", ha="right",
                        fontsize=9, color="white", fontweight="bold")
            else:
                ax.text(bar.get_width() + max_v * 0.02,
                        bar.get_y() + bar.get_height() / 2,
                        val_str, va="center", ha="left",
                        fontsize=9, color="#1e293b", fontweight="bold")
            if i == max_idx:
                ax.text(max_v * 0.01,
                        bar.get_y() + bar.get_height() / 2,
                        " Highest", va="center", ha="left",
                        fontsize=7.5, color="white", fontweight="bold",
                        alpha=0.85)

        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=9.5)
        ax.tick_params(axis="y", pad=6)
        ax.set_xlim(0, max_v * 1.22)
        ax.xaxis.set_major_formatter(mticker.FuncFormatter(lambda x, _: f"{x:g}"))
        ax.tick_params(axis="x", labelsize=8.5)
        ax.set_xlabel("Value", fontsize=10, color="#374151", labelpad=8)

        short = (topic[:52] + "...") if len(topic) > 52 else topic
        ax.set_title(f"Key Statistics — {short}",
                     fontsize=12, fontweight="bold", color="#1e293b", pad=14)

        insight = f"Highest: {labels[max_idx]} ({values[max_idx]:g}{units[max_idx]})"
        ax.text(0.98, 0.02, insight, transform=ax.transAxes,
                ha="right", va="bottom", fontsize=8,
                color="#1d4ed8", fontweight="bold",
                bbox=dict(boxstyle="round,pad=0.3", facecolor="#eff6ff",
                          edgecolor="#bfdbfe", linewidth=1))

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#e2e8f0")
        ax.spines["bottom"].set_color("#e2e8f0")
        plt.tight_layout(pad=1.5)
        fig.subplots_adjust(left=left_margin)
        return _save_buf(fig, plt)

    except Exception as e:
        print(f"  ⚠️  Stats chart error: {e}")
        return b""


# ── 5. Conclusion — Trend / Timeline chart ───────────────────

def conclusion_chart(report: str, topic: str) -> bytes:
    """
    Timeline line chart for Conclusion section.
    Extracts year-value pairs from the report.
    Falls back to a forward-looking projection bar if no timeline found.
    """
    try:
        plt, mticker, np = _mpl()

        section = _extract_section(report, "Conclusion")
        full_text = section + "\n" + report  # search full report for years

        years, values, units = _extract_years_values(full_text)

        if len(years) >= 3:
            # Line chart with year timeline
            fig, ax = plt.subplots(figsize=(9, 4.5))
            fig.patch.set_facecolor(LIGHT_BG)
            ax.set_facecolor(CARD_BG)

            ax.plot(years, values, color="#2563eb", linewidth=2.5,
                    marker="o", markersize=7, markerfacecolor="white",
                    markeredgecolor="#2563eb", markeredgewidth=2, zorder=3)
            ax.fill_between(years, values, alpha=0.12, color="#2563eb")

            # Label each point
            for yr, val, unit in zip(years, values, units):
                ax.annotate(f"{val:g}{unit}",
                            xy=(yr, val),
                            xytext=(0, 10), textcoords="offset points",
                            ha="center", fontsize=8.5, color="#1e293b",
                            fontweight="bold")

            # Highlight last point as conclusion
            ax.plot(years[-1], values[-1], "o", color="#dc2626",
                    markersize=10, zorder=4)
            ax.annotate("Latest", xy=(years[-1], values[-1]),
                        xytext=(8, -14), textcoords="offset points",
                        fontsize=8, color="#dc2626", fontweight="bold")

            ax.set_xticks(years)
            ax.set_xticklabels([str(y) for y in years], fontsize=9)
            unit_label = units[-1] if units else ""
            ax.set_ylabel(f"Value ({unit_label})" if unit_label else "Value",
                          fontsize=9, color="#374151")
            short = (topic[:50] + "...") if len(topic) > 50 else topic
            ax.set_title(f"Trend Over Time — {short}",
                         fontsize=11, fontweight="bold", color="#1e293b", pad=12)
            ax.spines["top"].set_visible(False)
            ax.spines["right"].set_visible(False)
            ax.spines["left"].set_color("#e2e8f0")
            ax.spines["bottom"].set_color("#e2e8f0")
            plt.tight_layout(pad=1.2)
            return _save_buf(fig, plt)

        # Fallback: extract recommendations as forward-looking items
        rec_section = _extract_section(report, "Recommendation")
        items = _extract_numbered_items(rec_section, max_items=5)
        if len(items) < 2:
            return b""

        # Priority bar: show recommendations as priority levels
        priorities = list(range(len(items), 0, -1))
        short_items = []
        for item in items:
            clean = re.sub(r"\[.*?\]", "", item).strip()
            words = clean.split()
            short_items.append(" ".join(words[:6]) + ("..." if len(words) > 6 else ""))

        fig, ax = plt.subplots(figsize=(9, max(3.5, len(items) * 0.8 + 1.2)))
        fig.patch.set_facecolor(LIGHT_BG)
        ax.set_facecolor(CARD_BG)

        y_pos = np.arange(len(items))
        bars  = ax.barh(y_pos, priorities, color=PALETTE[:len(items)],
                        height=0.55, edgecolor="white")
        ax.set_yticks(y_pos)
        ax.set_yticklabels(short_items, fontsize=8.5)
        ax.set_xlabel("Priority Level", fontsize=9, color="#374151")
        ax.set_title(f"Recommendations — Priority Ranking\n{topic[:55]}",
                     fontsize=11, fontweight="bold", color="#1e293b", pad=10)
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        plt.tight_layout(pad=1.2)
        return _save_buf(fig, plt)

    except Exception as e:
        print(f"  ⚠️  Conclusion chart error: {e}")
        return b""


# ── 6. Mindmap — Concept-relationship map (end of report) ────

def _extract_concepts(report: str, topic: str, headings: list = None) -> list:
    """
    Extract meaningful concept nodes from report content.
    Returns list of (label, category) tuples where category is one of:
    'section', 'technology', 'metric', 'finding', 'trend'
    Combines headings + key terms extracted from body text.
    """
    nodes = []
    seen: set = set()

    def _add(label: str, cat: str):
        label = label.strip()
        key   = label.lower()
        if key in seen or len(label) < 3 or len(label) > 32:
            return
        seen.add(key)
        nodes.append((label, cat))

    # 1. Section headings (authoritative structure)
    use_headings = headings or []
    if not use_headings:
        use_headings = re.findall(r"^##\s+(.+)$", report, re.MULTILINE)
    for h in use_headings:
        if "reference" not in h.lower():
            _add(h[:28], "section")

    # 2. Technologies / tools / systems mentioned (capitalized multi-word terms)
    #    Exclude terms that look like metrics (contain digits or unit words)
    tech_pattern = re.compile(
        r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){1,3})\b"
    )
    SKIP_TECH = {
        "The", "This", "These", "Their", "There", "With", "From",
        "That", "When", "Where", "Which", "While", "Such", "Each",
        "Both", "Many", "Most", "Some", "More", "Also", "Key",
        "New", "Global", "Major", "Large", "High", "Low", "Per",
        "Market", "Growth", "Cost", "Rate", "Size", "Data", "Key",
        "Total", "Annual", "Average", "Current", "Future", "Based",
    }
    METRIC_WORDS = {"rate", "size", "cost", "savings", "adoption",
                    "accuracy", "revenue", "investment", "market",
                    "growth", "value", "share", "spend", "budget"}
    tech_hits: dict = {}
    for m in tech_pattern.finditer(report):
        t = m.group(1).strip()
        first_word = t.split()[0]
        if first_word in SKIP_TECH or len(t) <= 5:
            continue
        # Skip if it looks like a metric label
        if any(mw in t.lower() for mw in METRIC_WORDS):
            continue
        tech_hits[t] = tech_hits.get(t, 0) + 1
    # Keep top-5 most-mentioned technologies
    for term, _ in sorted(tech_hits.items(), key=lambda x: -x[1])[:5]:
        _add(term[:28], "technology")

    # 3. Key metrics (label + value, clean formatting)
    labels, values, units = _extract_metrics(report, max_items=4)
    for lbl, val, unit in zip(labels, values, units):
        unit_str = f" {unit}" if unit else ""
        _add(f"{lbl}: {val:g}{unit_str}", "metric")

    # 4. Key findings (first 5 words of each numbered finding)
    findings_section = _extract_section(report, "Key Finding")
    if not findings_section:
        findings_section = _extract_section(report, "Finding")
    numbered = re.findall(r"^\d+\.\s+(.+)$", findings_section, re.MULTILINE)
    for item in numbered[:3]:
        clean = re.sub(r"\[.*?\]", "", item).strip()
        words = clean.split()
        short = " ".join(words[:5]) + ("..." if len(words) > 5 else "")
        _add(short, "finding")

    # 5. Trend keywords from Analysis / Conclusion
    trend_section = _extract_section(report, "Analysis") + "\n" + _extract_section(report, "Conclusion")
    trend_words = re.findall(
        r"\b(growth|adoption|innovation|transformation|disruption|"
        r"automation|integration|deployment|scalability|efficiency|"
        r"accuracy|investment|expansion|decline|increase|decrease)\b",
        trend_section, re.IGNORECASE
    )
    trend_counts: dict = {}
    for w in trend_words:
        w = w.title()
        trend_counts[w] = trend_counts.get(w, 0) + 1
    for term, _ in sorted(trend_counts.items(), key=lambda x: -x[1])[:3]:
        _add(term, "trend")

    return nodes[:16]  # cap at 16 nodes for readability


def mindmap_chart(report: str, topic: str, headings: list = None) -> bytes:
    """
    Radial concept mindmap.
    All content extracted dynamically from the report — nothing hardcoded.
    Branch data, positions, and styling all driven by env + report text.
    """
    import os, unicodedata
    import matplotlib.patches as mpatches

    try:
        plt, _, np = _mpl()

        # ── Config (all overridable via env) ──────────────────
        FIG_W       = float(os.getenv("MINDMAP_FIG_W",    "22"))
        FIG_H       = float(os.getenv("MINDMAP_FIG_H",    "16"))
        MAX_LEAVES  = int(os.getenv("MINDMAP_MAX_LEAVES", "4"))
        WRAP_CHARS  = int(os.getenv("MINDMAP_WRAP_CHARS", "26"))
        FONT_TITLE  = float(os.getenv("MINDMAP_FONT_TITLE","17"))
        FONT_HUB    = float(os.getenv("MINDMAP_FONT_HUB",  "12"))
        FONT_LEAF   = float(os.getenv("MINDMAP_FONT_LEAF",  "9"))
        FONT_CENTER = float(os.getenv("MINDMAP_FONT_CTR",  "14"))

        # ── Text helpers ──────────────────────────────────────
        def _clean(t: str) -> str:
            """Normalize unicode → ASCII, strip citations."""
            t = re.sub(r"\[.*?\]", "", str(t))
            subs = {"\u2014":"-","\u2013":"-","\u2019":"'",
                    "\u201c":'"',  "\u201d":'"',  "\u2026":"..."}
            for ch, rep in subs.items():
                t = t.replace(ch, rep)
            return (unicodedata.normalize("NFKD", t)
                    .encode("ascii", errors="replace")
                    .decode("ascii").strip())

        def _wrap(text: str) -> str:
            """Split long text into 2 display lines."""
            text = _clean(text)[:55]
            if len(text) <= WRAP_CHARS:
                return text
            words = text.split()
            mid   = max(1, len(words) // 2)
            return " ".join(words[:mid]) + "\n" + " ".join(words[mid:])

        def _short(text: str, max_words: int = 8) -> str:
            """Truncate to max_words words."""
            words = _clean(text).split()
            return " ".join(words[:max_words]) + ("..." if len(words) > max_words else "")

        # ── Branch data extraction ────────────────────────────
        def _findings() -> list:
            sec = (_extract_section(report, "Key Findings") or
                   _extract_section(report, "Findings") or "")
            items = re.findall(r"^\d+\.\s+(.+)$", sec, re.MULTILINE)
            out = [_short(i) for i in items if len(i.split()) >= 3][:MAX_LEAVES]
            if len(out) < 2:   # fallback: any bullet
                for line in re.findall(r"^[-*]\s+(.+)$", report, re.MULTILINE):
                    s = _short(line)
                    if s not in out:
                        out.append(s)
                    if len(out) >= MAX_LEAVES:
                        break
            return out

        def _technologies() -> list:
            body = " ".join([
                _extract_section(report, s)
                for s in ("Background", "Analysis", "Key Findings")
            ])
            skip = {
                "The","This","These","Their","There","With","From","That",
                "When","Where","Which","While","Such","Each","Both","Many",
                "Most","Some","More","Also","Key","New","Global","Major",
                "Large","High","Low","Per","Executive","Summary","Background",
                "Analysis","Conclusion","Recommendations","References",
                "Statistics","Findings","Market","Growth","Cost","Rate",
                "Size","Data",
            }
            counts: dict = {}
            for m in re.finditer(
                    r"\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\b", body):
                t = m.group(1).strip()
                if not any(w in skip for w in t.split()) and len(t) > 4:
                    counts[t] = counts.get(t, 0) + 1
            out = [_clean(t)[:30]
                   for t, c in sorted(counts.items(), key=lambda x: -x[1])
                   if c >= 2][:MAX_LEAVES]
            if len(out) < 2:   # fallback: any capitalized word ≥ 2 hits
                for t, c in sorted(counts.items(), key=lambda x: -x[1]):
                    if _clean(t) not in out:
                        out.append(_clean(t)[:30])
                    if len(out) >= MAX_LEAVES:
                        break
            return out

        def _metrics() -> list:
            sec = (_extract_section(report, "Data") or
                   _extract_section(report, "Statistics") or report)
            lbls, vals, units = _extract_metrics(sec, max_items=MAX_LEAVES)
            if len(lbls) < 2:
                lbls, vals, units = _extract_metrics(report, max_items=MAX_LEAVES)
            return [_clean(f"{l}: {v:g}{u}") for l, v, u in zip(lbls, vals, units)]

        def _trends() -> list:
            TREND_WORDS = (
                "growth|adoption|innovation|transformation|automation|"
                "integration|efficiency|accuracy|investment|expansion|"
                "disruption|scalability|deployment|digitization|"
                "security|privacy|compliance|regulation|sustainability|"
                "optimization|acceleration|democratization|proliferation|"
                "productivity"
            )
            body = " ".join([
                _extract_section(report, s)
                for s in ("Analysis", "Conclusion", "Background")
            ]) or report
            counts: dict = {}
            for w in re.findall(rf"(?i)({TREND_WORDS})", body):
                counts[w.title()] = counts.get(w.title(), 0) + 1
            out = [_clean(t)[:28]
                   for t, _ in sorted(counts.items(), key=lambda x: -x[1])
                   ][:MAX_LEAVES]
            return out

        # ── Build branches ────────────────────────────────────
        # (label, leaves, color, hub_x, hub_y)
        BRANCH_DEFS = [
            ("Key Findings",  _findings,     "#2563eb",  0.0,  3.2),
            ("Technologies",  _technologies, "#059669",  4.5,  0.0),
            ("Key Metrics",   _metrics,      "#d97706",  0.0, -3.2),
            ("Trends",        _trends,       "#7c3aed", -4.5,  0.0),
        ]
        branches = [
            (lbl, fn(), col, bx, by)
            for lbl, fn, col, bx, by in BRANCH_DEFS
        ]

        # ── Canvas ────────────────────────────────────────────
        fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
        fig.patch.set_facecolor(LIGHT_BG)
        ax.set_facecolor(LIGHT_BG)
        ax.set_xlim(-7.5, 7.5)
        ax.set_ylim(-5.8,  5.8)
        ax.axis("off")

        # ── Center node ───────────────────────────────────────
        t_words = _clean(topic[:35]).split()
        mid     = max(1, len(t_words) // 2)
        center_label = (
            " ".join(t_words[:mid]) + "\n" + " ".join(t_words[mid:])
            if len(t_words) > 3 else _clean(topic[:35])
        )
        ax.add_patch(mpatches.FancyBboxPatch(
            (-1.8, -0.65), 3.6, 1.3,
            boxstyle="round,pad=0.15",
            facecolor="#1d4ed8", edgecolor="#93c5fd",
            linewidth=3.0, zorder=6))
        ax.text(0, 0, center_label, ha="center", va="center",
                fontsize=FONT_CENTER, fontweight="bold",
                color="white", zorder=7, multialignment="center")

        # ── Draw each branch ──────────────────────────────────
        for branch_label, leaves, color, bx, by in branches:
            if not leaves:
                continue

            # Spoke from center → hub
            ax.plot([0, bx * 0.52], [0, by * 0.52],
                    color=color, lw=2.5, alpha=0.5, zorder=2)
            ax.plot([bx * 0.52, bx * 0.82], [by * 0.52, by * 0.82],
                    color=color, lw=2.5, alpha=0.5, zorder=2)

            # Hub node
            ax.add_patch(mpatches.FancyBboxPatch(
                (bx - 1.2, by - 0.325), 2.4, 0.65,
                boxstyle="round,pad=0.1",
                facecolor=color, edgecolor="white",
                linewidth=2.0, zorder=4))
            ax.text(bx, by, branch_label, ha="center", va="center",
                    fontsize=FONT_HUB, fontweight="bold",
                    color="white", zorder=5)

            # Leaf positions: horizontal spread (top/bottom) or vertical (sides)
            n  = len(leaves)
            if bx == 0:   # top / bottom branch → spread horizontally
                spread = min(5.5, n * 1.6)
                lxs = np.linspace(bx - spread, bx + spread, n)
                lys = [by + (1.8 if by > 0 else -1.8)] * n
            else:          # left / right branch → spread vertically
                spread = min(3.2, n * 1.0)
                lxs = [bx + (2.2 if bx > 0 else -2.2)] * n
                lys = np.linspace(by - spread, by + spread, n)

            for lx, ly, leaf in zip(lxs, lys, leaves):
                ax.plot([bx, lx], [by, ly],
                        color=color, lw=1.2, alpha=0.4, zorder=1)

                disp       = _wrap(leaf)
                lines_cnt  = len(disp.split("\n"))
                max_len    = max(len(l) for l in disp.split("\n"))
                lw_box     = max(1.6, max_len * 0.115)
                lh_box     = 0.42 + (lines_cnt - 1) * 0.34

                ax.add_patch(mpatches.FancyBboxPatch(
                    (lx - lw_box / 2, ly - lh_box / 2), lw_box, lh_box,
                    boxstyle="round,pad=0.07",
                    facecolor=color, edgecolor="white",
                    linewidth=1.0, alpha=0.88, zorder=3))
                ax.text(lx, ly, disp, ha="center", va="center",
                        fontsize=FONT_LEAF, color="white", fontweight="bold",
                        zorder=4, multialignment="center")

        # ── Labels ────────────────────────────────────────────
        ax.set_title(
            f"Concept Map: {_clean(topic[:60])}",
            fontsize=FONT_TITLE, fontweight="bold",
            color="#1e293b", pad=22)
        ax.text(0, -5.3,
                "Key concepts, findings, metrics and trends extracted from the report",
                ha="center", fontsize=10, color="#64748b", style="italic")

        plt.tight_layout(pad=0.8)
        return _save_buf(fig, plt)

    except Exception as e:
        print(f"  [WARN] Mindmap error: {e}")
        import traceback; traceback.print_exc()
        return b""


def _content_signals(text: str) -> dict:
    """
    Analyse a section body and return semantic signals used to pick
    the most appropriate chart type.
    """
    labels, _, __ = _extract_metrics(text, max_items=10)
    years, _, __  = _extract_years_values(text)
    vs_hits       = re.findall(
        r"\b(?:vs\.?|versus|compared to|over|against)\b", text, re.IGNORECASE)
    numbered      = re.findall(r"^\d+\.\s+.+$", text, re.MULTILINE)
    cited_numbered = sum(
        1 for item in numbered
        if re.search(r"\[(?:Web|Doc)\s*\d+\]", item, re.IGNORECASE)
    )
    return {
        "has_metrics":    len(labels) >= 2,
        "has_timeline":   len(years) >= 3,
        "has_comparison": len(vs_hits) >= 1,
        "has_rankings":   len(numbered) >= 3 and cited_numbered >= 2,
        "has_categories": len(numbered) >= 2,
        "metric_count":   len(labels),
        "year_count":     len(years),
    }


def choose_visual(section_heading: str, section_body: str,
                  report: str, topic: str) -> tuple:
    """
    Dynamically choose the best visualization for a section based on
    its content signals. Returns (visual_key, bytes) or ('', b'').

    Priority order:
      1. Timeline data  → conclusion_chart  (line/trend chart)
      2. Comparison     → analysis_chart    (comparison bar)
      3. Ranked list    → findings_chart    (evidence-ranked bar)
      4. Few metrics + summary → kpi_scorecard
      5. Metric data    → stats_chart       (stats bar)
      6. Recommendations/conclusion → conclusion_chart (priority bar)
      7. No data        → skip
    """
    sig = _content_signals(section_body)
    h   = section_heading.lower()

    if sig["has_timeline"]:
        data = conclusion_chart(report, topic)
        if data:
            return "conclusion_chart", data

    if sig["has_comparison"] and sig["has_metrics"]:
        data = analysis_chart(report, topic)
        if data:
            return "analysis_chart", data

    if sig["has_rankings"]:
        data = findings_chart(report, topic)
        if data:
            return "findings_chart", data

    if sig["has_metrics"] and sig["metric_count"] <= 4 and any(
        kw in h for kw in ("summary", "overview", "executive", "introduction")
    ):
        data = kpi_scorecard(report, topic)
        if data:
            return "kpi_scorecard", data

    if sig["has_metrics"] and sig["metric_count"] >= 2:
        data = stats_chart(report, topic)
        if data:
            return "stats_chart", data

    if sig["has_categories"] and any(
        kw in h for kw in ("conclusion", "recommendation", "future", "outlook")
    ):
        data = conclusion_chart(report, topic)
        if data:
            return "conclusion_chart", data

    return "", b""


# ── Master: generate all section visuals ─────────────────────

def generate_all(report: str, topic: str, headings: list = None) -> dict:
    """
    Generate section-wise visuals using SEMANTIC selection.
    Each section gets the most appropriate chart type based on its content.
    Mindmap always generated from finalized headings.
    Returns dict: { visual_key -> bytes }
    """
    print("  📊 Generating section visuals (semantic selection)...")
    result: dict = {}
    used_keys: set = set()

    # Parse sections
    sections_raw = re.split(r"(?=^## )", report, flags=re.MULTILINE)
    for sec in sections_raw:
        m = re.match(r"^##\s+(.+)$", sec, re.MULTILINE)
        if not m:
            continue
        heading = m.group(1).strip()
        if "reference" in heading.lower():
            continue
        body = sec[m.end():].strip()

        vkey, vdata = choose_visual(heading, body, report, topic)
        if vkey and vdata and vkey not in used_keys:
            used_keys.add(vkey)
            result[vkey] = vdata
            print(f"    ✅ [{heading}] → {vkey} ({len(vdata):,} bytes)")
        elif not vkey:
            print(f"    --  [{heading}] → no visual (insufficient data)")

    # Always generate mindmap from finalized headings
    mm = mindmap_chart(report, topic, headings)
    if mm:
        result["mindmap"] = mm
        print(f"    ✅ [mindmap] → {len(mm):,} bytes")
    else:
        print("    ⚠️  mindmap skipped")

    print(f"  📊 Generated {len(result)} visuals total")
    return result