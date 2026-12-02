# -*- coding: utf-8 -*-
"""
pdf_exporter.py —— Textbook-Grade Continuous Single-Page Long PDF Vector Exporter (v3).

Design Principles:
  1. One Handout = One Continuous Single-Page Vector PDF:
     - Preserves the single ultra-long scroll sheet format for effortless sharing and tablet annotation.
     - Uses adaptive print scaling (`scale <= 1.0`) + PyMuPDF (`fitz`) vector composition so every single-lecture
       or lesson-plan PDF is strictly 1 continuous vector page (`page_count == 1`) within ISO 32000 viewer limits.
  2. Minimal Visual Containers & Clear 3-Level Hierarchy:
     - Level 1: Major Sections (`关键公式与概念速查`, `基本概念与公式推导`, `典型例题与变式`, `巩固练习与自检`, etc.)
     - Level 2: Concept / Example Title (with source boundary badge `课堂原题` / `优化讲解` / `补充变式` & muted timestamp)
     - Level 3: `步骤 1`, `步骤 2`... or named verification blocks (`不变量验算`, `换点验证`)
     - Ordinary examples use at most 1 outer frame, 1 final conclusion frame, and at most 1 necessary pitfall box.
       Display equations, SVG diagrams, Given/Find bands, physical notes, and teacher notes have zero nested card borders.
"""

from __future__ import annotations

import html
import math
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .db import Database
from .study_hub import _strip_redundant_label, build_study_hub_overview, sanitize_pedagogy_svg

PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Chromium `page.pdf` single-sheet height limit is ~16,380 CSS px (~12,285 pt < 14,400 pt ISO 32000 viewer limit)
TARGET_MAX_PAGE_CSS_PX = 15800
CANVAS_WIDTH_PX = 820

_MATH_OR_CODE_TOKEN_RE = re.compile(
    r"(\$\$[\s\S]+?\$\$|\\\[[\s\S]+?\\\]|\$[^$\n]+\$|\\\([\s\S]+?\\\)|`[^`\n]+`)"
)
_LEADING_STEP_PREFIX_RE = re.compile(
    r"^(?:第\s*\d+\s*步|步骤\s*\d+)\s*(?:[｜|:：.\-—]\s*)?"
)
_VERIFY_TITLE_HINT_RE = re.compile(r"(验算|验证|自检|核验|换到|换点)")


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def _format_prose_html(raw: Any) -> str:
    """
    Safely format prose containing inline/display LaTeX, `**bold**` (even when wrapping `$math$`), and ``code``.
    Tokenizes math/code spans BEFORE `**...**` replacement so raw `**` markers never leak into output.
    """
    txt = str(raw or "").strip()
    if not txt:
        return ""

    tokens: List[str] = []

    def _stash(m: re.Match[str]) -> str:
        seg = m.group(0)
        idx = len(tokens)
        if seg.startswith("`") and seg.endswith("`"):
            tokens.append(f'<code class="dt-code">{_esc(seg[1:-1])}</code>')
        else:
            tokens.append(_esc(seg))
        return f"\x00DTTOK{idx}\x00"

    stashed = _MATH_OR_CODE_TOKEN_RE.sub(_stash, txt)
    escaped = _esc(stashed)
    escaped = re.sub(r"\*\*([\s\S]+?)\*\*", r"<strong>\1</strong>", escaped)
    escaped = escaped.replace("\n", "<br/>")

    def _restore(m: re.Match[str]) -> str:
        t_idx = int(m.group(1))
        return tokens[t_idx] if 0 <= t_idx < len(tokens) else ""

    return re.sub(r"\x00DTTOK(\d+)\x00", _restore, escaped)


def _wrap_display_latex(latex_str: Any, subtle_bg: bool = False) -> str:
    clean = str(latex_str or "").strip()
    if not clean:
        return ""
    clean = re.sub(r"^\$\$|\$\$$", "", clean).strip()
    clean = re.sub(r"^\\\[|\\\]$", "", clean).strip()
    clean = re.sub(r"^\$|\$$", "", clean).strip()
    if not clean:
        return ""
    cls = "dt-math-key" if subtle_bg else "dt-math-block"
    return f'<div class="{cls}">$${_esc(clean)}$$</div>'


def _locate_katex_dir() -> Optional[Path]:
    candidates = [
        PROJECT_ROOT / "frontend" / "dist" / "vendor" / "katex",
        PROJECT_ROOT / "frontend" / "public" / "vendor" / "katex",
        PROJECT_ROOT / "frontend" / "node_modules" / "katex" / "dist",
    ]
    for c in candidates:
        if (c / "katex.min.js").is_file() and (c / "katex.min.css").is_file():
            return c
    return None


def _locate_browser_executable() -> Optional[str]:
    env_bin = os.environ.get("DAYTRACE_BROWSER_BIN", "").strip()
    if env_bin and os.path.isfile(env_bin):
        return env_bin

    pf = os.environ.get("ProgramFiles", "")
    pfx86 = os.environ.get("ProgramFiles(x86)", "")
    local_app = os.environ.get("LOCALAPPDATA", "")
    win_candidates = [
        str(Path(b) / sub)
        for b in (pfx86, pf, local_app)
        if b
        for sub in (
            "Microsoft/Edge/Application/msedge.exe",
            "Google/Chrome/Application/chrome.exe",
        )
    ]
    mac_linux_candidates = [
        "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/usr/bin/chromium",
        "/usr/bin/chromium-browser",
        "/usr/bin/google-chrome",
        "/usr/bin/microsoft-edge",
    ]
    for p in win_candidates + mac_linux_candidates:
        if os.path.isfile(p):
            return p
    for cmd in ("msedge", "google-chrome", "chromium", "chromium-browser", "chrome"):
        w = shutil.which(cmd)
        if w:
            return w
    return None


def _source_badge_html(badge: Any) -> str:
    b = str(badge or "").strip()
    if not b:
        return ""
    cls = "dt-src-badge"
    if b == "课堂原题":
        cls += " dt-src-orig"
    elif b == "补充变式":
        cls += " dt-src-var"
    else:
        cls += " dt-src-opt"
    return f'<span class="{cls}">{_esc(b)}</span>'


