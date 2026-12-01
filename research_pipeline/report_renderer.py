# ============================================================
# report_renderer.py — MD-first report renderer
#
# Outputs:
#   1. .md   — Clean Markdown + ./<report>_assets/*.png charts
#   2. .pdf  — fpdf2 v2 PDF with cover, TOC, headers/footers,
#              page numbers, section separators, insight cards,
#              metric tiles, styled references, embedded visuals
#
# Architecture: pure Python, zero new dependencies beyond fpdf2 v2
# ============================================================

import os
import re
import io
import base64
import unicodedata
import math
from datetime import datetime

OUTPUT = os.path.abspath(
    os.getenv("OUTPUT_DIR", os.path.join(os.path.dirname(__file__), "output"))
)

# ── Shared text helpers ───────────────────────────────────────

def _safe(text: str) -> str:
    """
    Normalize to latin-1 safe string for fpdf.
    Maps common Unicode dashes, spaces, quotes, and math symbols to ASCII
    before NFKD normalization so '?' replacement artifacts never appear.
    """
    text = str(text)
    replacements = {
        "\u2010": "-",     # hyphen
        "\u2011": "-",     # non-breaking hyphen
        "\u2012": "-",     # figure dash
        "\u2013": "-",     # en dash
        "\u2014": "-",     # em dash
        "\u2015": "-",     # horizontal bar
        "\u2212": "-",     # minus sign
        "\u2018": "'",     # left single quote
        "\u2019": "'",     # right single quote
        "\u201c": '"',     # left double quote
        "\u201d": '"',     # right double quote
        "\u2026": "...",   # ellipsis
        "\u00b7": "-",     # middle dot
        "\u2022": "-",     # bullet
        "\u2192": "->",    # right arrow
        "\u2190": "<-",    # left arrow
        "\u00d7": "x",     # multiplication sign
        "\u00f7": "/",     # division sign
        "\u2265": ">=",    # greater than or equal
        "\u2264": "<=",    # less than or equal
        "\u2248": "~",     # approximately equal
        "\u00b1": "+/-",   # plus-minus
        "\u00a0": " ",     # non-breaking space
        "\u202f": " ",     # narrow no-break space
        "\u2009": " ",     # thin space
        "\u2007": " ",     # figure space
        "\u200b": "",      # zero-width space
        "\u200c": "",      # zero-width non-joiner
        "\u200d": "",      # zero-width joiner
        "\ufeff": "",      # BOM
    }
    for char, replacement in replacements.items():
        text = text.replace(char, replacement)
    return unicodedata.normalize("NFKD", text).encode("latin-1", errors="replace").decode("latin-1")

def _strip_md(text: str, strip_edges: bool = True) -> str:
    """Strip markdown formatting and image tags while keeping inline [Web N]/[Doc N] citations."""
    text = re.sub(r"\*\*(.*?)\*\*", r"\1", text)
    text = re.sub(r"\*(.*?)\*",     r"\1", text)
    text = re.sub(r"`(.*?)`",       r"\1", text)
    text = re.sub(r"!\[.*?\]\(.*?\)", "", text)
    text = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", text)
    text = re.sub(r"(\d)\s+%", r"\1%", text)
    text = re.sub(r"(\S)\s+([.,;:])", r"\1\2", text)
    return text.strip() if strip_edges else text

def _strip_md_keep_cite(text: str) -> str:
    """Strip markdown formatting while keeping [Web N] / [Doc N] citations."""
    return _strip_md(text)

def _slug(topic: str) -> str:
    return re.sub(r"[^\w\s]", "", topic).strip().replace(" ", "_")[:40]

def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode()

def _ts() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def _date_str() -> str:
    return datetime.now().strftime("%B %d, %Y")


# ── Markdown parser → structured sections ────────────────────

class Section:
    def __init__(self, heading: str, level: int, body: str):
        self.heading = heading
        self.level   = level
        self.body    = body


def parse_report(content: str) -> tuple:
    """
    Parse markdown into (title, list[Section]).
    Strips embedded base64 images from body text.
    """
    content = re.sub(r"!\[.*?\]\(data:image/[^)]{50,}\)", "", content)
    content = re.sub(r"^> \*.*?\*\s*$", "", content, flags=re.MULTILINE)

    lines    = content.split("\n")
    title    = ""
    sections = []
    cur_head = ""
    cur_lvl  = 0
    cur_body: list = []

    for line in lines:
        h1 = re.match(r"^#\s+(.+)$", line)
        h2 = re.match(r"^##\s+(.+)$", line)

        if h1 and not h2:
            if cur_head:
                sections.append(Section(cur_head, cur_lvl, "\n".join(cur_body).strip()))
            title    = h1.group(1).strip()
            cur_head = title
            cur_lvl  = 1
            cur_body = []
        elif h2:
            if cur_head:
                sections.append(Section(cur_head, cur_lvl, "\n".join(cur_body).strip()))
            cur_head = h2.group(1).strip()
            cur_lvl  = 2
            cur_body = []
        else:
            cur_body.append(line)

    if cur_head:
        sections.append(Section(cur_head, cur_lvl, "\n".join(cur_body).strip()))

    return title, sections


def _smart_title(text: str) -> str:
    """Title-case words while preserving existing uppercase acronyms (e.g. AI, CAGR)."""
    return " ".join(w if w.isupper() else w.capitalize() for w in text.strip().split())


def _extract_metrics_from_body(body: str, seen_global: set = None) -> list:
    """
    Extract (label, value, unit) from bullet AND plain 'Label: VALUE unit' lines.
    seen_global: shared set across sections to prevent duplicate metric tiles.
    """
    pattern = re.compile(
        r"^[-*]?\s*([A-Za-z][A-Za-z\s\-/]{2,45}?)\s*:\s*\$?(\d+(?:\.\d+)?)\s*"
        r"(billion|million|trillion|thousand|%|B|M|K|T)?",
        re.IGNORECASE | re.MULTILINE,
    )
    skip = {"web", "doc", "source", "note", "see", "ref", "page", "figure",
            "table", "section", "step", "item", "point", "metric", "value"}
    seen_local: set = set()
    result = []
    for label, value, unit in pattern.findall(body):
        label = _smart_title(label)
        if any(w in label.lower() for w in skip) or len(label) < 4:
            continue
        key = label.lower()
        if key in seen_local:
            continue
        if seen_global is not None and key in seen_global:
            continue
        seen_local.add(key)
        if seen_global is not None:
            seen_global.add(key)
        result.append((label[:42], float(value), unit.strip() if unit else ""))
        if len(result) >= 6:
            break
    return result


# ── Markdown output ───────────────────────────────────────────

def _write_visual_assets(assets_dir: str, visuals: dict) -> None:
    """Write PNG visuals to a sibling assets folder (keeps .md readable)."""
    os.makedirs(assets_dir, exist_ok=True)
    for key, data in visuals.items():
        if data and data[:4] == b"\x89PNG":
            with open(os.path.join(assets_dir, f"{key}.png"), "wb") as f:
                f.write(data)


