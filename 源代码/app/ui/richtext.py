"""题目文本富文本渲染：把关键公式/算式用代码块样式的矩形框标出来。"""

from __future__ import annotations

import html
import re

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QWidget

# 公式候选片段：只包含数学相关字符（字母、数字、希腊字母、上下标、运算符及括号）
_FORMULA_RUN_RE = re.compile(
    r"[A-Za-z0-9\u0370-\u03ff\u2070-\u209f\u00b2\u00b3\u00b9\u00b0"
    r"\u2032\u2033'\"+\-\u2212\u00d7\u00f7=\u2260\u2248\u2264\u2265<>\u00b1"
    r"\u00b7\u2211\u220f\u221a\u2202\u2206\u221e\u2192\u2190\u2194%\^_/\\().\[\]{}| ]+"
)
_STRONG_SYMBOLS = set("=≠≈≤≥<>±×÷∑∏∫√^→←↔∞")
_SUPER_SUB = set("⁰¹²³⁴⁵⁶⁷⁸⁹₀₁₂₃₄₅₆₇₈₉ⁱⁿ")
_GREEK_RANGE = ("\u0370", "\u03ff")


def _is_greek(ch: str) -> bool:
    return _GREEK_RANGE[0] <= ch <= _GREEK_RANGE[1]


def _strip_edges(text: str) -> str:
    stripped = text.strip()
    while stripped and stripped[0] in ".,;:、":
        stripped = stripped[1:].lstrip()
    while stripped and stripped[-1] in ".,;:":
        stripped = stripped[:-1].rstrip()
    return stripped


def _looks_like_formula(text: str) -> bool:
    if len(text) < 2 or len(text) > 60:
        return False
    has_letter = any(ch.isalpha() for ch in text)
    if not has_letter:
        return False
    if any(ch in _STRONG_SYMBOLS for ch in text):
        return True
    if any(ch in _SUPER_SUB for ch in text):
        return True
    has_greek = any(_is_greek(ch) for ch in text)
    if has_greek and any(op in text for op in "/_+-"):
        return True
    if "/" in text or "_" in text:
        parts = [p for p in re.split(r"[/_]", text) if p]
        if (
            parts
            and len(text) <= 24
            and all(re.fullmatch(r"[A-Za-z]{1,2}\d*|\d+(?:\.\d+)?", part) for part in parts)
        ):
            return True
    return False


def find_formulas(text: str) -> list[tuple[int, int]]:
    """返回文本中公式片段的位置列表 [(start, end), ...]。"""
    spans: list[tuple[int, int]] = []
    for match in _FORMULA_RUN_RE.finditer(text or ""):
        candidate = _strip_edges(match.group(0))
        if not candidate:
            continue
        candidate_start = text.find(candidate, match.start(), match.end())
        if candidate_start < 0:
            continue
        if _looks_like_formula(candidate):
            spans.append((candidate_start, candidate_start + len(candidate)))
    return spans


def _escape(text: str) -> str:
    return html.escape(text, quote=False).replace("\n", "<br>")


def to_rich_text(text: str) -> str:
    """把普通文本转成富文本；公式片段包进等宽、浅灰底的代码块样式框。"""
    text = str(text or "")
    spans = find_formulas(text)
    if not spans:
        return _escape(text)
    parts: list[str] = []
    last = 0
    for start, end in spans:
        if start < last:
            continue
        parts.append(_escape(text[last:start]))
        formula = _escape(text[start:end])
        parts.append(
            '<span style="background-color:#E8EBEF; color:#111827; '
            "font-family:Consolas,'Courier New',monospace;\">&nbsp;"
            + formula
            + "&nbsp;</span>"
        )
        last = end
    parts.append(_escape(text[last:]))
    return "".join(parts)


def rich_label(text: str, object_name: str = "EssenceText", parent: QWidget | None = None) -> QLabel:
    """支持公式代码框、可选中复制、自动换行的文本标签。"""
    lbl = QLabel(parent)
    lbl.setObjectName(object_name)
    lbl.setWordWrap(True)
    lbl.setTextFormat(Qt.RichText)
    lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    lbl.setText(to_rich_text(text))
    return lbl