def _editorial_css() -> str:
    return f"""
    @page {{ margin: 0; }}
    * {{ box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }}
    html, body {{
      margin: 0;
      padding: 0;
      width: {CANVAS_WIDTH_PX}px;
      background: #FFFFFF;
      color: #0F172A;
      font-family: "Segoe UI Variable Text", "PingFang SC", "HarmonyOS Sans SC", "Microsoft YaHei UI", "Noto Sans SC", system-ui, sans-serif;
      font-size: 16px;
      line-height: 1.74;
      letter-spacing: 0.008em;
    }}
    .dt-sheet {{
      width: {CANVAS_WIDTH_PX}px;
      margin: 0 auto;
      padding: 44px 52px 52px 52px;
      background: #FFFFFF;
    }}
    /* Header & Opening Route */
    .dt-hero {{
      border-bottom: 2px solid #0F172A;
      padding-bottom: 22px;
      margin-bottom: 30px;
    }}
    .dt-eyebrow-row {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
      font-size: 12px;
      color: #64748B;
      margin-bottom: 8px;
    }}
    .dt-pill {{
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 6px;
      font-weight: 600;
      font-size: 11.5px;
      background: #EFF6FF;
      color: #1D4ED8;
    }}
    .dt-pill-muted {{
      background: #F1F5F9;
      color: #475569;
      font-weight: 500;
      font-family: ui-monospace, "Cascadia Mono", Consolas, monospace;
    }}
    h1.dt-title {{
      margin: 0 0 14px 0;
      font-size: 24px;
      line-height: 1.35;
      font-weight: 750;
      color: #0F172A;
      letter-spacing: -0.01em;
    }}
    .dt-lead-question {{
      margin: 10px 0 0 0;
      padding-left: 13px;
      border-left: 3px solid #0F172A;
      font-size: 15.5px;
      line-height: 1.7;
      color: #1E293B;
    }}
    .dt-roadmap {{
      margin-top: 14px;
      padding: 10px 14px;
      border-radius: 8px;
      background: #F8FAFC;
      font-size: 13.8px;
      line-height: 1.65;
      color: #334155;
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 6px 8px;
    }}
    .dt-roadmap-lbl {{
      font-weight: 700;
      color: #0F172A;
      margin-right: 2px;
    }}
    .dt-roadmap-step {{
      display: inline-flex;
      align-items: baseline;
      gap: 4px;
    }}
    .dt-roadmap-arr {{
      color: #94A3B8;
      font-size: 12px;
    }}

    /* Level 1: Major Sections */
    .dt-sec {{
      margin-top: 38px;
    }}
    .dt-sec-hdr {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      border-bottom: 1.5px solid #0F172A;
      padding-bottom: 6px;
      margin-bottom: 18px;
    }}
    .dt-sec-hdr h2 {{
      margin: 0;
      font-size: 19px;
      font-weight: 750;
      color: #0F172A;
      letter-spacing: -0.005em;
    }}
    .dt-sec-cnt {{
      font-size: 12px;
      color: #64748B;
      font-family: ui-monospace, Consolas, monospace;
    }}

    /* Provenance Badges & Low-Weight Metadata */
    .dt-src-badge {{
      display: inline-flex;
      align-items: center;
      padding: 1px 7px;
      border-radius: 4px;
      font-size: 11.5px;
      font-weight: 600;
      line-height: 1.5;
    }}
    .dt-src-orig {{ background: #EFF6FF; color: #1D4ED8; }}
    .dt-src-opt  {{ background: #F1F5F9; color: #334155; }}
    .dt-src-var  {{ background: #ECFDF5; color: #047857; }}

    .dt-meta-line {{
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 7px;
      font-size: 12px;
      color: #94A3B8;
      margin-bottom: 3px;
    }}
    .dt-meta-mono {{
      font-family: ui-monospace, Consolas, monospace;
      font-size: 11.5px;
      color: #94A3B8;
    }}

    /* Concept Blocks: clean divider separation (zero heavy nested cards) */
    .dt-concept-block {{
      padding: 4px 0 24px 0;
      margin-bottom: 22px;
      border-bottom: 1px solid #E2E8F0;
    }}
    .dt-concept-block:last-child {{
      border-bottom: none;
      margin-bottom: 0;
      padding-bottom: 4px;
    }}

    /* Ordinary Example Outer Frame (Container #1 of max 3) */
    .dt-example-frame {{
      border: 1px solid #CBD5E1;
      border-radius: 12px;
      padding: 20px 24px;
      margin-bottom: 22px;
      background: #FFFFFF;
    }}
    .dt-item-hdr {{
      margin-bottom: 12px;
    }}
    /* Level 2: Concept / Example Title */
    h3.dt-item-title {{
      margin: 0;
      font-size: 17.5px;
      font-weight: 700;
      color: #0F172A;
      line-height: 1.42;
    }}

    /* Inline Body Labels (NOT pseudo-headings!) */
    .dt-prose {{
      margin: 8px 0;
      color: #1E293B;
      max-width: 43em;
    }}
    .dt-inline-lbl {{
      font-weight: 600;
      color: #0F172A;
    }}
    .dt-inline-lbl-blue {{
      font-weight: 600;
      color: #1D4ED8;
    }}
    .dt-inline-lbl-green {{
      font-weight: 600;
      color: #047857;
    }}

    /* Borderless Schematic SVG */
    .dt-svg-wrap {{
      margin: 14px 0;
      padding: 6px 0;
      text-align: center;
    }}
    .dt-svg-wrap svg {{
      max-width: 100%;
      max-height: 245px;
      height: auto;
      display: block;
      margin: 0 auto;
      color: #0F172A;
    }}
    .dt-svg-cap {{
      margin-top: 6px;
      font-size: 13px;
      line-height: 1.5;
      color: #64748B;
    }}

    /* Borderless Display Math ( Vertically Aligned ) */
    .dt-math-block {{
      margin: 8px 0;
      padding: 4px 0 4px 12px;
      overflow-x: hidden;
      font-size: 16px;
      color: #0F172A;
    }}
    .dt-math-block .katex-display,
    .dt-math-block .katex-display > .katex {{
      text-align: left !important;
      margin: 0.25em 0 !important;
    }}
    .dt-math-key {{
      margin: 10px 0;
      padding: 10px 16px;
      border-radius: 8px;
      background: #F8FAFC;
      overflow-x: hidden;
      font-size: 16px;
      color: #0F172A;
    }}
    .katex-display {{
      margin: 0.3em 0 !important;
    }}

    /* Borderless Subtle Given / Find Band (NO heavy colored card borders) */
    .dt-given-band {{
      margin: 12px 0 14px 0;
      padding: 11px 15px;
      border-radius: 8px;
      background: #F8FAFC;
      font-size: 14.8px;
      line-height: 1.66;
    }}
    .dt-given-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 18px;
    }}
    .dt-given-head {{
      font-size: 12.5px;
      font-weight: 700;
      color: #1D4ED8;
      margin-bottom: 4px;
    }}
    .dt-find-head {{
      font-size: 12.5px;
      font-weight: 700;
      color: #0F172A;
      margin-bottom: 4px;
    }}
    .dt-sym-band {{
      margin: 8px 0 12px 0;
      padding: 9px 14px;
      border-radius: 8px;
      background: #F8FAFC;
      font-size: 14.5px;
      line-height: 1.65;
      color: #334155;
    }}

    /* Level 3: Steps & Symmetrical 2-Case Comparison (zero nested cards) */
    .dt-step-list {{
      margin: 12px 0;
      display: flex;
      flex-direction: column;
      gap: 12px;
    }}
    .dt-step-item {{
      padding: 0;
    }}
    .dt-step-title {{
      font-weight: 700;
      font-size: 15px;
      color: #0F172A;
      margin-bottom: 3px;
    }}
    .dt-cases-grid {{
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 20px;
      margin: 14px 0;
      padding: 12px 0;
      border-top: 1px solid #E2E8F0;
      border-bottom: 1px solid #E2E8F0;
    }}
    .dt-case-col:first-child {{
      padding-right: 16px;
      border-right: 1px solid #E2E8F0;
    }}
    .dt-case-title {{
      font-weight: 700;
      font-size: 15px;
      color: #0F172A;
      margin-bottom: 8px;
    }}
    .dt-case-sub {{
      font-weight: 400;
      font-size: 13px;
      color: #64748B;
      margin-left: 6px;
    }}
    .dt-case-conc {{
      margin-top: 8px;
      padding-top: 6px;
      border-top: 1px dashed #E2E8F0;
      font-size: 14.5px;
      color: #1E293B;
    }}

    /* Final Conclusion Frame (Container #2 of max 3) */
    .dt-conclusion-frame {{
      margin-top: 14px;
      border: 1.5px solid #0F172A;
      border-radius: 8px;
      padding: 10px 14px;
      background: #F8FAFC;
      font-size: 15.2px;
      line-height: 1.68;
      color: #0F172A;
    }}

    /* Necessary Pitfall Box (Container #3 of max 3) */
    .dt-trap-box {{
      margin-top: 11px;
      border-left: 3px solid #E11D48;
      border-radius: 0 6px 6px 0;
      background: #FFF1F2;
      padding: 8px 13px;
      font-size: 14.5px;
      line-height: 1.65;
      color: #881337;
    }}

    /* Inline Follow-up Variant & Small Gray Notes */
    .dt-variant-inline {{
      margin-top: 14px;
      padding-top: 11px;
      border-top: 1px dashed #CBD5E1;
      font-size: 14.8px;
      line-height: 1.68;
      color: #1E293B;
    }}
    .dt-muted-note {{
      margin-top: 8px;
      font-size: 13px;
      line-height: 1.58;
      color: #64748B;
    }}

    /* Practice Section (Problems Only in Body) & Back Answer Key */
    .dt-practice-item {{
      padding: 14px 0;
      border-bottom: 1px solid #E2E8F0;
    }}
    .dt-practice-item:last-child {{
      border-bottom: none;
    }}
    .dt-ans-item {{
      padding: 12px 0;
      border-bottom: 1px dashed #CBD5E1;
      font-size: 14.8px;
    }}
    .dt-ans-item:last-child {{
      border-bottom: none;
    }}

    /* Formula Quick-Map, Pitfall Quick-Table & Glossary Table */
    table.dt-table {{
      width: 100%;
      border-collapse: collapse;
      font-size: 14px;
      line-height: 1.6;
    }}
    table.dt-table th, table.dt-table td {{
      border-bottom: 1px solid #E2E8F0;
      padding: 9px 10px;
      text-align: left;
      vertical-align: top;
    }}
    table.dt-table th {{
      border-top: 1px solid #CBD5E1;
      border-bottom: 1.5px solid #94A3B8;
      background: #F8FAFC;
      font-weight: 700;
      font-size: 13px;
      color: #334155;
    }}
    table.dt-formula-map td .katex-display {{
      margin: 0.15em 0 !important;
      text-align: left !important;
    }}
    table.dt-formula-map td .katex-display > .katex {{
      text-align: left !important;
    }}

    /* End-of-Doc Classroom Blackboard Archive (Compact 4-Column) */
    .dt-board-grid {{
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 9px;
    }}
    .dt-board-item {{
      border: 1px solid #E2E8F0;
      border-radius: 7px;
      padding: 5px;
      background: #FFFFFF;
    }}
    .dt-board-item img {{
      width: 100%;
      aspect-ratio: 4 / 3;
      object-fit: cover;
      border-radius: 4px;
      display: block;
    }}
    .dt-board-cap {{
      margin-top: 4px;
      font-size: 11px;
      line-height: 1.38;
      color: #475569;
    }}

    ul.dt-clean-ul {{
      margin: 2px 0 0 0;
      padding-left: 17px;
    }}
    ul.dt-clean-ul li {{
      margin-bottom: 3px;
    }}
    ol.dt-clean-ol {{
      margin: 4px 0 0 0;
      padding-left: 20px;
    }}
    ol.dt-clean-ol li {{
      margin-bottom: 6px;
    }}
    code.dt-code {{
      background: #F1F5F9;
      padding: 1px 5px;
      border-radius: 4px;
      font-size: 0.9em;
      font-family: ui-monospace, Consolas, monospace;
    }}
    """