def _visual_block_md(assets_rel_dir: str, visual_key: str,
                     title: str, insight: str) -> str:
    """
    Markdown visual block using a relative file path (not base64).
    assets_rel_dir example: ./Topic_20260523_152727_assets
    """
    rel = f"{assets_rel_dir}/{visual_key}.png"
    return (
        "\n\n"
        f"**{title}**\n\n"
        f"![{title}]({rel})\n\n"
        f"> *{insight}*\n\n"
    )


def fix_markdown_structure(content: str) -> str:
    """
    Repair common LLM markdown defects (glued headings, broken tables)
    and clean empty citation patterns before saving or rendering.
    """
    if not content:
        return content

    # ── Strip leaked prompt delimiters (LLM echo artifacts) ──
    # Remove === SECTION === delimiter lines
    content = re.sub(
        r"^===\s*(?:VERIFIED FACTS|DRAFT REPORT|REVIEW CHECKLIST|OUTPUT FORMAT|"
        r"GROUND TRUTH|RESEARCH FINDINGS|IMPROVED REPORT)[^\n]*===\s*$",
        "", content, flags=re.IGNORECASE | re.MULTILINE
    )
    # Remove standalone meta-labels
    content = re.sub(
        r"^(?:ISSUES:|IMPROVED REPORT:|REVIEW CHECKLIST:|OUTPUT FORMAT:)\s*$",
        "", content, flags=re.IGNORECASE | re.MULTILINE
    )
    # If report starts with noise before the first # heading, strip it
    first_h = re.search(r"^#\s+\S", content, re.MULTILINE)
    if first_h and first_h.start() > 0:
        preamble = content[:first_h.start()]
        if re.search(r"===|VERIFIED FACTS|IMPROVED REPORT|ISSUES:", preamble, re.I):
            content = content[first_h.start():]

    # ── Clean empty citation patterns from LLM ───────────────
    content = re.sub(
        r"\bAccording to\s+\[(?:Web|Doc)\s*\d+\][,.]?\s*",
        "", content, flags=re.IGNORECASE)
    content = re.sub(
        r"\bAs (?:noted|stated|mentioned|reported|cited|described) in\s+"
        r"\[(?:Web|Doc)\s*\d+\][,.]?\s*",
        "", content, flags=re.IGNORECASE)
    content = re.sub(
        r"\[(?:Web|Doc)\s*\d+\]\s+(?:states?|notes?|reports?|indicates?|shows?|suggests?)\s+that\s+",
        "", content, flags=re.IGNORECASE)
    content = re.sub(r"\bAccording to\s*,", "", content, flags=re.IGNORECASE)
    content = re.sub(r"  +", " ", content)

    # Headings stuck to end of previous line: "...text.## Conclusion"
    content = re.sub(r"([^\n#])\s*(##\s+)", r"\1\n\n\2", content)
    content = re.sub(r"([^\n#])\s*(###\s+)", r"\1\n\n\2", content)

    # Title (#) immediately followed by ## without blank line
    content = re.sub(r"^(#\s+[^\n]+)\n(##\s+)", r"\1\n\n\2", content, flags=re.MULTILINE)

    # Table row immediately followed by non-table text
    content = re.sub(r"(\|[^\n]+\|)\n([^|#\n-])", r"\1\n\n\2", content)

    # Strip accidental base64 image embeds from LLM output (we add our own)
    content = re.sub(r"!\[.*?\]\(data:image/[^)]+\)", "", content)

    return _normalize_md_spacing(content)


def _normalize_md_spacing(content: str) -> str:
    """
    Ensure every ## heading is preceded by exactly two newlines (one blank line)
    and followed by exactly one blank line.
    Prevents heading/body merge.
    """
    lines = content.split("\n")
    out = []
    for i, line in enumerate(lines):
        is_h2 = re.match(r"^##\s+\S", line) and not line.startswith("###")
        # Ensure blank line BEFORE ## heading
        if is_h2 and out and out[-1].strip():
            out.append("")
        out.append(line)
        # Ensure blank line AFTER ## heading
        if is_h2:
            # peek ahead — if next non-empty line exists and no blank follows
            if i + 1 < len(lines) and lines[i + 1].strip():
                out.append("")
    # Collapse 4+ consecutive blank lines to 2
    result = []
    blank_count = 0
    for line in out:
        if not line.strip():
            blank_count += 1
            if blank_count <= 2:
                result.append(line)
        else:
            blank_count = 0
            result.append(line)
    return "\n".join(result)


def save_markdown(content: str, topic: str, visuals: dict,
                  section_visual_map: dict,
                  visual_titles: dict, visual_insights: dict,
                  output_path: str = "") -> str:
    """
    Save clean Markdown report — NO images embedded.
    Images are only in the PDF.
    """
    if output_path:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        path = output_path
    else:
        os.makedirs(OUTPUT, exist_ok=True)
        stamp     = _ts()
        base_name = f"{_slug(topic)}_{stamp}"
        path      = os.path.join(OUTPUT, f"{base_name}.md")

    content = fix_markdown_structure(content)

    # Remove any existing base64 image blocks from content
    content = re.sub(
        r"\n\n\*\*.*?\*\*\n\n!\[.*?\]\(data:image/[^)]+\)\n\n> \*.*?\*\n\n",
        "\n\n",
        content,
        flags=re.DOTALL
    )

    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  [OK] Markdown saved: {path}")
        return path
    except Exception as e:
        print(f"  [WARN] Markdown save error: {e}")
        return ""

    def _visual_block_b64(visual_key: str, title: str, insight: str) -> str:
        img = visuals.get(visual_key, b"")
        if not img or img[:4] != b"\x89PNG":
            return ""
        b64 = _b64(img)
        return (
            f"\n\n**{title}**\n\n"
            f"![{title}](data:image/png;base64,{b64})\n\n"
            f"> *{insight}*\n\n"
        )

    lines = content.split("\n")
    sections: list = []
    cur_heading = None
    cur_body: list = []

    for line in lines:
        if re.match(r"^##\s+\S", line) and not line.startswith("###"):
            sections.append((cur_heading, cur_body))
            cur_heading = line
            cur_body = []
        else:
            cur_body.append(line)
    sections.append((cur_heading, cur_body))

    out: list = []
    used_visuals: set = set()

    for heading, body in sections:
        if heading is not None:
            if out and out[-1].strip():
                out.append("")
            out.append(heading)
            out.append("")

        body_stripped = body
        while body_stripped and not body_stripped[-1].strip():
            body_stripped = body_stripped[:-1]
        out.extend(body_stripped)

        if heading is not None:
            heading_lower = re.sub(r"^##\s+", "", heading).strip().lower()
            visual_key = ""
            for kw, vk in section_visual_map.items():
                if kw in heading_lower:
                    visual_key = vk
                    break
            if visual_key and visual_key in visuals and visual_key not in used_visuals:
                used_visuals.add(visual_key)
                out.append(_visual_block_b64(
                    visual_key,
                    visual_titles.get(visual_key, visual_key),
                    visual_insights.get(visual_key, ""),
                ))

    # Mindmap at the end
    if "mindmap" in visuals:
        out.append("\n\n---\n")
        out.append(_visual_block_b64(
            "mindmap",
            visual_titles.get("mindmap", "Concept Map"),
            visual_insights.get("mindmap", ""),
        ))

    md = "\n".join(out)
    md = re.sub(r"\n{4,}", "\n\n\n", md)

    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)
        print(f"  [OK] Markdown saved: {path}")
        return path
    except Exception as e:
        print(f"  [WARN] Markdown save error: {e}")
        return ""


