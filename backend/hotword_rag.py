# -*- coding: utf-8 -*-
"""
hotword_rag.py —— Inspired by HaujetZhao/CapsWriter-Offline (asr-hotword)

Client-side phonetic/pinyin fuzzy hotword & homophone replacement:
  - Converts target hotwords and sliding Chinese text spans into Southern-accent-tolerant
    normalized pinyin (zh->z, ch->c, sh->s, ing->in, eng->en, ang->an, l->n on initials).
  - Supports CapsWriter rule syntax:
      标准词 | 同音别名1 | 别名2 ~~~ 邻近防误伤黑名单1 | 黑名单2
  - Example:
      存图导航                   (auto-fixes 纯图导航 / 村图导航 / 寸图导航)
      阻值 ~~~ 架构 | 学生 | 团委  (fixes 组织->阻值 except near 架构/学生/团委)
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Tuple

try:
    from pypinyin import Style, lazy_pinyin
except ImportError:
    lazy_pinyin = None  # type: ignore

CJK_CHAR_RE = re.compile(r"[\u4e00-\u9fff]")


def normalize_fuzzy_syllable(syl: str) -> str:
    """Normalize Mandarin syllable for common flat/retroflex & front/back nasal confusions."""
    s = syl.lower().strip()
    if not s:
        return s
    # Flat/retroflex initial merge: zh->z, ch->c, sh->s
    if s.startswith("zh"):
        s = "z" + s[2:]
    elif s.startswith("ch"):
        s = "c" + s[2:]
    elif s.startswith("sh"):
        s = "s" + s[2:]
    elif s.startswith("l"):
        s = "n" + s[1:]

    # Front/back nasal final merge: ing->in, eng->en, ang->an
    if s.endswith("ing"):
        s = s[:-3] + "in"
    elif s.endswith("eng"):
        s = s[:-3] + "en"
    elif s.endswith("ang"):
        s = s[:-3] + "an"
    return s


def text_to_fuzzy_pinyin(text: str) -> List[str]:
    if not lazy_pinyin:
        return list(text.lower())
    raw = lazy_pinyin(text, style=Style.NORMAL, errors="default")
    out: List[str] = []
    for tok in raw:
        # lazy_pinyin groups non-CJK characters into one string; split if needed
        if CJK_CHAR_RE.match(tok):
            out.append(tok)
        elif tok.isalpha():
            out.append(normalize_fuzzy_syllable(tok))
        else:
            for ch in tok:
                out.append(ch.lower())
    return out


def parse_hotword_rule_line(line: str) -> Dict[str, Any] | None:
    """Parse 'Canonical | Alias1 | Alias2 ~~~ Block1 | Block2'."""
    raw = line.strip()
    if not raw or raw.startswith("#"):
        return None
    block_part = ""
    if "~~~" in raw:
        main_part, block_part = raw.split("~~~", 1)
    else:
        main_part = raw

    variants = [v.strip() for v in main_part.split("|") if v.strip()]
    if not variants:
        return None
    canonical = variants[0]
    block_words = [b.strip() for b in block_part.split("|") if b.strip()]
    return {
        "canonical": canonical,
        "triggers": variants,
        "blocklist": block_words,
    }


def build_compiled_rules(rule_lines: List[str]) -> List[Dict[str, Any]]:
    compiled: List[Dict[str, Any]] = []
    for ln in rule_lines:
        parsed = parse_hotword_rule_line(ln)
        if not parsed:
            continue
        canonical = parsed["canonical"]
        blocklist = parsed["blocklist"]
        for trig in parsed["triggers"]:
            # Only run phonetic fuzzy matching on >=2 CJK character terms to avoid single-char false positives
            cjk_count = len(CJK_CHAR_RE.findall(trig))
            if cjk_count >= 2 and len(trig) == cjk_count:
                py_seq = [normalize_fuzzy_syllable(x) for x in lazy_pinyin(trig, style=Style.NORMAL)] if lazy_pinyin else []
                if len(py_seq) == len(trig):
                    compiled.append({
                        "mode": "cjk_phonetic",
                        "canonical": canonical,
                        "length": len(trig),
                        "py_tuple": tuple(py_seq),
                        "blocklist": blocklist,
                    })
            elif len(trig) >= 2:
                compiled.append({
                    "mode": "literal_ci",
                    "canonical": canonical,
                    "pattern": re.compile(re.escape(trig), re.IGNORECASE),
                    "blocklist": blocklist,
                })
    # Match longer phrases first so '存图导航脚本' wins over '存图'
    compiled.sort(key=lambda r: r.get("length", 0), reverse=True)
    return compiled


def apply_fuzzy_hotwords(text: str, rule_lines: List[str]) -> str:
    """Apply CapsWriter-style phonetic + alias hotword replacements safely to an utterance."""
    if not text or not rule_lines:
        return text

    compiled = build_compiled_rules(rule_lines)
    if not compiled:
        return text

    out = text
    # 1. Case-insensitive literal alias rules (e.g. 'grpc | g r p c')
    for r in compiled:
        if r["mode"] == "literal_ci":
            if any(bw in out for bw in r["blocklist"]):
                continue
            out = r["pattern"].sub(r["canonical"], out)

    if not lazy_pinyin:
        return out

    # 2. Phonetic CJK sliding-window exact-fuzzy match on contiguous CJK runs
    cjk_rules_by_len: Dict[int, Dict[Tuple[str, ...], Tuple[str, List[str]]]] = {}
    for r in compiled:
        if r["mode"] == "cjk_phonetic":
            ln = r["length"]
            cjk_rules_by_len.setdefault(ln, {})[r["py_tuple"]] = (r["canonical"], r["blocklist"])

    if not cjk_rules_by_len:
        return out

    lengths = sorted(cjk_rules_by_len.keys(), reverse=True)

    def _replace_cjk_span(match: re.Match[str]) -> str:
        span = match.group(0)
        n = len(span)
        if n < min(lengths):
            return span
        py_list = [normalize_fuzzy_syllable(x) for x in lazy_pinyin(span, style=Style.NORMAL)]
        if len(py_list) != n:
            return span

        chars = list(span)
        i = 0
        res_buf: List[str] = []
        while i < n:
            replaced = False
            for ln in lengths:
                if i + ln > n:
                    continue
                key = tuple(py_list[i: i + ln])
                hit = cjk_rules_by_len[ln].get(key)
                if hit:
                    canonical, blocklist = hit
                    ctx_lo = max(0, match.start() + i - 6)
                    ctx_hi = min(len(out), match.start() + i + ln + 6)
                    local_ctx = out[ctx_lo:ctx_hi]
                    if not any(bw in local_ctx for bw in blocklist):
                        res_buf.append(canonical)
                        i += ln
                        replaced = True
                        break
            if not replaced:
                res_buf.append(chars[i])
                i += 1
        return "".join(res_buf)

    return re.sub(r"[\u4e00-\u9fff]{2,}", _replace_cjk_span, out)