def _render_given_find_html(given: List[str], find: List[str], scene_setup: str = "") -> str:
    if not given and not find and not scene_setup:
        return ""
    if given or find:
        g_items = "".join(f"<li>{_format_prose_html(x)}</li>" for x in (given or []))
        f_items = "".join(f"<li>{_format_prose_html(x)}</li>" for x in (find or []))
        cols = []
        if g_items:
            cols.append(f'<div><div class="dt-given-head">已知条件</div><ul class="dt-clean-ul">{g_items}</ul></div>')
        if f_items:
            cols.append(f'<div><div class="dt-find-head">求解目标</div><ul class="dt-clean-ul">{f_items}</ul></div>')
        inner = f'<div class="dt-given-grid">{"".join(cols)}</div>' if len(cols) == 2 else "".join(cols)
        return f'<div class="dt-given-band">{inner}</div>'
    return f'<div class="dt-given-band"><span class="dt-inline-lbl-blue">建模前提：</span>{_format_prose_html(scene_setup)}</div>'


def _render_steps_html(
    structured_steps: List[Dict[str, Any]],
    plain_steps: List[str],
    after_cases: bool = False,
) -> str:
    if structured_steps:
        items = []
        step_counter = 1
        for st in structured_steps:
            raw_title = str(st.get("title") or st.get("label") or "").strip()
            clean_title = _LEADING_STEP_PREFIX_RE.sub("", raw_title).strip()
            explicit_lbl = str(st.get("step_label") or "").strip()

            t_html = ""
            if explicit_lbl:
                joined = f"{_esc(explicit_lbl)}｜{_format_prose_html(clean_title)}" if clean_title else _esc(explicit_lbl)
                t_html = f'<div class="dt-step-title">{joined}</div>'
            elif clean_title:
                if after_cases and _VERIFY_TITLE_HINT_RE.search(clean_title):
                    t_html = f'<div class="dt-step-title">核验｜{_format_prose_html(clean_title)}</div>'
                else:
                    t_html = f'<div class="dt-step-title">步骤 {step_counter}｜{_format_prose_html(clean_title)}</div>'
                    step_counter += 1

            p_html = f'<div class="dt-prose" style="margin:3px 0">{_format_prose_html(st["prose"])}</div>' if st.get("prose") else ""
            m_html = _wrap_display_latex(st.get("latex_block"), subtle_bg=False) if st.get("latex_block") else ""
            e_html = f'<div style="color:#475569;font-size:14.5px">{_format_prose_html(st["explanation"])}</div>' if st.get("explanation") else ""
            items.append(f'<div class="dt-step-item">{t_html}{p_html}{m_html}{e_html}</div>')
        return f'<div class="dt-step-list">{"".join(items)}</div>'
    if plain_steps:
        items = []
        for idx, s in enumerate((x for x in plain_steps if str(x).strip()), 1):
            cleaned = _LEADING_STEP_PREFIX_RE.sub("", str(s).strip())
            items.append(
                f'<div class="dt-step-item">'
                f'<span class="dt-inline-lbl">步骤 {idx}：</span>{_format_prose_html(cleaned)}'
                f'</div>'
            )
        return f'<div class="dt-step-list">{"".join(items)}</div>'
    return ""


def _render_comparison_cases_html(cases: List[Dict[str, Any]]) -> str:
    if not cases:
        return ""
    cols = []
    for cs in cases:
        sub = f'<span class="dt-case-sub">{_format_prose_html(cs["subtitle"])}</span>' if cs.get("subtitle") else ""
        step_chunks = []
        for cst in cs.get("steps") or []:
            lbl = f'<span class="dt-inline-lbl">{_format_prose_html(cst["label"])}</span> ' if cst.get("label") else ""
            prs = _format_prose_html(cst.get("prose") or "")
            line_html = f'<div style="font-size:14.8px;color:#1E293B">{lbl}{prs}</div>' if (lbl or prs) else ""
            m_html = _wrap_display_latex(cst.get("latex_block"), subtle_bg=False) if cst.get("latex_block") else ""
            step_chunks.append(f'<div>{line_html}{m_html}</div>')
        conc_txt = _strip_redundant_label(cs.get("conclusion"))
        conc = f'<div class="dt-case-conc"><span class="dt-inline-lbl">小结：</span>{_format_prose_html(conc_txt)}</div>' if conc_txt else ""
        cols.append(
            f'<div class="dt-case-col">'
            f'<div class="dt-case-title">{_format_prose_html(cs.get("title") or "")}{sub}</div>'
            f'<div style="display:flex;flex-direction:column;gap:8px">{"".join(step_chunks)}</div>'
            f'{conc}'
            f'</div>'
        )
    return f'<div class="dt-cases-grid">{"".join(cols)}</div>'


def _render_variant_drill_html(vd: Optional[Dict[str, Any]]) -> str:
    if not isinstance(vd, dict) or not (vd.get("prompt") or vd.get("latex_block")):
        return ""
    badge = _source_badge_html(vd.get("source_badge") or "补充变式")
    t_txt = _format_prose_html(vd.get("title") or "变式思考")
    p_txt = _format_prose_html(vd.get("prompt") or "")
    m_html = _wrap_display_latex(vd.get("latex_block"), subtle_bg=False) if vd.get("latex_block") else ""
    c_txt = _strip_redundant_label(vd.get("conclusion"))
    c_html = f'<div style="margin-top:4px"><span class="dt-inline-lbl">变式结论：</span>{_format_prose_html(c_txt)}</div>' if c_txt else ""
    return (
        f'<div class="dt-variant-inline">'
        f'<div style="margin-bottom:4px">{badge} <span class="dt-inline-lbl">{t_txt}：</span>{p_txt}</div>'
        f'{m_html}{c_html}'
        f'</div>'
    )