# ══════════════════════════════════════════════════════════════
# PDF RENDERER  (fpdf2 v2) — ISO A4 portrait (210 × 297 mm)
# ══════════════════════════════════════════════════════════════

_A4_W, _A4_H = 210.0, 297.0
_ML, _MR = 20.0, 20.0          # side margins (print-safe)
_MT, _MB = 22.0, 22.0          # top / bottom margins
_TW = _A4_W - _ML - _MR        # printable text width (170 mm)
_CONTENT_TOP = 20.0            # y below header rule on content pages
_FOOTER_TOP = _A4_H - 18.0     # footer line y

# TOC page layout (fixed mm — do not use cursor for vertical placement)
_TOC_TITLE_Y = 42.0
_TOC_TITLE_H = 11.0
_TOC_RULE_Y = 58.0             # accent line below title (never above)
_TOC_ROWS_START = 70.0
_TOC_ROW_H = 11.0

# Legacy aliases used across renderer
_W, _H = _A4_W, _A4_H

_C_PRIMARY = (29,  78, 216)
_C_PLIGHT  = (239, 246, 255)
_C_PBORDER = (191, 219, 254)
_C_DARK    = (15,  23,  42)
_C_TEXT    = (30,  41,  59)
_C_MUTED   = (100, 116, 139)
_C_BORDER  = (226, 232, 240)
_C_CARD    = (248, 250, 252)
_C_WHITE   = (255, 255, 255)

_TILE_COLORS = [
    (37,  99, 235), (8,  145, 178), (5,  150, 105),
    (217, 119,  6), (220,  38,  38), (124, 58, 237),
]


def _tmp_png(data: bytes) -> str:
    import tempfile
    f = tempfile.NamedTemporaryFile(suffix=".png", delete=False)
    f.write(data); f.flush(); f.close()
    return f.name


def _unlink(path: str):
    try:
        os.unlink(path)
    except Exception:
        pass


