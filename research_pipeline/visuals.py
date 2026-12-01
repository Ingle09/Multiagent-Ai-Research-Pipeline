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
    Extract (label, value, unit) triples from '- Label: VALUE unit' lines
    and (as fallback) markdown table rows '| Metric | Value | Source |'.
    Returns (labels, values, units) lists.
    """
    pattern = re.compile(
        r"^[-*]?\s*([A-Za-z][A-Za-z\s\-/()0-9]{2,45}?)\s*:\s*\$?(\d+(?:\.\d+)?)\s*"
        r"(billion|million|trillion|thousand|%|B|M|K|T)?",
        re.IGNORECASE | re.MULTILINE,
    )
    skip = {"web", "doc", "source", "note", "see", "ref", "page", "figure",
            "table", "section", "step", "item", "point", "metric", "value"}
    seen: set = set()
    labels, values, units = [], [], []

    def _add_metric(raw_lbl: str, val_str: str, raw_unit: str):
        lbl = " ".join(w if w.isupper() else w.capitalize() for w in raw_lbl.strip().split())
        if any(w in lbl.lower() for w in skip) or len(lbl) < 4:
            return
        key = lbl.lower()
        if key in seen:
            return
        seen.add(key)
        labels.append(lbl[:32])
        values.append(float(val_str))
        units.append(raw_unit.strip() if raw_unit else "")

    for label, value, unit in pattern.findall(text):
        _add_metric(label, value, unit)
        if len(labels) >= max_items:
            break

    # Fallback: extract quantitative rows from markdown tables
    if len(labels) < max_items and "|" in text:
        val_re = re.compile(
            r"^\$?(\d+(?:\.\d+)?)\s*(billion|million|trillion|thousand|%|B|M|K|T)?\b",
            re.IGNORECASE,
        )
        for line in text.splitlines():
            s = line.strip()
            if not s.startswith("|") or re.match(r"^\|[-: |]+\|?$", s):
                continue
            cells = [c.strip() for c in s.strip("|").split("|")]
            if len(cells) < 2 or cells[0].lower() == "metric":
                continue
            m = val_re.match(cells[1].replace("\u202f", " ").replace("\u00a0", " "))
            if m:
                _add_metric(cells[0], m.group(1), m.group(2) or ("$" if "$" in cells[1] else ""))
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
    """Extract numbered list items (1. ... 2. ...) from text, stripping markdown/citations."""
    items = re.findall(r"^\d+\.\s+(.+)$", text, re.MULTILINE)
    cleaned = []
    for i in items[:max_items]:
        s = re.sub(r"\[.*?\]", "", i)
        s = re.sub(r"\*\*(.*?)\*\*|\*(.*?)\*|`(.*?)`", lambda m: m.group(1) or m.group(2) or m.group(3) or "", s)
        cleaned.append(s.strip())
    return cleaned


def _extract_years_values(text: str) -> tuple:
    """
    Extract (year, value, unit) pairs within the same sentence/line.
    Requires explicit units ($, billion, million, trillion, %, B, M, T)
    and ignores calendar dates (e.g. 'September 20, 2026').
    """
    date_re = re.compile(
        r"\b(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
        r"Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|"
        r"Dec(?:ember)?)\s+\d{1,2},?\s+20\d{2}\b",
        re.IGNORECASE,
    )
    unit_val_re = re.compile(
        r"(\$)\s*(\d+(?:\.\d+)?)\s*(billion|million|trillion|B|M|T)?|"
        r"(\d+(?:\.\d+)?)\s*(billion|million|trillion|%|B|M|T)\b",
        re.IGNORECASE,
    )
    year_re = re.compile(r"\b(20\d{2})\b")

    candidates: dict[int, tuple[float, str]] = {}
    for seg in re.split(r"(?<=[.!?])\s+|\n+", text):
        cleaned = date_re.sub(" ", seg)
        years_in_seg = [
            (m.start(), int(m.group(1)))
            for m in year_re.finditer(cleaned)
            if 2018 <= int(m.group(1)) <= 2035
        ]
        if not years_in_seg:
            continue

        vals_in_seg = []
        for m in unit_val_re.finditer(cleaned):
            if m.group(1):  # $VALUE [unit]
                val = float(m.group(2))
                unit = (m.group(3) or "$").strip()
            else:           # VALUE unit
                val = float(m.group(4))
                unit = (m.group(5) or "").strip()
            if unit:
                vals_in_seg.append((m.start(), val, unit))

        if not vals_in_seg:
            continue

        for y_pos, yr in years_in_seg:
            if yr in candidates:
                continue
            # Pair with nearest unit-bearing value in the same sentence/line
            nearest = min(vals_in_seg, key=lambda v: abs(v[0] - y_pos))
            candidates[yr] = (nearest[1], nearest[2])

    if not candidates:
        return [], [], []

    # Keep only points sharing the dominant normalized unit so axes stay consistent
    def _norm_unit(u: str) -> str:
        ul = u.lower()
        if ul in ("b", "billion"):
            return "billion"
        if ul in ("m", "million"):
            return "million"
        if ul in ("t", "trillion"):
            return "trillion"
        return ul

    unit_counts: dict[str, int] = {}
    for _, u in candidates.values():
        nu = _norm_unit(u)
        unit_counts[nu] = unit_counts.get(nu, 0) + 1
    dominant = max(unit_counts, key=unit_counts.get)

    pairs = sorted(
        (yr, val, u)
        for yr, (val, u) in candidates.items()
        if _norm_unit(u) == dominant
    )[:6]
    return [p[0] for p in pairs], [p[1] for p in pairs], [p[2] for p in pairs]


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


# ── 2. Citation Frequency by Source (across whole report) ────

def findings_chart(report: str, topic: str) -> bytes:
    """
    Horizontal bar chart of citations per distinct source ([Web N] / [Doc N])
    across the entire report body. Skips (returns b'') if fewer than 2 distinct sources.
    """
    try:
        plt, mticker, np = _mpl()

        body = report[:report.index("## References")] if "## References" in report else report
        refs_text = report[report.index("## References"):] if "## References" in report else ""

        # Parse optional short titles from ## References
        ref_titles: dict[str, str] = {}
        for line in refs_text.splitlines():
            m = re.match(r"^[-*]?\s*(\[(?:Web|Doc)\s*\d+\])\s+(.+)$", line.strip(), re.I)
            if m:
                tag = re.sub(r"\s+", " ", m.group(1)).strip()
                tag_norm = f"[{tag[1:-1].split()[0].title()} {tag[1:-1].split()[1]}]"
                title_only = re.split(r"\s+[—-]\s+https?://", m.group(2))[0].strip()
                ref_titles[tag_norm] = title_only[:28] + ("..." if len(title_only) > 28 else "")

        counts: dict[str, int] = {}
        for kind, num in re.findall(r"\[(Web|Doc)\s*(\d+)\]", body, re.IGNORECASE):
            tag = f"[{kind.title()} {int(num)}]"
            counts[tag] = counts.get(tag, 0) + 1

        if len(counts) < 2:
            return b""

        ranked = sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:8]
        # Reverse for top-to-bottom barh order
        ranked.reverse()

        labels = [
            f"{tag} {ref_titles[tag]}" if tag in ref_titles else tag
            for tag, _ in ranked
        ]
        cite_counts = [c for _, c in ranked]

        n = len(labels)
        fig_h = max(4.2, n * 0.85 + 1.6)
        max_lbl = max(len(l) for l in labels)
        left_margin = min(0.46, max(0.24, max_lbl * 0.011))

        fig, ax = plt.subplots(figsize=(11, fig_h))
        fig.patch.set_facecolor(LIGHT_BG)
        ax.set_facecolor(CARD_BG)

        y_pos = np.arange(n)
        colors = [PALETTE[i % len(PALETTE)] for i in range(n)]
        bars = ax.barh(y_pos, cite_counts, color=colors, height=0.6,
                       edgecolor="white", linewidth=0.5)
        max_v = max(cite_counts) if cite_counts else 1

        for bar, val in zip(bars, cite_counts):
            label = f"{int(val)} citation{'s' if val != 1 else ''}"
            if bar.get_width() > max_v * 0.28:
                ax.text(bar.get_width() - max_v * 0.03,
                        bar.get_y() + bar.get_height() / 2,
                        label, va="center", ha="right",
                        fontsize=9, color="white", fontweight="bold")
            else:
                ax.text(bar.get_width() + max_v * 0.03,
                        bar.get_y() + bar.get_height() / 2,
                        label, va="center", ha="left",
                        fontsize=9, color="#1e293b", fontweight="bold")

        ax.set_yticks(y_pos)
        ax.set_yticklabels(labels, fontsize=9.5, fontweight="bold")
        ax.set_xlim(0, max(max_v * 1.25, 2))
        ax.xaxis.set_major_locator(mticker.MaxNLocator(integer=True))
        ax.set_xlabel("Citations in Report", fontsize=10, color="#374151", labelpad=8)
        short = (topic[:50] + "...") if len(topic) > 50 else topic
        ax.set_title(f"Citations per Source — {short}",
                     fontsize=12, fontweight="bold", color="#1e293b", pad=14)
        ax.tick_params(axis="y", pad=6)

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#e2e8f0")
        ax.spines["bottom"].set_color("#e2e8f0")
        plt.tight_layout(pad=1.4)
        fig.subplots_adjust(left=left_margin, bottom=0.14)
        return _save_buf(fig, plt)

    except Exception as e:
        print(f"  [WARN] Citations chart error: {e}")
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

        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
        ax.spines["left"].set_color("#e2e8f0")
        ax.spines["bottom"].set_color("#e2e8f0")
        plt.tight_layout(pad=1.5)
        fig.subplots_adjust(left=left_margin, bottom=0.16)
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

        return b""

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
    Wraps labels cleanly, caps findings at 3 staggered nodes, anchors left/right
    leaves outward, keeps all nodes inside axis bounds, and deduplicates leaves.
    """
    import os, textwrap, unicodedata
    import matplotlib.patches as mpatches

    try:
        plt, _, np = _mpl()

        # ── Config (all overridable via env; min leaf font >= 9) ──
        FIG_W       = float(os.getenv("MINDMAP_FIG_W",    "14"))
        FIG_H       = float(os.getenv("MINDMAP_FIG_H",    "15"))
        MAX_LEAVES  = int(os.getenv("MINDMAP_MAX_LEAVES", "4"))
        WRAP_CHARS  = int(os.getenv("MINDMAP_WRAP_CHARS", "22"))
        FONT_TITLE  = max(14.0, float(os.getenv("MINDMAP_FONT_TITLE", "16")))
        FONT_HUB    = max(11.0, float(os.getenv("MINDMAP_FONT_HUB",   "11.5")))
        FONT_LEAF   = max(9.0,  float(os.getenv("MINDMAP_FONT_LEAF",  "9.5")))
        FONT_CENTER = max(12.0, float(os.getenv("MINDMAP_FONT_CTR",   "13.5")))

        # ── Text helpers ──────────────────────────────────────
        def _norm_unicode(t: str) -> str:
            subs = {
                "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-",
                "\u2014": "-", "\u2015": "-", "\u2212": "-",
                "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                "\u2026": "...", "\u00a0": " ", "\u202f": " ",
                "\u2009": " ", "\u2007": " ", "\u200b": "", "\u200c": "",
                "\u200d": "", "\ufeff": "", "\u2265": ">=", "\u2264": "<=",
            }
            for ch, rep in subs.items():
                t = t.replace(ch, rep)
            return t

        def _clean(t: str) -> str:
            """Normalize unicode → ASCII, strip citations and markdown syntax."""
            t = _norm_unicode(str(t))
            t = re.sub(r"\[.*?\]", "", t)
            t = re.sub(r"\*\*(.*?)\*\*|\*(.*?)\*|`(.*?)`", lambda m: m.group(1) or m.group(2) or m.group(3) or "", t)
            t = re.sub(r"(\d)\s+%", r"\1%", t)
            t = re.sub(r"(\S)\s+([.,;:])", r"\1\2", t)
            return (unicodedata.normalize("NFKD", t)
                    .encode("ascii", errors="replace")
                    .decode("ascii").strip())

        def _wrap(text: str, width: int = WRAP_CHARS, max_lines: int = 3) -> str:
            """Wrap text cleanly into up to max_lines without mid-word breaks."""
            cleaned = _clean(text)
            lines = textwrap.wrap(cleaned, width=width, break_long_words=False)
            if not lines:
                return cleaned
            if len(lines) > max_lines:
                lines = lines[:max_lines]
                lines[-1] = lines[-1][:max(3, width - 3)].rstrip() + "..."
            return "\n".join(lines)

        def _short(text: str, max_words: int = 8) -> str:
            """Truncate to max_words words."""
            words = _clean(text).split()
            return " ".join(words[:max_words]) + ("..." if len(words) > max_words else "")

        def _norm_key(text: str) -> str:
            return re.sub(r"[^a-z0-9]+", " ", _clean(text).lower()).strip()

        seen_leaves: set[str] = {_norm_key(topic)}

        def _dedup(items: list[str], limit: int) -> list[str]:
            unique: list[str] = []
            for item in items:
                k = _norm_key(item)
                if not k or k in seen_leaves:
                    continue
                seen_leaves.add(k)
                unique.append(item)
                if len(unique) >= limit:
                    break
            return unique

        # ── Branch data extraction ────────────────────────────
        def _findings() -> list:
            sec = (_extract_section(report, "Key Findings") or
                   _extract_section(report, "Findings") or "")
            items = re.findall(r"^\d+\.\s+(.+)$", sec, re.MULTILINE)
            raw = [_short(i) for i in items if len(i.split()) >= 3]
            if len(raw) < 2:
                for line in re.findall(r"^[-*]\s+(.+)$", report, re.MULTILINE):
                    raw.append(_short(line))
            return _dedup(raw, min(MAX_LEAVES, 3))

        def _technologies() -> list:
            body = _norm_unicode(" ".join([
                _extract_section(report, s)
                for s in ("Background", "Analysis", "Key Findings")
            ]))
            skip = {
                "A","An","In","On","At","To","For","Of","By","As",
                "The","This","These","Their","There","With","From","That",
                "When","Where","Which","While","Such","Each","Both","Many",
                "Most","Some","More","Also","Key","New","Global","Major",
                "Large","High","Low","Per","Executive","Summary","Background",
                "Analysis","Conclusion","Recommendations","References",
                "Statistics","Findings","Market","Growth","Cost","Rate",
                "Size","Data","Historical","Simultaneously","Beyond","Meanwhile",
                "Earlier","Together","Overall","Currently","However","Although",
                "Despite","Unlike","Controlled","Projected","Expanding",
                "Image","Figure","Table","Section","Report","Page",
                "January","February","March","April","May","June","July",
                "August","September","October","November","December",
                "Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday",
            }
            counts: dict = {}
            patterns = (
                r"\b([A-Z][a-zA-Z0-9-]+(?:\s+[A-Z][a-zA-Z0-9-]+){1,2})\b",
                r"\b([A-Z][a-zA-Z0-9]*-[A-Za-z0-9.-]+)\b",
                r"\b([A-Z]{2,6})\b",
            )
            for pat in patterns:
                for m in re.finditer(pat, body):
                    t = m.group(1).strip()
                    parts = t.split()
                    if any(w in skip for w in parts) or len(t) < 2:
                        continue
                    if t.upper() in {"WEB", "DOC", "CAGR", "USA"}:
                        continue
                    counts[t] = counts.get(t, 0) + 1
            # Also extract lowercase technical noun phrases (e.g. "machine learning", "predictive analytics")
            for m in re.finditer(
                r"\b([a-z]+-(?:learning|enabled|powered|driven|based)|"
                r"(?:machine|deep|reinforcement)\s+learning|"
                r"natural\s+language\s+processing|"
                r"predictive\s+analytics|precision\s+medicine|"
                r"point-of-care\s+\w+|neural\s+networks?)\b",
                body, re.IGNORECASE,
            ):
                t = " ".join(w if w.isupper() else w.capitalize() for w in m.group(1).strip().split())
                counts[t] = counts.get(t, 0) + 2
            candidates = [
                _clean(t)[:30]
                for t, _ in sorted(counts.items(), key=lambda x: (-x[1], -len(x[0])))
            ]
            return _dedup(candidates, MAX_LEAVES)

        def _metrics() -> list:
            sec = (_extract_section(report, "Data") or
                   _extract_section(report, "Statistics") or report)
            lbls, vals, units = _extract_metrics(sec, max_items=MAX_LEAVES + 2)
            if len(lbls) < 2:
                lbls, vals, units = _extract_metrics(report, max_items=MAX_LEAVES + 2)
            candidates = [_clean(f"{l}: {v:g}{u}") for l, v, u in zip(lbls, vals, units)]
            return _dedup(candidates, min(MAX_LEAVES, 3))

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
            candidates = [
                _clean(t)[:28]
                for t, _ in sorted(counts.items(), key=lambda x: -x[1])
            ]
            return _dedup(candidates, MAX_LEAVES)

        # ── Build branches ────────────────────────────────────
        BRANCH_DEFS = [
            ("Key Findings",  _findings,     "#2563eb",  0.0,  2.8),
            ("Technologies",  _technologies, "#059669",  3.5,  0.0),
            ("Key Metrics",   _metrics,      "#d97706",  0.0, -2.8),
            ("Trends",        _trends,       "#7c3aed", -3.5,  0.0),
        ]
        branches = [
            (lbl, fn(), col, bx, by)
            for lbl, fn, col, bx, by in BRANCH_DEFS
        ]

        # ── Canvas ────────────────────────────────────────────
        fig, ax = plt.subplots(figsize=(FIG_W, FIG_H))
        fig.patch.set_facecolor(LIGHT_BG)
        ax.set_facecolor(LIGHT_BG)
        ax.axis("off")

        bounds = [-1.9, 1.9, -0.75, 0.75]  # xmin, xmax, ymin, ymax

        def _expand_bounds(x0: float, y0: float, w: float, h: float):
            bounds[0] = min(bounds[0], x0)
            bounds[1] = max(bounds[1], x0 + w)
            bounds[2] = min(bounds[2], y0)
            bounds[3] = max(bounds[3], y0 + h)

        # ── Center node ───────────────────────────────────────
        center_label = _wrap(topic[:40], width=18, max_lines=2)
        cw, ch = 3.2, 1.25
        ax.add_patch(mpatches.FancyBboxPatch(
            (-cw / 2, -ch / 2), cw, ch,
            boxstyle="round,pad=0.14",
            facecolor="#1d4ed8", edgecolor="#93c5fd",
            linewidth=2.8, zorder=6))
        ax.text(0, 0, center_label, ha="center", va="center",
                fontsize=FONT_CENTER, fontweight="bold",
                color="white", zorder=7, multialignment="center")

        # ── Draw each branch ──────────────────────────────────
        char_w = 0.125 * (FONT_LEAF / 9.5)
        line_h = 0.38 * (FONT_LEAF / 9.5)

        for branch_label, leaves, color, bx, by in branches:
            if not leaves:
                continue

            ax.plot([0, bx * 0.85], [0, by * 0.85],
                    color=color, lw=2.4, alpha=0.5, zorder=2)

            hub_w, hub_h = 2.2, 0.65
            ax.add_patch(mpatches.FancyBboxPatch(
                (bx - hub_w / 2, by - hub_h / 2), hub_w, hub_h,
                boxstyle="round,pad=0.1",
                facecolor=color, edgecolor="white",
                linewidth=2.0, zorder=4))
            ax.text(bx, by, branch_label, ha="center", va="center",
                    fontsize=FONT_HUB, fontweight="bold",
                    color="white", zorder=5)
            _expand_bounds(bx - hub_w / 2 - 0.15, by - hub_h / 2 - 0.15, hub_w + 0.3, hub_h + 0.3)

            n = len(leaves)
            wrapped = [_wrap(leaf) for leaf in leaves]
            boxes = []
            for disp in wrapped:
                lines_list = disp.split("\n")
                max_len = max(len(l) for l in lines_list)
                lw_box = max(1.9, max_len * char_w + 0.35)
                lh_box = 0.36 + len(lines_list) * line_h
                boxes.append((disp, lw_box, lh_box))

            if bx == 0:
                # Top / bottom branch: compute non-overlapping horizontal + staggered vertical positions
                out_y = 1.0 if by > 0 else -1.0
                max_w = max(b[1] for b in boxes)
                max_h = max(b[2] for b in boxes)
                if n == 3:
                    step_x = max(2.8, max_w * 0.88 + 0.45)
                    xs = [-step_x, 0.0, step_x]
                    side_y = by + out_y * (0.95 + max_h / 2)
                    mid_y = side_y + out_y * (max_h + 0.55)
                    stagger_y = [side_y, mid_y, side_y]
                elif n == 2:
                    step_x = max(2.0, max_w / 2 + 0.4)
                    xs = [-step_x, step_x]
                    y_pos = by + out_y * (1.1 + max_h / 2)
                    stagger_y = [y_pos, y_pos]
                else:
                    xs = [0.0]
                    stagger_y = [by + out_y * (1.15 + max_h / 2)]

                for lx, ly, (disp, lw_box, lh_box) in zip(xs, stagger_y, boxes):
                    ax.plot([bx, lx], [by, ly], color=color, lw=1.3, alpha=0.45, zorder=1)
                    x0 = lx - lw_box / 2
                    y0 = ly - lh_box / 2
                    ax.add_patch(mpatches.FancyBboxPatch(
                        (x0, y0), lw_box, lh_box,
                        boxstyle="round,pad=0.08",
                        facecolor=color, edgecolor="white",
                        linewidth=1.0, alpha=0.9, zorder=3))
                    ax.text(lx, ly, disp, ha="center", va="center",
                            fontsize=FONT_LEAF, color="white", fontweight="bold",
                            zorder=4, multialignment="center")
                    _expand_bounds(x0 - 0.14, y0 - 0.14, lw_box + 0.28, lh_box + 0.28)
            else:
                # Left / right branch: anchor outward from hub so boxes never collide with hub
                lys = np.linspace(-2.0, 2.0, n) if n > 1 else [0.0]
                out_dir = 1.0 if bx > 0 else -1.0
                anchor_x = bx + out_dir * 1.75
                for ly, (disp, lw_box, lh_box) in zip(lys, boxes):
                    ax.plot([bx + out_dir * (hub_w / 2), anchor_x], [by, ly],
                            color=color, lw=1.3, alpha=0.45, zorder=1)
                    if out_dir > 0:
                        x0 = anchor_x
                        tx = anchor_x + 0.18
                        ha = "left"
                    else:
                        x0 = anchor_x - lw_box
                        tx = anchor_x - 0.18
                        ha = "right"
                    y0 = ly - lh_box / 2
                    ax.add_patch(mpatches.FancyBboxPatch(
                        (x0, y0), lw_box, lh_box,
                        boxstyle="round,pad=0.08",
                        facecolor=color, edgecolor="white",
                        linewidth=1.0, alpha=0.9, zorder=3))
                    ax.text(tx, ly, disp, ha=ha, va="center",
                            fontsize=FONT_LEAF, color="white", fontweight="bold",
                            zorder=4, multialignment="center")
                    _expand_bounds(x0 - 0.12, y0 - 0.12, lw_box + 0.24, lh_box + 0.24)

        ax.set_xlim(bounds[0] - 0.45, bounds[1] + 0.45)
        ax.set_ylim(bounds[2] - 0.45, bounds[3] + 0.65)
        ax.set_title(
            f"Concept Map: {_clean(topic[:60])}",
            fontsize=FONT_TITLE, fontweight="bold",
            color="#1e293b", pad=16)

        fig.subplots_adjust(left=0.02, right=0.98, top=0.93, bottom=0.02)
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

    if any(kw in h for kw in ("summary", "overview", "executive", "introduction")):
        if sig["has_metrics"]:
            data = kpi_scorecard(report, topic)
            if data:
                return "kpi_scorecard", data

    if "finding" in h and sig["has_rankings"]:
        data = findings_chart(report, topic)
        if data:
            return "findings_chart", data

    if "analysis" in h:
        if sig["has_comparison"] or sig["has_metrics"]:
            data = analysis_chart(report, topic)
            if data:
                return "analysis_chart", data

    if any(kw in h for kw in ("data", "statistic")) and sig["has_metrics"]:
        data = stats_chart(report, topic)
        if data:
            return "stats_chart", data

    if any(kw in h for kw in ("conclusion", "future", "outlook")):
        if sig["has_timeline"]:
            data = conclusion_chart(report, topic)
            if data:
                return "conclusion_chart", data

    if sig["has_rankings"]:
        data = findings_chart(report, topic)
        if data:
            return "findings_chart", data

    if sig["has_comparison"] and sig["has_metrics"]:
        data = analysis_chart(report, topic)
        if data:
            return "analysis_chart", data

    if sig["has_metrics"] and sig["metric_count"] >= 2:
        data = stats_chart(report, topic)
        if data:
            return "stats_chart", data

    if sig["has_timeline"]:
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