def _build_lecture_body_html(
    sess: Dict[str, Any],
    data_dir: Path,
    include_boards: bool = True,
) -> str:
    sn = sess.get("study_notes") or {}
    subj = (sess.get("subject_name") or sn.get("subject_name") or "课程讲义").strip()
    tpl = (sn.get("subject_template") or sess.get("subject_template") or "math_physics").strip()
    title = (sn.get("lecture_title") or sess.get("title") or "课堂精修讲义").strip()
    ver_label = sn.get("version_label") or f"V{sess.get('active_study_version') or 1}"
    rec_date = sess.get("record_date") or ""
    span_str = f"{sess.get('start_wall_time') or ''}–{sess.get('end_wall_time') or ''}".strip("–")

    parts: List[str] = ['<div class="dt-sheet">']

    # ── Opening: Core Question + Knowledge Route ──
    parts.append('<header class="dt-hero">')
    parts.append('<div class="dt-eyebrow-row">')
    parts.append(f'<span class="dt-pill">{_esc(subj)}</span>')
    if rec_date:
        parts.append(f'<span class="dt-pill dt-pill-muted">{_esc(rec_date)} {("· " + _esc(span_str)) if span_str else ""}</span>')
    parts.append(f'<span class="dt-pill dt-pill-muted">{_esc(ver_label)}</span>')
    parts.append('</div>')
    parts.append(f'<h1 class="dt-title">{_format_prose_html(title)}</h1>')
    if sn.get("one_line_takeaway"):
        parts.append(
            f'<div class="dt-lead-question">'
            f'<span class="dt-inline-lbl">本讲核心问题：</span>{_format_prose_html(_strip_redundant_label(sn["one_line_takeaway"]))}'
            f'</div>'
        )
    roadmap = sn.get("learning_roadmap") or []
    if roadmap:
        steps_html = []
        for r_idx, r_txt in enumerate(roadmap, 1):
            steps_html.append(f'<span class="dt-roadmap-step"><strong>{r_idx}.</strong> {_format_prose_html(r_txt)}</span>')
        joined_rm = ' <span class="dt-roadmap-arr">→</span> '.join(steps_html)
        parts.append(f'<div class="dt-roadmap"><span class="dt-roadmap-lbl">知识路线：</span>{joined_rm}</div>')
    parts.append('</header>')

    # ── 1. Key Formula & Concept Map (Right after opening for instant orientation & exam review) ──
    formulas = sn.get("formulas_and_theorems") or []
    if tpl not in ("language", "theory_general") and formulas:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>关键公式与概念速查</h2><span class="dt-sec-cnt">{len(formulas)} 条</span></div>')
        parts.append('<table class="dt-table dt-formula-map"><thead><tr><th style="width:24%">概念 / 定理</th><th style="width:42%">核心公式</th><th style="width:34%">适用条件与位矢方向</th></tr></thead><tbody>')
        for fm in formulas:
            ref_bits = [x for x in (fm.get("time_label"), fm.get("source_ref")) if x]
            ref_sub = f'<div class="dt-meta-mono" style="margin-top:3px">{" · ".join(_esc(x) for x in ref_bits)}</div>' if ref_bits else ""
            ltx_cell = f"$${_esc(str(fm.get('latex') or '').strip())}$$" if fm.get("latex") else ""
            cond_parts = []
            if fm.get("condition"):
                cond_parts.append(_format_prose_html(fm["condition"]))
            if fm.get("usage"):
                cond_parts.append(f'<span style="color:#475569">{_format_prose_html(fm["usage"])}</span>')
            elif fm.get("physical_meaning"):
                cond_parts.append(f'<span style="color:#475569">{_format_prose_html(fm["physical_meaning"])}</span>')
            parts.append(
                f'<tr>'
                f'<td><strong>{_format_prose_html(fm.get("name") or "")}</strong>{ref_sub}</td>'
                f'<td>{ltx_cell}</td>'
                f'<td style="font-size:13.5px">{"<br/>".join(cond_parts)}</td>'
                f'</tr>'
            )
        parts.append('</tbody></table></section>')

    # ── 2. Fundamental Concepts & Derivations ──
    concepts = sn.get("concept_tutorials") or []
    if tpl != "language" and concepts:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>基本概念与公式推导</h2><span class="dt-sec-cnt">{len(concepts)} 节</span></div>')
        for idx, cp in enumerate(concepts, 1):
            parts.append('<article class="dt-concept-block">')
            parts.append('<div class="dt-item-hdr"><div class="dt-meta-line">')
            parts.append(f'<span class="dt-meta-mono">概念 {idx:02d}</span>')
            if cp.get("source_badge"):
                parts.append(_source_badge_html(cp["source_badge"]))
            trace_bits = [x for x in (cp.get("time_label"), cp.get("source_ref")) if x]
            if trace_bits:
                parts.append(f'<span class="dt-meta-mono">{" · ".join(_esc(x) for x in trace_bits)}</span>')
            parts.append(f'</div><h3 class="dt-item-title">{_format_prose_html(cp.get("title") or "")}</h3></div>')

            lead_q = _strip_redundant_label(cp.get("core_question") or cp.get("why_it_matters"))
            if lead_q:
                parts.append(f'<div class="dt-prose"><span class="dt-inline-lbl">核心问题：</span>{_format_prose_html(lead_q)}</div>')
            if cp.get("intuition"):
                parts.append(f'<div class="dt-prose">{_format_prose_html(cp["intuition"])}</div>')

            svg_clean = sanitize_pedagogy_svg(cp.get("svg_diagram") or "")
            if svg_clean:
                cap_html = f'<div class="dt-svg-cap">{_format_prose_html(cp.get("svg_caption") or "")}</div>' if cp.get("svg_caption") else ""
                parts.append(f'<div class="dt-svg-wrap">{svg_clean}{cap_html}</div>')

            if cp.get("formula_latex"):
                parts.append(_wrap_display_latex(cp["formula_latex"], subtle_bg=True))

            syms = cp.get("symbols") or []
            if syms:
                li = "".join(f"<li>{_format_prose_html(s)}</li>" for s in syms)
                parts.append(f'<div class="dt-sym-band"><span class="dt-inline-lbl-blue">符号说明与位矢方向：</span><ul class="dt-clean-ul">{li}</ul></div>')

            parts.append(_render_steps_html(cp.get("structured_steps") or [], cp.get("derivation_steps") or []))

            if cp.get("mini_example"):
                parts.append(f'<div class="dt-prose"><span class="dt-inline-lbl">即时检验：</span>{_format_prose_html(cp["mini_example"])}</div>')
            pj = _strip_redundant_label(cp.get("physical_judgment"))
            if pj:
                parts.append(f'<div class="dt-prose"><span class="dt-inline-lbl-green">物理判断：</span>{_format_prose_html(pj)}</div>')
            cc = _strip_redundant_label(cp.get("common_confusion"))
            if cc:
                parts.append(f'<div class="dt-trap-box"><strong>易错点：</strong>{_format_prose_html(cc)}</div>')
            parts.append(_render_variant_drill_html(cp.get("variant_drill")))

            cn = _strip_redundant_label(cp.get("correction_note"))
            if cn:
                parts.append(f'<div class="dt-muted-note"><strong>校对说明：</strong>{_format_prose_html(cn)}</div>')
            tn = _strip_redundant_label(cp.get("teacher_note"))
            if tn:
                parts.append(f'<div class="dt-muted-note">课堂备注：{_format_prose_html(tn)}</div>')
            parts.append('</article>')
        parts.append('</section>')

    # ── 3. Worked Classroom Examples & Variants (Max 1 outer frame + 1 conclusion frame + 1 optional pitfall box) ──
    examples = sn.get("worked_examples") or []
    if tpl not in ("language", "theory_general") and examples:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>典型例题与变式演练</h2><span class="dt-sec-cnt">{len(examples)} 题</span></div>')
        for idx, ex in enumerate(examples, 1):
            parts.append('<article class="dt-example-frame">')
            parts.append('<div class="dt-item-hdr"><div class="dt-meta-line">')
            parts.append(f'<span class="dt-meta-mono">例 {idx:02d}</span>')
            parts.append(_source_badge_html(ex.get("source_badge") or "课堂原题"))
            trace_bits = [x for x in (ex.get("time_label"), ex.get("source_ref")) if x]
            if trace_bits:
                parts.append(f'<span class="dt-meta-mono">{" · ".join(_esc(x) for x in trace_bits)}</span>')
            parts.append('</div>')
            clean_prob = re.sub(r"^例\s*\d+\s*[｜|:：]\s*", "", str(ex.get("problem") or "").strip())
            parts.append(f'<h3 class="dt-item-title">{_format_prose_html(clean_prob)}</h3></div>')

            cq = _strip_redundant_label(ex.get("core_question"))
            if cq and ex.get("complexity") != "simple":
                parts.append(f'<div class="dt-prose"><span class="dt-inline-lbl">核心问题：</span>{_format_prose_html(cq)}</div>')

            svg_clean = sanitize_pedagogy_svg(ex.get("svg_diagram") or "")
            if svg_clean:
                cap_html = f'<div class="dt-svg-cap">{_format_prose_html(ex.get("svg_caption") or "")}</div>' if ex.get("svg_caption") else ""
                parts.append(f'<div class="dt-svg-wrap">{svg_clean}{cap_html}</div>')

            parts.append(_render_given_find_html(ex.get("given") or [], ex.get("find") or [], ex.get("scene_setup") or ""))
            cases = ex.get("comparison_cases") or []
            parts.append(_render_comparison_cases_html(cases))
            parts.append(_render_steps_html(ex.get("structured_steps") or [], ex.get("steps") or [], after_cases=bool(cases)))

            conc_txt = _strip_redundant_label(ex.get("conclusion"))
            if conc_txt:
                parts.append(f'<div class="dt-conclusion-frame"><span class="dt-inline-lbl">结论：</span>{_format_prose_html(conc_txt)}</div>')

            pchk = _strip_redundant_label(ex.get("physical_check"))
            if pchk and ex.get("complexity") not in ("simple", "trap"):
                parts.append(f'<div class="dt-prose" style="font-size:14.8px"><span class="dt-inline-lbl-green">物理核验：</span>{_format_prose_html(pchk)}</div>')

            ktrap = _strip_redundant_label(ex.get("key_trap"))
            if ktrap and ex.get("complexity") != "simple":
                parts.append(f'<div class="dt-trap-box"><strong>易错点：</strong>{_format_prose_html(ktrap)}</div>')

            parts.append(_render_variant_drill_html(ex.get("variant_drill")))

            c_note = _strip_redundant_label(ex.get("correction_note"))
            if c_note:
                parts.append(f'<div class="dt-muted-note"><strong>校对说明：</strong>{_format_prose_html(c_note)}</div>')
            t_note = _strip_redundant_label(ex.get("teacher_note"))
            if t_note:
                parts.append(f'<div class="dt-muted-note">教师备注：{_format_prose_html(t_note)}</div>')
            parts.append('</article>')
        parts.append('</section>')

    # ── Language / Theory Passages ──
    passages = sn.get("language_passages") or []
    if passages:
        sec_title = "精听语篇拆解" if tpl == "language" else "知识模块梳理"
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>{sec_title}</h2><span class="dt-sec-cnt">{len(passages)} 段</span></div>')
        for idx, pg in enumerate(passages, 1):
            parts.append('<article class="dt-concept-block">')
            parts.append(f'<h3 class="dt-item-title">{idx}. {_format_prose_html(pg.get("topic") or "")}</h3>')
            if pg.get("key_takeaway"):
                parts.append(f'<div class="dt-prose">{_format_prose_html(pg["key_takeaway"])}</div>')
            if pg.get("listening_trap"):
                parts.append(f'<div class="dt-trap-box"><strong>易错注意：</strong>{_format_prose_html(_strip_redundant_label(pg["listening_trap"]))}</div>')
            parts.append('</article>')
        parts.append('</section>')

    # ── 4. Independent Consolidation Exercises (PROBLEMS ONLY in body!) & Self-Check Questions ──
    practices = sn.get("practice_exercises") or []
    self_checks = sn.get("self_check_questions") or []
    if practices or self_checks:
        parts.append('<section class="dt-sec">')
        cnt_lbl = f"{len(practices)} 道练习" + (f" · {len(self_checks)} 问自检" if self_checks else "")
        parts.append(f'<div class="dt-sec-hdr"><h2>巩固练习与自检问题</h2><span class="dt-sec-cnt">{_esc(cnt_lbl)}（答案与核验集中附后）</span></div>')
        for idx, pe in enumerate(practices, 1):
            parts.append('<div class="dt-practice-item">')
            parts.append('<div class="dt-meta-line">')
            parts.append(f'<span class="dt-meta-mono" style="color:#0F172A;font-weight:700">练习 {idx:02d}</span>')
            parts.append(_source_badge_html(pe.get("source_badge") or "补充变式"))
            if pe.get("category"):
                parts.append(f'<span class="dt-meta-mono">[{_esc(pe["category"])}]</span>')
            if pe.get("topic"):
                parts.append(f'<span style="color:#475569;font-size:13px">{_format_prose_html(pe["topic"])}</span>')
            parts.append('</div>')
            parts.append(f'<div class="dt-prose" style="margin-top:4px">{_format_prose_html(pe.get("question") or "")}</div>')
            svg_p = sanitize_pedagogy_svg(pe.get("svg_diagram") or "")
            if svg_p:
                cap_p = f'<div class="dt-svg-cap">{_format_prose_html(pe.get("svg_caption") or "")}</div>' if pe.get("svg_caption") else ""
                parts.append(f'<div class="dt-svg-wrap">{svg_p}{cap_p}</div>')
            parts.append(_render_given_find_html(pe.get("given") or [], pe.get("find") or []))
            parts.append('</div>')

        if self_checks:
            parts.append('<div style="margin-top:16px;padding:12px 16px;border-radius:8px;background:#F8FAFC">')
            parts.append('<div style="font-weight:700;font-size:14.5px;margin-bottom:6px;color:#0F172A">理解与概念自检（尝试合上推导独立口述）</div>')
            sc_li = "".join(f'<li>{_format_prose_html(sq.get("question") or "")}</li>' for sq in self_checks)
            parts.append(f'<ol class="dt-clean-ol" style="font-size:14.8px;color:#1E293B">{sc_li}</ol>')
            parts.append('</div>')
        parts.append('</section>')

    # ── 5. Compact 3-Column Pitfall Quick-Check Table (Replaces bulky pink card stack) ──
    pitfall_rows = sn.get("pitfall_table") or []
    signals = sn.get("exam_signals") or []
    if pitfall_rows or signals:
        parts.append('<section class="dt-sec">')
        rows_cnt = len(pitfall_rows) if pitfall_rows else len(signals)
        parts.append(f'<div class="dt-sec-hdr"><h2>高频防错速查表</h2><span class="dt-sec-cnt">{rows_cnt} 项</span></div>')
        if pitfall_rows:
            parts.append('<table class="dt-table"><thead><tr><th style="width:20%">场景</th><th style="width:36%">常见错误</th><th style="width:44%">正确处理</th></tr></thead><tbody>')
            for r in pitfall_rows:
                parts.append(
                    f'<tr>'
                    f'<td><strong>{_format_prose_html(r.get("scene") or "")}</strong></td>'
                    f'<td style="color:#9F1239">{_format_prose_html(r.get("common_error") or "")}</td>'
                    f'<td>{_format_prose_html(r.get("correct_handling") or "")}</td>'
                    f'</tr>'
                )
            parts.append('</tbody></table>')
        else:
            parts.append('<table class="dt-table"><thead><tr><th style="width:14%">级别</th><th style="width:46%">核心核对要点</th><th style="width:40%">防错处理</th></tr></thead><tbody>')
            for sg in signals:
                parts.append(
                    f'<tr>'
                    f'<td><strong>{_esc(sg.get("importance") or "高频")}</strong></td>'
                    f'<td>{_format_prose_html(sg.get("point") or "")}</td>'
                    f'<td style="color:#9F1239">{_format_prose_html(_strip_redundant_label(sg.get("pitfall") or ""))}</td>'
                    f'</tr>'
                )
            parts.append('</tbody></table>')
        parts.append('</section>')

    # ── 6. Consolidated Exam Schedule, Allowed Items & Homework Tasks ──
    assigns = sn.get("assignments_and_deadlines") or []
    if assigns:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>考核与任务</h2><span class="dt-sec-cnt">{len(assigns)} 项</span></div>')
        parts.append('<table class="dt-table"><thead><tr><th style="width:22%">时间节点</th><th style="width:78%">考核范围、携带要求与课后任务</th></tr></thead><tbody>')
        for a in assigns:
            dl = _esc(a.get("deadline") or a.get("due") or "课程要求")
            tl_sub = f'<div class="dt-meta-mono">[{_esc(a["time_label"])}]</div>' if a.get("time_label") else ""
            parts.append(f'<tr><td><strong>{dl}</strong>{tl_sub}</td><td>{_format_prose_html(a.get("task") or "")}</td></tr>')
        parts.append('</tbody></table></section>')

    # ── 7. Bilingual Glossary ──
    glossary = sn.get("bilingual_glossary") or []
    if glossary:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>专业外语词汇表</h2><span class="dt-sec-cnt">{len(glossary)} 词</span></div>')
        parts.append('<table class="dt-table"><thead><tr><th style="width:28%">英 / 法术语</th><th style="width:42%">中文释义与符号</th><th style="width:30%">常见搭配</th></tr></thead><tbody>')
        for g in glossary:
            ph = f'<div style="font-size:11.5px;color:#64748B">{_esc(g["phonetic"])}</div>' if g.get("phonetic") else ""
            col = _format_prose_html(g.get("collocation") or g.get("context_sentence") or "")
            parts.append(
                f'<tr><td><strong>{_esc(g.get("term") or "")}</strong>{ph}</td>'
                f'<td>{_format_prose_html(g.get("meaning") or "")}</td>'
                f'<td style="color:#475569;font-size:13.2px">{col}</td></tr>'
            )
        parts.append('</tbody></table></section>')

    # ── 8. Concentrated Answer Key, Hints & Verification for Practice & Self-Check ──
    has_sc_cues = any(sq.get("answer_cue") for sq in self_checks)
    if practices or has_sc_cues:
        parts.append('<section class="dt-sec">')
        parts.append('<div class="dt-sec-hdr"><h2>巩固练习参考答案、提示与核验</h2><span class="dt-sec-cnt">建议独立作答后核对</span></div>')
        for idx, pe in enumerate(practices, 1):
            parts.append('<div class="dt-ans-item">')
            t_lbl = f"｜{_format_prose_html(pe['topic'])}" if pe.get("topic") else ""
            parts.append(f'<div style="font-weight:700;color:#0F172A;margin-bottom:4px">练习 {idx:02d} 参考解答{t_lbl}</div>')
            if pe.get("hint"):
                parts.append(f'<div style="color:#475569;margin-bottom:4px"><span class="dt-inline-lbl">思路提示：</span>{_format_prose_html(pe["hint"])}</div>')
            parts.append(_render_steps_html(pe.get("structured_steps") or [], []))
            if pe.get("answer_latex"):
                parts.append(_wrap_display_latex(pe["answer_latex"], subtle_bg=False))
            if pe.get("answer_text"):
                parts.append(f'<div><span class="dt-inline-lbl">答案：</span>{_format_prose_html(_strip_redundant_label(pe["answer_text"]))}</div>')
            if pe.get("verification_note"):
                parts.append(f'<div style="margin-top:4px;font-size:13.8px;color:#065F46"><span class="dt-inline-lbl-green">数值与量纲核验：</span>{_format_prose_html(pe["verification_note"])}</div>')
            parts.append('</div>')

        if has_sc_cues:
            parts.append('<div style="margin-top:12px;padding-top:10px">')
            parts.append('<div style="font-weight:700;font-size:14.5px;margin-bottom:6px;color:#0F172A">自检问题核对要点</div>')
            cue_li = "".join(
                f'<li>{_format_prose_html(sq.get("answer_cue") or "")}</li>'
                for sq in self_checks
                if sq.get("answer_cue")
            )
            parts.append(f'<ol class="dt-clean-ol" style="font-size:14px;color:#334155">{cue_li}</ol></div>')
        parts.append('</section>')

    # ── 9. End-of-Doc Classroom Blackboard Archive (Moved from top to bottom, concise 1-line captions) ──
    media_list = sess.get("media") or []
    if include_boards and media_list:
        sess_dir = (data_dir / "sessions" / sess["id"]).resolve()
        valid_imgs = []
        for m in media_list:
            fp = (sess_dir / str(m.get("file_rel_path") or "")).resolve()
            if fp.is_file():
                valid_imgs.append((fp.as_uri(), m.get("time_label") or "", m.get("caption") or ""))
        if valid_imgs:
            parts.append('<section class="dt-sec">')
            parts.append(f'<div class="dt-sec-hdr"><h2>课堂板书档案</h2><span class="dt-sec-cnt">共 {len(valid_imgs)} 张原始实拍</span></div>')
            parts.append('<div class="dt-board-grid">')
            for uri, tl, cap in valid_imgs:
                short_tl = tl[:5] if len(tl) == 8 and tl.startswith("0") else tl
                parts.append(
                    f'<div class="dt-board-item">'
                    f'<img src="{uri}" alt="{_esc(cap)}"/>'
                    f'<div class="dt-board-cap"><strong>[{_esc(short_tl)}]</strong> {_esc(cap)}</div>'
                    f'</div>'
                )
            parts.append('</div></section>')

    parts.append('</div>')
    return "\n".join(parts)