class _ReportPDF:
    """
    Stateful PDF builder: cover -> TOC -> sections (with visuals) -> mindmap.
    All coordinates use explicit set_xy() — no implicit cursor drift.
    """

    def __init__(self, topic: str):
        from fpdf import FPDF
        from fpdf.enums import XPos, YPos
        self._XPos = XPos
        self._YPos = YPos
        self.topic  = topic
        self._sections_ref: list = []   # stored for _finalize_toc

        class _PDF(FPDF):
            _topic = topic

            def __init__(inner):
                super().__init__(orientation="P", unit="mm", format="A4")

            def header(inner):
                if inner.page_no() <= 2:
                    return
                inner.set_xy(_ML, 8)
                inner.set_font("Helvetica", "", 7.5)
                inner.set_text_color(*_C_MUTED)
                inner.cell(_TW / 2, 5, _safe(inner._topic[:55]), align="L")
                inner.cell(_TW / 2, 5, "AI Research Report", align="R")
                inner.set_draw_color(*_C_BORDER)
                inner.set_line_width(0.2)
                inner.line(_ML, 15, _A4_W - _MR, 15)
                inner.set_xy(_ML, _MT)

            def footer(inner):
                if inner.page_no() <= 2:
                    return
                inner.set_draw_color(*_C_BORDER)
                inner.set_line_width(0.2)
                inner.line(_ML, _FOOTER_TOP, _A4_W - _MR, _FOOTER_TOP)
                inner.set_xy(_ML, _A4_H - 12)
                inner.set_font("Helvetica", "I", 7.5)
                inner.set_text_color(*_C_MUTED)
                inner.cell(_TW, 8, f"Page {inner.page_no()}", align="C")

        self.pdf = _PDF()
        self.pdf.set_margins(left=_ML, top=_MT, right=_MR)
        self.pdf.set_auto_page_break(auto=True, margin=_MB + 6)
        self.toc_entries: list = []
        self.toc_page: int | None = None

    # ── Low-level helpers ─────────────────────────────────────

    def _y(self):
        return self.pdf.get_y()

    def _ln(self, h: float = 3):
        self.pdf.ln(h)

    def _set_color(self, r, g, b):
        self.pdf.set_text_color(r, g, b)

    def _set_fill(self, r, g, b):
        self.pdf.set_fill_color(r, g, b)

    def _set_draw(self, r, g, b):
        self.pdf.set_draw_color(r, g, b)

    def _rect(self, x, y, w, h, style="F"):
        self.pdf.rect(x, y, w, h, style)

    def _cell(self, w, h, txt, **kw):
        self.pdf.cell(w, h, _safe(txt), **kw)

    def _mcell(self, w, h, txt, **kw):
        """multi_cell with cursor reset — prevents horizontal drift / overlap."""
        kw.setdefault("new_x", self._XPos.LMARGIN)
        kw.setdefault("new_y", self._YPos.NEXT)
        self.pdf.multi_cell(w, h, _safe(txt), **kw)

    def _font(self, style="", size=10):
        self.pdf.set_font("Helvetica", style, size)

    def _content_bottom_limit(self) -> float:
        """Max y before footer on an A4 content page."""
        return _A4_H - _MB - 14

    def _reset_content_cursor(self):
        """Standard start position for body text on A4 content pages."""
        self.pdf.set_xy(_ML, _CONTENT_TOP)

    def _check_page_break(self, needed_h: float):
        """Insert A4 page if needed; always reset to printable content box."""
        if self._y() + needed_h > self._content_bottom_limit():
            self.pdf.add_page()
            self._reset_content_cursor()


    # ── Cover page ───────────────────────────────────────────

    def build_cover(self):
        self.pdf.add_page()
        self.pdf.set_auto_page_break(False)

        # Full A4 sheet background
        self._set_fill(*_C_DARK)
        self._rect(0, 0, _A4_W, _A4_H)

        # Top tri-color accent bar (thicker — 8mm)
        strip_w = _A4_W / 3
        for i, c in enumerate([(37, 99, 235), (8, 145, 178), (5, 150, 105)]):
            self._set_fill(*c)
            self._rect(i * strip_w, 0, strip_w + 1, 8)

        # Bottom accent bar
        self._set_fill(*_C_PRIMARY)
        self._rect(0, _A4_H - 8, _A4_W, 8)

        # "AI RESEARCH REPORT" category label
        self._font("", 9)
        self._set_color(148, 163, 184)
        self.pdf.set_xy(_ML, _A4_H * 0.22)
        self._cell(_TW, 7, "AI RESEARCH REPORT", align="C")

        # Divider above title
        self._set_draw(37, 99, 235)
        self.pdf.set_line_width(0.6)
        self.pdf.line(_ML + 15, _A4_H * 0.265, _A4_W - _MR - 15, _A4_H * 0.265)
        self.pdf.set_line_width(0.2)

        # Title — centered within printable width
        self._font("B", 26)
        self._set_color(*_C_WHITE)
        self.pdf.set_xy(_ML, _A4_H * 0.30)
        self._mcell(_TW, 13, _safe(self.topic), align="C")

        # Divider below title
        title_bottom = self._y() + 6
        self._set_draw(37, 99, 235)
        self.pdf.set_line_width(0.6)
        self.pdf.line(_ML + 15, title_bottom, _A4_W - _MR - 15, title_bottom)
        self.pdf.set_line_width(0.2)

        # Date — below divider with breathing room
        self._font("", 11)
        self._set_color(148, 163, 184)
        self.pdf.set_xy(_ML, title_bottom + 10)
        self._cell(_TW, 7, _date_str(), align="C")

        # Subtitle line
        self._font("I", 9)
        self._set_color(71, 85, 105)
        self.pdf.set_xy(_ML, title_bottom + 20)
        self._cell(_TW, 6, "Comprehensive Research Analysis", align="C")

        # Bottom footer
        self._font("I", 8)
        self._set_color(71, 85, 105)
        self.pdf.set_xy(_ML, _A4_H - 18)
        self._cell(_TW, 6, "Generated by AI Research Agent Pipeline", align="C")

        self.pdf.set_auto_page_break(auto=True, margin=_MB + 6)

    # ── TOC page (placeholder; filled after content with page numbers) ──

    def build_toc(self, sections: list):
        """Reserve TOC page (drawn once in _finalize_toc with real page numbers)."""
        self.pdf.add_page()
        self.toc_page = self.pdf.page
        self._clear_toc_page()

    def _clear_toc_page(self):
        """Paint the TOC page white so redrawing never leaves ghost lines."""
        self.pdf.set_auto_page_break(False)
        self._set_fill(*_C_WHITE)
        self.pdf.rect(0, 0, _A4_W, _A4_H, "F")
        self.pdf.set_auto_page_break(auto=True, margin=_MB + 6)

    def _draw_toc_shell(self, sections: list, page_nums: dict = None):
        """Draw TOC with fixed coordinates (title → rule → rows)."""
        self._clear_toc_page()

        # Title
        self.pdf.set_xy(_ML, _TOC_TITLE_Y)
        self._font("B", 16)
        self._set_color(*_C_PRIMARY)
        self.pdf.cell(
            _TW, _TOC_TITLE_H, "Table of Contents", align="C",
            new_x=self._XPos.LMARGIN, new_y=self._YPos.TOP,
        )

        # Accent rule — fixed y below title (never at cursor / above heading)
        self._set_draw(*_C_PRIMARY)
        self.pdf.set_line_width(0.8)
        self.pdf.line(_ML + 15, _TOC_RULE_Y, _A4_W - _MR - 15, _TOC_RULE_Y)
        self.pdf.set_line_width(0.2)

        toc_items = [
            s.heading for s in sections
            if s.level == 2 and "reference" not in s.heading.lower() and s.body.strip()
        ]
        if page_nums:
            for extra in ("References", "Concept Map"):
                if extra in page_nums:
                    toc_items.append(extra)

        for sec_num, heading_title in enumerate(toc_items, 1):
            row_y = _TOC_ROWS_START + (sec_num - 1) * _TOC_ROW_H
            if row_y > _A4_H - 30:
                break

            # Alternating row background (every row, not just even)
            bg = _C_CARD if sec_num % 2 == 0 else _C_WHITE
            self._set_fill(*bg)
            self.pdf.rect(_ML, row_y, _TW, 10, "F")

            # Number badge
            self._font("B", 9)
            self._set_color(*_C_PRIMARY)
            self.pdf.set_xy(_ML + 3, row_y + 2)
            self.pdf.cell(10, 6, f"{sec_num}.",
                          new_x=self._XPos.RIGHT, new_y=self._YPos.TOP)

            # Section title — explicit position, no cursor dependency
            self._font("", 9.5)
            self._set_color(*_C_TEXT)
            title_w = _TW - 44
            self.pdf.set_xy(_ML + 14, row_y + 2)
            self.pdf.cell(title_w, 6, _safe(heading_title[:55]),
                          new_x=self._XPos.RIGHT, new_y=self._YPos.TOP)

            # Dot leaders — fixed position
            self._font("", 8)
            self._set_color(*_C_MUTED)
            dot_x = _ML + 14 + title_w
            self.pdf.set_xy(dot_x, row_y + 2.5)
            self.pdf.cell(14, 5, "." * 12, align="L",
                          new_x=self._XPos.RIGHT, new_y=self._YPos.TOP)

            # Page number — right-aligned, fixed position
            pg_str = ""
            if page_nums and heading_title in page_nums:
                pg_str = str(page_nums[heading_title])
            self._font("B", 9)
            self._set_color(*_C_PRIMARY)
            self.pdf.set_xy(dot_x + 14, row_y + 2)
            self.pdf.cell(12, 6, pg_str, align="R",
                          new_x=self._XPos.LMARGIN, new_y=self._YPos.TOP)

    # ── Section heading ───────────────────────────────────────

    def _section_heading(self, heading: str, sec_num: int):
        """
        Section heading: full-width PLIGHT background, left PRIMARY accent bar,
        numbered badge (PRIMARY fill, WHITE text), heading text (PRIMARY, Bold 12pt).
        Page number recorded AFTER page-break check so TOC is always accurate.
        """
        # 50mm ensures heading + at least 2 lines of body fit on same page
        self._ln(10)
        self._check_page_break(50)

        # Record actual PDF page number AFTER the page break
        self.toc_entries.append((heading, self.pdf.page_no()))

        y0 = self._y()
        H  = 13   # heading block height mm

        # 1. Full-width light background
        self._set_fill(*_C_PLIGHT)
        self.pdf.rect(_ML, y0, _TW, H, "F")

        # 2. Left accent bar (solid PRIMARY, full height)
        self._set_fill(*_C_PRIMARY)
        self.pdf.rect(_ML, y0, 4, H, "F")

        # 3. Number badge — filled rect then centered text
        badge_x = _ML + 6
        badge_y = y0 + 2.5
        badge_w = 8
        badge_h = 8
        self._set_fill(*_C_PRIMARY)
        self.pdf.rect(badge_x, badge_y, badge_w, badge_h, "F")
        self._font("B", 8)
        self._set_color(*_C_WHITE)
        self.pdf.set_xy(badge_x, badge_y)
        self.pdf.cell(badge_w, badge_h, str(sec_num), align="C",
                      new_x=self._XPos.RIGHT, new_y=self._YPos.TOP)

        # 4. Heading text — starts after badge with padding
        text_x = badge_x + badge_w + 4
        text_w = _TW - (text_x - _ML)
        self._font("B", 12)
        self._set_color(*_C_PRIMARY)
        self.pdf.set_xy(text_x, y0 + 2)
        self.pdf.cell(text_w, 9, _safe(heading[:60]),
                      new_x=self._XPos.LMARGIN, new_y=self._YPos.TOP)

        # 5. Bottom separator
        self._set_draw(*_C_PBORDER)
        self.pdf.set_line_width(0.4)
        self.pdf.line(_ML, y0 + H, _A4_W - _MR, y0 + H)
        self.pdf.set_line_width(0.2)

        # 6. Advance cursor below heading
        self.pdf.set_y(y0 + H + 5)

    # ── Insight callout ───────────────────────────────────────

    def _insight_callout(self, text: str):
        """Blockquote callout with dynamic height based on text length."""
        text = text.strip()
        if not text:
            return
        # Estimate height: ~5mm per 80 chars, minimum 12mm
        est_lines = max(1, math.ceil(len(text) / 80))
        box_h = max(12, est_lines * 5 + 4)
        self._check_page_break(box_h + 6)
        self._ln(3)
        y0 = self._y()
        # Left accent bar
        self._set_fill(*_C_PRIMARY)
        self.pdf.rect(_ML, y0, 3, box_h, "F")
        # Background
        self._set_fill(240, 249, 255)
        self._set_draw(*_C_PBORDER)
        self.pdf.set_line_width(0.3)
        self.pdf.rect(_ML + 3, y0, _TW - 3, box_h, "FD")
        self._font("I", 9.5)
        self._set_color(30, 58, 138)
        self.pdf.set_xy(_ML + 7, y0 + 3)
        self.pdf.multi_cell(_TW - 11, 5, _safe(text),
                            new_x=self._XPos.LMARGIN, new_y=self._YPos.NEXT)
        self.pdf.set_line_width(0.2)
        self.pdf.set_y(y0 + box_h + 3)

    # ── Metric tiles ─────────────────────────────────────────

    def _metric_tiles(self, metrics: list):
        """
        KPI tiles: 3-per-row grid, consistent padding, value + label.
        Uses explicit set_xy() for every element — no cursor drift.
        """
        if not metrics:
            return
        self._check_page_break(28)
        self._ln(5)

        n       = min(len(metrics), 6)
        cols    = min(3, n)
        gap     = 4                              # mm gap between tiles
        tile_w  = (_TW - gap * (cols - 1)) / cols
        tile_h  = 24
        start_y = self._y()

        for i in range(n):
            col = i % cols
            row = i // cols
            x   = _ML + col * (tile_w + gap)
            y   = start_y + row * (tile_h + gap)
            lbl, val, unit = metrics[i]
            c   = _TILE_COLORS[i % len(_TILE_COLORS)]

            # Card background + border
            self._set_fill(*_C_CARD)
            self._set_draw(*_C_BORDER)
            self.pdf.set_line_width(0.3)
            self.pdf.rect(x, y, tile_w, tile_h, "FD")

            # Top color accent strip
            self._set_fill(*c)
            self.pdf.rect(x, y, tile_w, 2.5, "F")

            # Value — large, colored, vertically centered in upper half
            val_str = f"{val:g}{unit}"
            self._font("B", 14)
            self._set_color(*c)
            self.pdf.set_xy(x, y + 3.5)
            self.pdf.cell(tile_w, 8, val_str, align="C",
                          new_x=self._XPos.LEFT, new_y=self._YPos.TOP)

            # Label — wrapped cleanly up to 2 lines without mid-word clipping
            self._font("", 7.5)
            self._set_color(*_C_MUTED)
            self.pdf.set_xy(x + 2, y + 12.5)
            self.pdf.multi_cell(tile_w - 4, 3.8, _safe(lbl), align="C",
                                new_x=self._XPos.LEFT, new_y=self._YPos.TOP)

        rows = math.ceil(n / cols)
        self.pdf.set_y(start_y + rows * (tile_h + gap) + 3)


    # ── Body text renderer ────────────────────────────────────

    def _render_paragraph(self, text: str):
        """
        Render a paragraph with inline bold/italic support.
        Uses write() for mixed formatting, multi_cell for plain text.
        Line height 6mm, 4mm gap after paragraph for better readability.
        """
        segments = []
        pattern = re.compile(r'\*\*(.*?)\*\*|\*(.*?)\*')
        last = 0
        for m in pattern.finditer(text):
            if m.start() > last:
                segments.append((_strip_md(text[last:m.start()], strip_edges=False), False, False))
            if m.group(1) is not None:
                segments.append((_strip_md(m.group(1), strip_edges=False), True, False))
            elif m.group(2) is not None:
                segments.append((_strip_md(m.group(2), strip_edges=False), False, True))
            last = m.end()
        if last < len(text):
            segments.append((_strip_md(text[last:], strip_edges=False), False, False))

        # Plain text — use multi_cell for proper word-wrap
        if len(segments) <= 1 or all(not b and not i for _, b, i in segments):
            plain = _strip_md(text)
            if not plain:
                return
            self._check_page_break(10)
            self._font("", 10)
            self._set_color(*_C_TEXT)
            self.pdf.set_x(_ML)
            self._mcell(_TW, 6, _safe(plain))
            self._ln(4)
            return

        # Mixed formatting — use write() to stay on same line
        self._check_page_break(10)
        self.pdf.set_x(_ML)
        for seg_text, bold, italic in segments:
            if not seg_text:
                continue
            style = ("B" if bold else "") + ("I" if italic else "")
            self._font(style, 10)
            self._set_color(*_C_TEXT)
            self.pdf.write(6, _safe(seg_text))
        self._ln(4)

    def _render_body(self, body: str):
        """
        Render section body: tables, headings, bullets, numbered lists,
        blockquotes, horizontal rules, and paragraphs.
        Fixes:
          - No 500-char line drop (was silently skipping long paragraphs)
          - Table cells no longer truncated at 38 chars
          - Inline bold/italic rendered correctly
          - Proper line spacing after each element
          - Consecutive lines merged into paragraphs before rendering
        """
        # ── Pre-pass: merge consecutive non-special lines into paragraphs ──
        # This prevents each sentence from being rendered as a separate element
        raw_lines = body.split("\n")
        merged: list = []   # list of (kind, content)
        # kind: 'blank' | 'table' | 'h3' | 'bullet' | 'numbered' | 'quote' | 'hr' | 'para'
        para_buf: list = []

        def flush_para():
            if para_buf:
                merged.append(("para", " ".join(para_buf)))
                para_buf.clear()

        for line in raw_lines:
            stripped = line.strip()

            # Skip base64 image lines only (removed the >500 char drop)
            if "data:image/" in line:
                flush_para()
                continue

            # Skip leaked prompt helper labels like "Chart Bullets"
            if re.match(r"^(?:#{1,3}\s*)?(?:\*\*)?chart\s+bullets(?:\*\*)?:?$", stripped, re.I):
                flush_para()
                merged.append(("chart_bullets_marker", ""))
                continue

            if not stripped:
                flush_para()
                merged.append(("blank", ""))
                continue

            if stripped.startswith("|"):
                flush_para()
                merged.append(("table", stripped))
                continue

            if stripped.startswith("### "):
                flush_para()
                merged.append(("h3", stripped[4:]))
                continue

            if stripped.startswith("- ") or stripped.startswith("* "):
                flush_para()
                merged.append(("bullet", stripped[2:]))
                continue

            if re.match(r"^\d+\.\s", stripped):
                flush_para()
                merged.append(("numbered", stripped))
                continue

            if stripped.startswith("> "):
                flush_para()
                merged.append(("quote", stripped[2:]))
                continue

            if stripped in ("---", "***", "___"):
                flush_para()
                merged.append(("hr", ""))
                continue

            # Regular text — accumulate into paragraph buffer
            para_buf.append(stripped)

        flush_para()

        # ── Render merged elements ────────────────────────────
        in_table = False
        t_rows: list = []

        def flush_table():
            nonlocal in_table, t_rows
            if not in_table or not t_rows:
                in_table = False
                t_rows = []
                return
            valid = [r for r in t_rows if not re.match(r"^\|[-: |]+\|?$", r.strip())]
            if not valid:
                in_table = False
                t_rows = []
                return

            cols_n = max(len(r.strip("|").split("|")) for r in valid)
            if cols_n == 3:
                col_widths = [_TW * 0.42, _TW * 0.30, _TW * 0.28]
            elif cols_n == 2:
                col_widths = [_TW * 0.55, _TW * 0.45]
            else:
                col_widths = [_TW / cols_n] * cols_n
            # Normalize so table spans full printable A4 width
            scale = _TW / sum(col_widths)
            col_widths = [w * scale for w in col_widths]
            self._ln(6)   # 6mm before table (was 3mm)

            for ri, row in enumerate(valid):
                cells = [c.strip() for c in row.strip("|").split("|")]
                cells += [""] * (cols_n - len(cells))

                if ri == 0:
                    self._set_fill(*_C_PRIMARY)
                    self._set_color(*_C_WHITE)
                    self._font("B", 8.5)
                else:
                    self._set_fill(*(_C_CARD if ri % 2 == 0 else _C_WHITE))
                    self._set_color(*_C_TEXT)
                    self._font("", 8.5)

                rendered_cells = []
                max_lines = 1
                for ci, cell in enumerate(cells):
                    is_last = ci == len(cells) - 1
                    cw = col_widths[ci] if ci < len(col_widths) else col_widths[-1]
                    cell_text = _safe(_strip_md_keep_cite(cell) if (is_last and ri > 0) else _strip_md(cell))
                    lines = self.pdf.multi_cell(
                        max(cw - 3, 10), 4.5, cell_text,
                        dry_run=True, output="LINES",
                    )
                    max_lines = max(max_lines, len(lines) or 1)
                    rendered_cells.append((cw, cell_text))

                row_h = max(7.0, max_lines * 4.5 + 2.5)
                self._check_page_break(row_h)

                # Re-apply row styling in case _check_page_break added a page
                if ri == 0:
                    self._set_fill(*_C_PRIMARY)
                    self._set_color(*_C_WHITE)
                    self._font("B", 8.5)
                else:
                    self._set_fill(*(_C_CARD if ri % 2 == 0 else _C_WHITE))
                    self._set_color(*_C_TEXT)
                    self._font("", 8.5)

                ry = self._y()
                cx = _ML
                for cw, cell_text in rendered_cells:
                    self.pdf.rect(cx, ry, cw, row_h, "FD")
                    self.pdf.set_xy(cx + 1.5, ry + 1.25)
                    self.pdf.multi_cell(
                        max(cw - 3, 10), 4.5, cell_text,
                        new_x=self._XPos.LEFT, new_y=self._YPos.TOP,
                    )
                    cx += cw
                self.pdf.set_xy(_ML, ry + row_h)

            self._ln(5)
            in_table = False
            t_rows = []

        saw_table = False
        skip_post_table_bullets = False

        for kind, content in merged:
            if kind == "table":
                in_table = True
                saw_table = True
                t_rows.append(content)
                continue
            else:
                flush_table()

            if kind == "chart_bullets_marker":
                if saw_table:
                    skip_post_table_bullets = True
                continue

            if skip_post_table_bullets:
                if kind in ("bullet", "blank"):
                    continue
                skip_post_table_bullets = False

            if kind == "blank":
                self._ln(2)

            elif kind == "h3":
                self._check_page_break(12)
                self._ln(5)
                self._font("B", 10.5)
                self._set_color(55, 65, 81)
                self.pdf.set_x(_ML)
                self._mcell(_TW, 6, _safe(_strip_md(content)))
                self._ln(3)

            elif kind == "bullet":
                self._check_page_break(9)
                self._font("", 10)
                self._set_color(*_C_TEXT)
                self.pdf.set_xy(_ML + 4, self._y())
                self.pdf.cell(6, 6, "-",
                              new_x=self._XPos.RIGHT, new_y=self._YPos.TOP)
                self.pdf.set_left_margin(_ML + 10)
                self.pdf.set_x(_ML + 10)
                self.pdf.multi_cell(_TW - 10, 6, _safe(_strip_md(content)),
                                    new_x=self._XPos.LMARGIN, new_y=self._YPos.NEXT)
                self.pdf.set_left_margin(_ML)
                self._ln(2)

            elif kind == "numbered":
                self._check_page_break(9)
                self._font("", 10)
                self._set_color(*_C_TEXT)
                nm = re.match(r"^(\d+\.)\s*(.*)", _strip_md(content))
                if nm:
                    num_str  = nm.group(1)
                    body_str = nm.group(2)
                    self.pdf.set_xy(_ML + 2, self._y())
                    self.pdf.cell(8, 6, num_str,
                                  new_x=self._XPos.RIGHT, new_y=self._YPos.TOP)
                    self.pdf.set_left_margin(_ML + 10)
                    self.pdf.set_x(_ML + 10)
                    self.pdf.multi_cell(_TW - 10, 6, _safe(body_str),
                                        new_x=self._XPos.LMARGIN, new_y=self._YPos.NEXT)
                    self.pdf.set_left_margin(_ML)
                else:
                    self.pdf.set_x(_ML)
                    self.pdf.multi_cell(_TW, 6, _safe(_strip_md(content)),
                                        new_x=self._XPos.LMARGIN, new_y=self._YPos.NEXT)
                self._ln(2)

            elif kind == "quote":
                text = content
                if "**Visual:" in text or (text.startswith("*") and text.endswith("*")):
                    continue
                self._insight_callout(text)

            elif kind == "hr":
                self._set_draw(*_C_BORDER)
                self.pdf.line(_ML, self._y(), _A4_W - _MR, self._y())
                self._ln(5)

            elif kind == "para":
                self._render_paragraph(content)

        flush_table()

    # ── Visual embed ──────────────────────────────────────────

    def _embed_visual(self, img_bytes: bytes, title: str, insight: str):
        """
        Embed a chart/visual with:
        - 6mm top spacing
        - title bar
        - centered image (never wider than _TW, aspect ratio preserved)
        - insight caption box
        - 8mm bottom spacing
        """
        if not img_bytes or img_bytes[:4] != b'\x89PNG':
            return
        tmp = _tmp_png(img_bytes)
        try:
            # Read actual image dimensions to preserve aspect ratio
            from PIL import Image as _PILImage
            with _PILImage.open(tmp) as _im:
                px_w, px_h = _im.size
        except Exception:
            px_w, px_h = 1500, 930  # safe fallback (10:6.2 ratio)

        try:
            # Scale to 92% of text width, preserve aspect ratio
            img_w = round(_TW * 0.92)
            img_h = round(img_w * px_h / max(px_w, 1))
            # Cap height so it never overflows a page
            max_img_h = _A4_H - _MT - _MB - 40
            if img_h > max_img_h:
                img_h = max_img_h
                img_w = round(img_h * px_w / max(px_h, 1))

            insight_h = 14 if insight else 0
            total_h = 6 + 10 + img_h + insight_h + 8
            self._check_page_break(total_h)

            self._ln(6)

            # Title bar
            y0 = self._y()
            self._set_fill(*_C_PLIGHT)
            self._set_draw(*_C_PBORDER)
            self.pdf.set_line_width(0.3)
            self.pdf.rect(_ML, y0, _TW, 9, "FD")
            self._set_fill(*_C_PRIMARY)
            self.pdf.rect(_ML, y0, 3, 9, "F")
            self._font("B", 9.5)
            self._set_color(*_C_PRIMARY)
            self.pdf.set_xy(_ML + 6, y0 + 0.5)
            self.pdf.cell(_TW - 6, 8, _safe(title),
                          new_x=self._XPos.LMARGIN, new_y=self._YPos.TOP)
            self.pdf.set_y(y0 + 11)

            # Image — centered horizontally
            x_img = _ML + (_TW - img_w) / 2
            self.pdf.image(tmp, x=x_img, y=self._y(), w=img_w, h=img_h)
            self.pdf.set_y(self._y() + img_h + 3)

            # Insight caption box
            if insight:
                y1 = self._y()
                self._set_fill(*_C_CARD)
                self._set_draw(*_C_BORDER)
                self.pdf.set_line_width(0.2)
                self.pdf.rect(_ML, y1, _TW, 11, "FD")
                self._font("I", 8)
                self._set_color(*_C_MUTED)
                self.pdf.set_xy(_ML + 4, y1 + 2)
                self._mcell(_TW - 8, 4.5, _safe(insight[:200]))
                self.pdf.set_y(y1 + 11)

            self._ln(8)

        except Exception as e:
            print(f"  [WARN] PDF visual embed error ({title}): {e}")
        finally:
            _unlink(tmp)

    # ── References section ────────────────────────────────────

    def _render_references(self, citations: list):
        if not citations:
            return
        self._check_page_break(24)
        self._ln(8)
        self.toc_entries.append(("References", self.pdf.page_no()))

        # Heading
        y0 = self._y()
        self._set_fill(*_C_PRIMARY)
        self._rect(_ML, y0, 4, 11)
        self._set_fill(*_C_PLIGHT)
        self._rect(_ML + 4, y0, _TW - 4, 11)
        self._font("B", 12)
        self._set_color(*_C_PRIMARY)
        self.pdf.set_xy(_ML + 10, y0 + 1)
        self._cell(_TW - 10, 9, "References")

        # Separator
        self._set_draw(*_C_PBORDER)
        self.pdf.set_line_width(0.4)
        self.pdf.line(_ML, y0 + 11, _A4_W - _MR, y0 + 11)
        self.pdf.set_line_width(0.2)
        self.pdf.set_y(y0 + 16)

        for i, c in enumerate(citations):
            self._check_page_break(14)
            row_y = self._y()

            # Alternating row background
            if i % 2 == 0:
                self._set_fill(*_C_CARD)
                self.pdf.rect(_ML, row_y, _TW, 12, "F")

            m = re.match(r"(\[(?:Web|Doc)\s*\d+\])\s+(.*)", c)
            if m:
                tag  = m.group(1)
                rest = m.group(2).strip()

                # Split title and URL
                # Format: "Title — https://..." or "Title - https://..."
                url_match = re.search(r"(https?://\S+)", rest)
                url = url_match.group(1) if url_match else ""
                title_part = re.sub(r"\s*[-—]\s*https?://\S+", "", rest).strip()
                title_clean = _strip_md(title_part)

                # Tag badge
                self._set_fill(*_C_PLIGHT)
                self._set_draw(*_C_PBORDER)
                self.pdf.set_line_width(0.2)
                self.pdf.rect(_ML + 2, row_y + 1.5, 20, 6, "FD")
                self._font("B", 7.5)
                self._set_color(*_C_PRIMARY)
                self.pdf.set_xy(_ML + 2, row_y + 1.5)
                self.pdf.cell(20, 6, _safe(tag), align="C")

                # Title line
                self._font("", 8.5)
                self._set_color(*_C_TEXT)
                self.pdf.set_xy(_ML + 24, row_y + 1.5)
                self.pdf.multi_cell(_TW - 26, 5, _safe(title_clean),
                                    new_x=self._XPos.LMARGIN, new_y=self._YPos.NEXT)

                # URL line (smaller, muted, same indent)
                if url:
                    self._font("", 7.5)
                    self._set_color(*_C_MUTED)
                    self.pdf.set_xy(_ML + 24, self._y())
                    self.pdf.multi_cell(_TW - 26, 4.5, _safe(url),
                                        new_x=self._XPos.LMARGIN, new_y=self._YPos.NEXT)

                row_h = 13 if url else 9
            else:
                self._font("", 8.5)
                self._set_color(*_C_TEXT)
                self.pdf.set_xy(_ML + 4, row_y + 2)
                self._mcell(_TW - 6, 5, _safe(_strip_md(c)))
                row_h = 9

            self.pdf.set_y(row_y + row_h)

    # ── TOC finalizer (no-op: TOC is single-pass, no page numbers) ──

    def _finalize_toc(self, sections: list):
        """
        Go back to the TOC page and overwrite it with real page numbers.
        toc_entries is populated by _section_heading during content build.
        """
        if self.toc_page is None:
            return

        # Build heading -> page number map from toc_entries (first occurrence wins)
        page_nums = {}
        for heading, pg in self.toc_entries:
            if heading not in page_nums:
                page_nums[heading] = pg

        current_page = self.pdf.page
        self.pdf.page = self.toc_page
        self._draw_toc_shell(sections, page_nums=page_nums)
        self.pdf.page = current_page

    # ── Mindmap final page ────────────────────────────────────

    def _render_mindmap(self, img_bytes: bytes):
        """
        Render mindmap on its own white-background page.
        Image fills the page width while preserving aspect ratio.
        """
        if not img_bytes or img_bytes[:4] != b'\x89PNG':
            return
        tmp = _tmp_png(img_bytes)
        try:
            try:
                from PIL import Image as _PILImage
                with _PILImage.open(tmp) as _im:
                    px_w, px_h = _im.size
            except Exception:
                px_w, px_h = 1800, 700

            self.pdf.add_page()
            self.pdf.set_auto_page_break(False)
            self.toc_entries.append(("Concept Map", self.pdf.page_no()))

            # White background
            self._set_fill(*_C_WHITE)
            self.pdf.rect(0, 0, _A4_W, _A4_H, "F")

            # Title bar — light blue strip at top
            self._set_fill(*_C_PLIGHT)
            self.pdf.rect(0, 0, _A4_W, 22, "F")
            self._set_draw(*_C_PBORDER)
            self.pdf.set_line_width(0.4)
            self.pdf.line(0, 22, _A4_W, 22)
            self.pdf.set_line_width(0.2)

            self._font("B", 13)
            self._set_color(*_C_PRIMARY)
            self.pdf.set_xy(_ML, 6)
            self.pdf.cell(_TW, 10, _safe("Concept Map — " + self.topic[:50]),
                          align="C")

            # Image: fit printable A4 width, preserve aspect ratio
            avail_w = _TW
            avail_h = _A4_H - 36
            img_w = avail_w
            img_h = round(img_w * px_h / max(px_w, 1))
            if img_h > avail_h:
                img_h = avail_h
                img_w = round(img_h * px_w / max(px_h, 1))

            x_img = _ML + (_TW - img_w) / 2
            y_img = 25

            self.pdf.image(tmp, x=x_img, y=y_img, w=img_w, h=img_h)

            # Caption at bottom
            self._font("I", 7.5)
            self._set_color(*_C_MUTED)
            self.pdf.set_xy(_ML, _A4_H - 14)
            self.pdf.cell(_TW, 6,
                "Key concepts, findings, metrics and trends extracted from the report.",
                align="C")

            self.pdf.set_auto_page_break(auto=True, margin=_MB + 6)

        except Exception as e:
            print(f"  [WARN] Mindmap page error: {e}")
        finally:
            _unlink(tmp)


    # ── Master build ──────────────────────────────────────────

    def build(self, content: str, visuals: dict, citations: list,
              section_visual_map: dict, visual_titles: dict,
              visual_insights: dict):

        content = fix_markdown_structure(content)
        title, sections = parse_report(content)

        self.build_cover()
        self.build_toc(sections)
        self.pdf.add_page()
        self._reset_content_cursor()
        sec_num      = 0
        used_visuals: set = set()
        seen_metrics: set = set()   # shared across sections — prevents duplicate tiles

        for s in sections:
            # H1 title — rendered once at top of content
            if s.level == 1:
                self._check_page_break(22)
                self._font("B", 18)
                self._set_color(*_C_DARK)
                self.pdf.set_x(_ML)
                # Capture y before mcell so underline is directly below text
                title_y = self._y()
                self._mcell(_TW, 11, _safe(s.heading))
                underline_y = title_y + 12
                self._set_draw(*_C_PRIMARY)
                self.pdf.set_line_width(0.8)
                self.pdf.line(_ML, underline_y, _A4_W - _MR, underline_y)
                self.pdf.set_line_width(0.2)
                self.pdf.set_y(underline_y + 8)
                continue

            # References — special renderer
            if "reference" in s.heading.lower():
                self._render_references(citations)
                continue

            # Skip completely empty sections
            if not s.body.strip():
                continue

            sec_num += 1
            self._section_heading(s.heading, sec_num)

            # Metric tiles for data-rich sections
            metrics = _extract_metrics_from_body(s.body, seen_global=seen_metrics)
            if metrics and any(kw in s.heading.lower() for kw in
                               ("executive", "summary", "data", "statistic", "finding",
                                "analysis", "conclusion", "overview")):
                self._metric_tiles(metrics)

            # Body text
            self._render_body(s.body)

            # Section visual — rendered after body content, no extra gap needed
            # (_render_body already ends with _ln(2), _embed_visual adds _ln(6) before image)
            visual_key = ""
            h_lower    = s.heading.lower()
            for kw, vk in section_visual_map.items():
                if kw in h_lower:
                    visual_key = vk
                    break
            if visual_key and visual_key in visuals and visual_key not in used_visuals:
                used_visuals.add(visual_key)
                self._embed_visual(
                    visuals[visual_key],
                    visual_titles.get(visual_key, visual_key),
                    visual_insights.get(visual_key, ""),
                )
            else:
                # No visual — add spacing between sections
                self._ln(4)

        if "mindmap" in visuals:
            self._render_mindmap(visuals["mindmap"])

        self._finalize_toc(sections)

        return self.pdf