def _build_lesson_plan_body_html(plan: Dict[str, Any], include_answers: bool = True) -> str:
    subj = plan.get("subject_name") or "课程教案"
    ptype = "复习与靶向刷题教案" if plan.get("plan_type") == "review" else "预习导读教案"
    title = plan.get("title") or ptype
    ver_no = plan.get("version_no") or 1

    parts: List[str] = ['<div class="dt-sheet">']
    parts.append('<header class="dt-hero">')
    parts.append('<div class="dt-eyebrow-row">')
    parts.append(f'<span class="dt-pill">{_esc(subj)} · {_esc(ptype)}</span>')
    parts.append(f'<span class="dt-pill dt-pill-muted">V{ver_no}</span>')
    if not include_answers:
        parts.append('<span class="dt-pill" style="background:#FEF3C7;color:#92400E">空白自测题卷版</span>')
    parts.append('</div>')
    parts.append(f'<h1 class="dt-title">{_format_prose_html(title)}</h1>')
    if plan.get("scope_label"):
        parts.append(f'<div style="font-size:13px;color:#64748B">覆盖范围：{_esc(plan["scope_label"])}</div>')
    if plan.get("summary"):
        parts.append(
            f'<div class="dt-lead-question">'
            f'<span class="dt-inline-lbl">本章导读：</span>{_format_prose_html(plan["summary"])}'
            f'</div>'
        )
    parts.append('</header>')

    sections = plan.get("sections") or []
    if sections:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>核心原理与解题模型</h2><span class="dt-sec-cnt">{len(sections)} 节</span></div>')
        for idx, sec in enumerate(sections, 1):
            parts.append('<article class="dt-concept-block">')
            parts.append('<div class="dt-item-hdr"><div class="dt-meta-line">')
            parts.append(f'<span class="dt-meta-mono">模块 {idx:02d}</span>')
            if sec.get("source_ref"):
                parts.append(f'<span class="dt-meta-mono">{_esc(sec["source_ref"])}</span>')
            parts.append(f'</div><h3 class="dt-item-title">{_format_prose_html(sec.get("title") or "")}</h3></div>')
            if sec.get("core_question"):
                parts.append(f'<div class="dt-prose"><span class="dt-inline-lbl">核心问题：</span>{_format_prose_html(_strip_redundant_label(sec["core_question"]))}</div>')
            if sec.get("intuition") or sec.get("summary"):
                parts.append(f'<div class="dt-prose">{_format_prose_html(sec.get("intuition") or sec.get("summary"))}</div>')
            svg_clean = sanitize_pedagogy_svg(sec.get("svg_diagram") or "")
            if svg_clean:
                cap_html = f'<div class="dt-svg-cap">{_format_prose_html(sec.get("svg_caption") or "")}</div>' if sec.get("svg_caption") else ""
                parts.append(f'<div class="dt-svg-wrap">{svg_clean}{cap_html}</div>')
            if sec.get("formula_latex"):
                parts.append(_wrap_display_latex(sec["formula_latex"], subtle_bg=True))
            if sec.get("symbols"):
                li = "".join(f"<li>{_format_prose_html(s)}</li>" for s in sec["symbols"])
                parts.append(f'<div class="dt-sym-band"><span class="dt-inline-lbl-blue">符号说明：</span><ul class="dt-clean-ul">{li}</ul></div>')
            parts.append(_render_steps_html(sec.get("structured_steps") or [], sec.get("key_points") or []))
            if sec.get("physical_judgment"):
                parts.append(f'<div class="dt-prose"><span class="dt-inline-lbl-green">物理判断：</span>{_format_prose_html(_strip_redundant_label(sec["physical_judgment"]))}</div>')
            if sec.get("pitfall"):
                parts.append(f'<div class="dt-trap-box"><strong>易错点：</strong>{_format_prose_html(_strip_redundant_label(sec["pitfall"]))}</div>')
            parts.append('</article>')
        parts.append('</section>')

    drills = plan.get("practice_items") or []
    if drills:
        parts.append('<section class="dt-sec">')
        parts.append(f'<div class="dt-sec-hdr"><h2>靶向实战题集</h2><span class="dt-sec-cnt">{len(drills)} 题</span></div>')
        for idx, d in enumerate(drills, 1):
            parts.append('<article class="dt-example-frame">')
            parts.append('<div class="dt-item-hdr"><div class="dt-meta-line">')
            parts.append(f'<span class="dt-meta-mono">第 {idx:02d} 题</span>')
            if d.get("difficulty"):
                parts.append(f'<span class="dt-src-badge dt-src-opt">{_esc(d["difficulty"])}</span>')
            if d.get("kind"):
                parts.append(f'<span class="dt-meta-mono">{_esc(d["kind"])}</span>')
            if d.get("source_ref"):
                parts.append(f'<span class="dt-meta-mono">{_esc(d["source_ref"])}</span>')
            parts.append('</div></div>')
            parts.append(f'<div style="font-weight:600;font-size:16px;margin-bottom:8px">{_format_prose_html(d.get("question") or "")}</div>')

            svg_clean = sanitize_pedagogy_svg(d.get("svg_diagram") or "")
            if svg_clean:
                cap_html = f'<div class="dt-svg-cap">{_format_prose_html(d.get("svg_caption") or "")}</div>' if d.get("svg_caption") else ""
                parts.append(f'<div class="dt-svg-wrap">{svg_clean}{cap_html}</div>')

            parts.append(_render_given_find_html(d.get("given") or [], d.get("find") or []))

            if d.get("options"):
                opts = "".join(f"<li>{_format_prose_html(o)}</li>" for o in d["options"])
                parts.append(f'<ul class="dt-clean-ul" style="list-style:none;padding-left:4px;margin:8px 0">{opts}</ul>')

            if not include_answers:
                parts.append('<div style="height:140px;border:1px dashed #CBD5E1;border-radius:8px;margin-top:10px;padding:10px;color:#94A3B8;font-size:12px">手算作答区（最终结果请画框标出）</div>')
            parts.append('</article>')
        parts.append('</section>')

        if include_answers:
            parts.append('<section class="dt-sec">')
            parts.append('<div class="dt-sec-hdr"><h2>参考答案、提示与核验</h2><span class="dt-sec-cnt">建议独立作答后核对</span></div>')
            for idx, d in enumerate(drills, 1):
                parts.append('<div class="dt-ans-item">')
                parts.append(f'<div style="font-weight:700;color:#0F172A;margin-bottom:4px">第 {idx:02d} 题解析</div>')
                if d.get("concept_recap"):
                    parts.append(f'<div style="color:#475569;margin-bottom:4px"><span class="dt-inline-lbl">思路提示：</span>{_format_prose_html(d["concept_recap"])}</div>')
                cases_d = d.get("comparison_cases") or []
                parts.append(_render_comparison_cases_html(cases_d))
                parts.append(_render_steps_html(d.get("structured_steps") or [], d.get("solution_steps") or [], after_cases=bool(cases_d)))
                if d.get("answer_latex"):
                    parts.append(_wrap_display_latex(d["answer_latex"], subtle_bg=False))
                if d.get("answer_text"):
                    parts.append(f'<div class="dt-conclusion-frame"><span class="dt-inline-lbl">答案结论：</span>{_format_prose_html(_strip_redundant_label(d["answer_text"]))}</div>')
                if d.get("physical_check"):
                    parts.append(f'<div style="margin-top:5px;font-size:14px;color:#065F46"><span class="dt-inline-lbl-green">结果核验：</span>{_format_prose_html(_strip_redundant_label(d["physical_check"]))}</div>')
                if d.get("trap"):
                    parts.append(f'<div class="dt-trap-box"><strong>易错点：</strong>{_format_prose_html(_strip_redundant_label(d["trap"]))}</div>')
                parts.append('</div>')
            parts.append('</section>')

    checklist = plan.get("checklist") or []
    if checklist:
        parts.append('<section class="dt-sec"><div class="dt-sec-hdr"><h2>考前自检清单</h2></div>')
        c_rows = "".join(
            f'<li>☐ {_format_prose_html(c.get("text") if isinstance(c, dict) else c)}</li>'
            for c in checklist
        )
        parts.append(f'<ul class="dt-clean-ul" style="list-style:none;padding-left:2px">{c_rows}</ul></section>')

    parts.append('</div>')
    return "\n".join(parts)


def _wrap_full_html_doc(body_html: str, doc_title: str) -> str:
    katex_dir = _locate_katex_dir()
    katex_head = ""
    katex_boot = ""
    if katex_dir:
        css_uri = (katex_dir / "katex.min.css").resolve().as_uri()
        js_uri = (katex_dir / "katex.min.js").resolve().as_uri()
        ar_path = katex_dir / "auto-render.min.js"
        if not ar_path.is_file():
            ar_path = katex_dir / "contrib" / "auto-render.min.js"
        ar_uri = ar_path.resolve().as_uri() if ar_path.is_file() else ""
        katex_head = f'<link rel="stylesheet" href="{css_uri}"/>\n<script src="{js_uri}"></script>'
        if ar_uri:
            katex_head += f'\n<script src="{ar_uri}"></script>'
            katex_boot = """
            <script>
              window.__dtMathReady = false;
              window.addEventListener('DOMContentLoaded', function() {
                try {
                  renderMathInElement(document.body, {
                    delimiters: [
                      {left: '$$', right: '$$', display: true},
                      {left: '\\\\[', right: '\\\\]', display: true},
                      {left: '$', right: '$', display: false},
                      {left: '\\\\(', right: '\\\\)', display: false}
                    ],
                    throwOnError: false,
                    strict: false
                  });
                } catch (e) {}
                var imgs = Array.prototype.slice.call(document.images || []);
                var imgPromises = imgs.map(function(im) {
                  if (im.complete) return Promise.resolve();
                  return new Promise(function(res) { im.onload = res; im.onerror = res; });
                });
                Promise.all([
                  document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve(),
                  Promise.all(imgPromises)
                ]).then(function() {
                  document.querySelectorAll('.dt-math-block, .dt-math-key, td .katex-display').forEach(function(el) {
                    var cw = el.clientWidth;
                    var sw = el.scrollWidth;
                    if (cw > 0 && sw > cw + 2) {
                      var ratio = Math.max(0.70, (cw - 4) / sw);
                      el.style.fontSize = (parseFloat(getComputedStyle(el).fontSize) * ratio).toFixed(2) + 'px';
                    }
                  });
                  requestAnimationFrame(function() {
                    requestAnimationFrame(function() {
                      window.__dtMathReady = true;
                    });
                  });
                });
              });
            </script>
            """

    return (
        f"<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'/>"
        f"<title>{_esc(doc_title)}</title>"
        f"{katex_head}<style>{_editorial_css()}</style>{katex_boot}"
        f"</head><body>{body_html}</body></html>"
    )