def save_pdf(content: str, topic: str, visuals: dict,
             citations: list, section_visual_map: dict,
             visual_titles: dict, visual_insights: dict,
             output_path: str = "") -> str:
    """Build and save the production PDF. Returns path or ''.

    output_path: if provided by citation_agent's directory tool, use that exact path.
                 otherwise falls back to the flat OUTPUT folder (legacy behaviour).
    """
    if output_path:
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        path = output_path
    else:
        os.makedirs(OUTPUT, exist_ok=True)
        path = os.path.join(OUTPUT, f"{_slug(topic)}_{_ts()}.pdf")
    try:
        builder = _ReportPDF(topic)
        pdf     = builder.build(content, visuals, citations,
                                section_visual_map, visual_titles, visual_insights)
        pdf.set_title(_safe(topic)[:120])
        pdf.set_author("AI Research Pipeline")
        pdf.set_subject("Research Report (A4)")
        pdf.output(path)
        size = os.path.getsize(path)
        if size < 2000:
            print(f"  [WARN] PDF suspiciously small ({size} bytes)")
            return ""
        print(f"  [OK] PDF saved: {os.path.basename(path)} ({size:,} bytes)")
        return path
    except Exception as e:
        print(f"  [WARN] PDF error: {e}")
        import traceback
        traceback.print_exc()
        return ""