def _compute_page_content_bottom(pg: Any) -> float:
    """Return the lowest y1 coordinate (top-down pt) of visible text, images, or non-canvas drawings."""
    max_y = 0.0
    page_h = float(pg.rect.height)
    for blk in pg.get_text("blocks"):
        if len(blk) >= 4 and str(blk[4] or "").strip():
            max_y = max(max_y, float(blk[3]))
    for img_info in pg.get_image_info():
        bb = img_info.get("bbox")
        if bb and len(bb) == 4:
            max_y = max(max_y, float(bb[3]))
    for drw in pg.get_drawings():
        rc = drw.get("rect")
        if rc is not None and float(rc.height) < page_h * 0.95:
            max_y = max(max_y, float(rc.y1))
    return max_y


def _stitch_doc_to_single_long_page(src_doc: Any, target_doc: Any, bottom_pad_pt: float = 34.0) -> None:
    """Ensure `src_doc` is inserted into `target_doc` as ONE self-contained continuous vector page (`<= 14,100 pt`) with top-preserved bottom trim."""
    import fitz

    if len(src_doc) == 0:
        return

    w_pt = float(src_doc[0].rect.width)
    sum_h_pt = sum(float(pg.rect.height) for pg in src_doc)
    scale_f = min(1.0, 14000.0 / max(sum_h_pt, 1.0))
    out_w = round(w_pt * scale_f, 2)
    out_h = round(sum_h_pt * scale_f, 2)

    tmp_doc = fitz.open()
    try:
        long_pg = tmp_doc.new_page(width=out_w, height=out_h)
        y_cur = 0.0
        for sp_idx in range(len(src_doc)):
            ph = float(src_doc[sp_idx].rect.height) * scale_f
            long_pg.show_pdf_page(fitz.Rect(0, y_cur, out_w, y_cur + ph), src_doc, sp_idx)
            y_cur += ph

        max_y = _compute_page_content_bottom(long_pg)
        final_h = out_h
        if 200.0 < max_y < out_h - bottom_pad_pt - 8.0:
            final_h = round(max_y + bottom_pad_pt, 1)

        if final_h < out_h - 1.0:
            clean_doc = fitz.open()
            try:
                clean_pg = clean_doc.new_page(width=out_w, height=final_h)
                clip_rc = fitz.Rect(0, 0, out_w, final_h)
                clean_pg.show_pdf_page(clip_rc, tmp_doc, 0, clip=clip_rc)
                baked_bytes = clean_doc.tobytes(garbage=2, deflate=True)
            finally:
                clean_doc.close()
        else:
            baked_bytes = tmp_doc.tobytes(garbage=2, deflate=True)
    finally:
        tmp_doc.close()

    baked_doc = fitz.open(stream=baked_bytes, filetype="pdf")
    try:
        target_doc.insert_pdf(baked_doc)
    finally:
        baked_doc.close()


def _render_html_list_to_long_pdf(
    chapters: List[Tuple[str, str]],
    out_pdf_path: Path,
) -> Dict[str, Any]:
    """
    Render each `(bookmark_title, full_html_doc)` chapter as ONE seamless continuous vector PDF page:
      - Uses Playwright + Chromium adaptive print scaling (`scale <= 1.0` when `scrollHeight > 15,800px`)
        so CSS layout width remains fixed at `820px` while output is a native 1-page vector PDF within
        ISO 32000-1's `14,400pt` coordinate limit.
      - Includes lossless `PyMuPDF` (`fitz`) single-page vector stitching as a secondary safeguard.
    """
    import fitz

    browser_bin = _locate_browser_executable()
    out_pdf_path.parent.mkdir(parents=True, exist_ok=True)
    merged_doc = fitz.open()
    toc_entries: List[List[Any]] = []

    with tempfile.TemporaryDirectory(prefix="dt_longpdf_", ignore_cleanup_errors=True) as tmpdir:
        used_playwright = False
        try:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                launch_kwargs: Dict[str, Any] = {"headless": True}
                if browser_bin:
                    launch_kwargs["executable_path"] = browser_bin
                browser = p.chromium.launch(**launch_kwargs)
                try:
                    page = browser.new_page(viewport={"width": CANVAS_WIDTH_PX, "height": 1000})
                    for idx, (bm_title, html_str) in enumerate(chapters):
                        html_file = Path(tmpdir) / f"ch_{idx:03d}.html"
                        html_file.write_text(html_str, encoding="utf-8")
                        page.goto(html_file.resolve().as_uri(), wait_until="load", timeout=45000)
                        try:
                            page.wait_for_function("window.__dtMathReady === true", timeout=8000)
                        except Exception:
                            pass
                        total_h = int(
                            page.evaluate(
                                "Math.ceil(Math.max(document.body.scrollHeight, document.documentElement.scrollHeight))"
                            )
                        ) + 20

                        start_page_no = len(merged_doc) + 1
                        scale_val = 1.0
                        if total_h > TARGET_MAX_PAGE_CSS_PX - 100:
                            scale_val = max(0.25, round(((TARGET_MAX_PAGE_CSS_PX - 120) / float(total_h)), 4))

                        pdf_w_px = round(CANVAS_WIDTH_PX * scale_val, 2)
                        pdf_h_px = max(int(math.ceil(total_h * scale_val)) + 80, 600)
                        raw_pdf = page.pdf(
                            width=f"{pdf_w_px}px",
                            height=f"{pdf_h_px}px",
                            scale=scale_val,
                            print_background=True,
                            margin={"top": "0px", "bottom": "0px", "left": "0px", "right": "0px"},
                        )
                        sub_doc = fitz.open(stream=raw_pdf, filetype="pdf")
                        try:
                            _stitch_doc_to_single_long_page(sub_doc, merged_doc)
                        finally:
                            sub_doc.close()

                        toc_entries.append([1, bm_title, start_page_no])
                    used_playwright = True
                finally:
                    browser.close()
        except Exception:
            used_playwright = False
            merged_doc.close()
            merged_doc = fitz.open()
            toc_entries.clear()

        if not used_playwright:
            if not browser_bin:
                raise ValueError("未检测到本地 Edge / Chrome / Chromium 浏览器，无法渲染矢量长 PDF")
            for idx, (bm_title, html_str) in enumerate(chapters):
                html_file = Path(tmpdir) / f"ch_{idx:03d}.html"
                part_pdf = Path(tmpdir) / f"ch_{idx:03d}_raw.pdf"
                html_file.write_text(html_str, encoding="utf-8")
                cmd = [
                    browser_bin,
                    "--headless=new",
                    "--disable-gpu",
                    "--no-pdf-header-footer",
                    f"--print-to-pdf={part_pdf}",
                    html_file.resolve().as_uri(),
                ]
                subprocess.run(cmd, capture_output=True, timeout=45, check=False)
                if not part_pdf.is_file():
                    raise ValueError("浏览器 CLI 导出 PDF 失败")
                src_doc = fitz.open(str(part_pdf))
                try:
                    start_page_no = len(merged_doc) + 1
                    _stitch_doc_to_single_long_page(src_doc, merged_doc)
                    toc_entries.append([1, bm_title, start_page_no])
                finally:
                    src_doc.close()

        if len(toc_entries) > 1:
            merged_doc.set_toc(toc_entries)
        page_count = len(merged_doc)
        first_rect = merged_doc[0].rect if page_count > 0 else fitz.Rect(0, 0, 615, 900)
        merged_doc.save(str(out_pdf_path), garbage=3, deflate=True)
        merged_doc.close()

    return {
        "path": str(out_pdf_path),
        "filename": out_pdf_path.name,
        "page_count": page_count,
        "width_pt": round(float(first_rect.width), 1),
        "height_pt": round(float(first_rect.height), 1),
        "size_bytes": int(out_pdf_path.stat().st_size),
    }


def export_session_study_long_pdf(
    db: Database,
    data_dir: Path,
    session_id: str,
    include_boards: bool = True,
) -> Dict[str, Any]:
    sess = db.get_session_detail(session_id)
    if not sess or not sess.get("study_notes"):
        raise ValueError("该批次尚未生成课程讲义")
    sn = sess["study_notes"]
    subj = (sess.get("subject_name") or sn.get("subject_name") or "课程").strip()
    title = (sn.get("lecture_title") or sess.get("title") or session_id).strip()
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{subj}_{title}")[:56]
    out_path = data_dir / "exports" / f"{sess['record_date']}_讲义长PDF_{slug}.pdf"

    body_html = _build_lecture_body_html(sess, data_dir=data_dir, include_boards=include_boards)
    full_html = _wrap_full_html_doc(body_html, doc_title=f"{subj} · {title}")
    return _render_html_list_to_long_pdf([(title, full_html)], out_path)


def export_lesson_plan_long_pdf(
    db: Database,
    data_dir: Path,
    plan_id: str,
    include_answers: bool = True,
) -> Dict[str, Any]:
    plans = db.list_lesson_plans()
    picked = next((p for p in plans if p["id"] == plan_id), None)
    if not picked:
        raise ValueError(f"找不到教案: {plan_id}")
    subj = picked["subject_name"]
    suffix = "含详解" if include_answers else "空白题卷"
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{subj}_{picked['title']}_{suffix}")[:60]
    out_path = data_dir / "exports" / f"教案长PDF_{slug}.pdf"

    body_html = _build_lesson_plan_body_html(picked, include_answers=include_answers)
    full_html = _wrap_full_html_doc(body_html, doc_title=f"{subj} · {picked['title']}")
    return _render_html_list_to_long_pdf([(picked["title"], full_html)], out_path)


def export_subject_compiled_long_pdf(
    db: Database,
    data_dir: Path,
    subject_name: str,
    include_boards: bool = True,
) -> Dict[str, Any]:
    subj = (subject_name or "").strip()
    hub = build_study_hub_overview(db, subject_filter=subj)
    lectures = list(reversed(hub.get("lectures") or []))
    if not lectures:
        raise ValueError(f"科目《{subj or '全部'}》暂无已生成的课堂讲义")

    chapters: List[Tuple[str, str]] = []
    for idx, lec in enumerate(lectures, 1):
        det = db.get_session_detail(lec["id"])
        if not det or not det.get("study_notes"):
            continue
        b_html = _build_lecture_body_html(det, data_dir=data_dir, include_boards=include_boards)
        bm = f"第{idx}讲 · {lec.get('lecture_title') or lec.get('title') or lec['id']}"
        chapters.append((bm, _wrap_full_html_doc(b_html, doc_title=bm)))

    for pl in (hub.get("lesson_plans") or []):
        b_html = _build_lesson_plan_body_html(pl, include_answers=True)
        ptag = "复习刷题" if pl.get("plan_type") == "review" else "预习导读"
        bm = f"[{ptag}] {pl.get('title') or pl['id']}"
        chapters.append((bm, _wrap_full_html_doc(b_html, doc_title=bm)))

    if not chapters:
        raise ValueError("未找到可导出的讲义内容")

    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", f"{subj or '全科'}_全套讲义合集")[:56]
    out_path = data_dir / "exports" / f"全套长PDF_{slug}.pdf"
    return _render_html_list_to_long_pdf(chapters, out_path)
