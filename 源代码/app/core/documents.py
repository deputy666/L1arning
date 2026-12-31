"""知识点文档解析与切分。

PDF 采用基于坐标的重建：合并脱离基线的字母、识别上下标、把分式还原为线性公式；
DOCX 解析 OMML 公式与上下标 run，避免公式符号丢失。
"""

from __future__ import annotations

import re
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from .mathtext import (
    fraction_text,
    normalize_math_alphanumerics,
    normalize_math_text,
    to_subscript,
    to_superscript,
)
from .models import Chunk, Document
from .purify import purify_text

SUPPORTED_SUFFIXES = (".txt", ".md", ".markdown", ".docx", ".pdf")

_W_M = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_M_M = "http://schemas.openxmlformats.org/officeDocument/2006/math"
_W_NS = "{%s}" % _W_M
_M_NS = "{%s}" % _M_M
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_MATH_CHARS_RE = re.compile(r"[A-Za-z0-9\u0370-\u03ff\u0300-\u036f\u2070-\u209f\u00b2\u00b3\u00b9\u00b0\u2032\u2033′″+\-−×÷·/=<>≤≥≠≈±∞∑∏∫√∂∆^_(),.\[\]{}|∈∉⊂⊆⊇⊃∪∩⋃⋂∅∁∖→←↔ ]")
_CJK_PUNCT = "，。；：、！？（）【】《》“”‘’「」『』…—"


class DocumentError(Exception):
    """文档导入失败，message 面向用户。"""


def _decode_bytes(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _read_txt(path: Path) -> str:
    return _decode_bytes(path.read_bytes())


# ======================================================================
# DOCX：解析段落、表格、上下标 run 与 OMML 公式
# ======================================================================


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _attr(elem, name: str) -> str:
    if elem is None:
        return ""
    for key, value in elem.attrib.items():
        if _local(key) == name:
            return value or ""
    return ""


def _child(elem, name: str):
    if elem is None:
        return None
    for child in elem:
        if _local(child.tag) == name:
            return child
    return None


def _children(elem, name: str) -> list:
    if elem is None:
        return []
    return [child for child in elem if _local(child.tag) == name]


def _run_text(run) -> str:
    parts: list[str] = []
    for child in run:
        tag = _local(child.tag)
        if tag == "t":
            parts.append(child.text or "")
        elif tag == "tab":
            parts.append(" ")
        elif tag in ("br", "cr"):
            parts.append("\n")
        elif tag == "noBreakHyphen":
            parts.append("-")
    return "".join(parts)


def _run_vert_align(run) -> str:
    rpr = _child(run, "rPr")
    if rpr is None:
        return ""
    vert = _child(rpr, "vertAlign")
    if vert is None:
        return ""
    return _attr(vert, "val").lower()


def _omml_to_text(node) -> str:
    """把 Word OMML 数学公式转为线性纯文本公式。"""
    if node is None:
        return ""
    tag = _local(node.tag)
    if tag == "t":
        return node.text or ""
    if tag.endswith("Pr") or tag in ("ctrlPr", "rPr", "bookmarkStart", "bookmarkEnd"):
        return ""
    if tag == "r":
        return "".join(_omml_to_text(child) for child in node if _local(child.tag) in ("t", "rPr") and _local(child.tag) == "t")
    if tag in ("oMath", "oMathPara", "e", "num", "den", "sub", "sup", "deg", "fName", "lim", "box", "borderBox", "phant", "groupChr"):
        return "".join(_omml_to_text(child) for child in node)

    if tag == "bar":
        body = _omml_to_text(_child(node, "e")).strip()
        if not body:
            return ""
        bar_pr = _child(node, "barPr")
        pos = _attr(_child(bar_pr, "pos"), "val") if bar_pr is not None else ""
        mark = "\u0332" if pos == "bot" else "\u0305"
        return body + mark if len(body) == 1 else f"({body}){mark}"
    if tag == "acc":
        body = _omml_to_text(_child(node, "e")).strip()
        acc_pr = _child(node, "accPr")
        chr_val = _attr(_child(acc_pr, "chr"), "val") if acc_pr is not None else ""
        accent_map = {"^": "\u0302", "ˆ": "\u0302", "̂": "\u0302", "~": "\u0303", "˜": "\u0303", "̃": "\u0303",
                      "¯": "\u0305", "‾": "\u0305", "̅": "\u0305", "→": "\u20d7", "⃗": "\u20d7", "˙": "\u0307", "̈": "\u0308"}
        mark = accent_map.get(chr_val, chr_val if chr_val and "\u0300" <= chr_val <= "\u036f" or chr_val == "\u20d7" else "")
        if not body:
            return ""
        if not mark:
            return body
        return body + mark if len(body) == 1 else f"({body}){mark}"
    if tag == "f":
        num = _omml_to_text(_child(node, "num"))
        den = _omml_to_text(_child(node, "den"))
        if num or den:
            return fraction_text(num, den)
        return ""
    if tag == "sSup":
        base = _omml_to_text(_child(node, "e"))
        sup = _omml_to_text(_child(node, "sup"))
        return base + (to_superscript(sup) if sup else "")
    if tag == "sSub":
        base = _omml_to_text(_child(node, "e"))
        sub = _omml_to_text(_child(node, "sub"))
        return base + (to_subscript(sub) if sub else "")
    if tag == "sSubSup":
        base = _omml_to_text(_child(node, "e"))
        sub = _omml_to_text(_child(node, "sub"))
        sup = _omml_to_text(_child(node, "sup"))
        return base + (to_subscript(sub) if sub else "") + (to_superscript(sup) if sup else "")
    if tag == "sPre":
        base = _omml_to_text(_child(node, "e"))
        sub = _omml_to_text(_child(node, "sub"))
        sup = _omml_to_text(_child(node, "sup"))
        return (to_subscript(sub) if sub else "") + (to_superscript(sup) if sup else "") + base
    if tag == "rad":
        body = _omml_to_text(_child(node, "e"))
        deg_node = _child(node, "deg")
        deg = _omml_to_text(deg_node).strip() if deg_node is not None else ""
        if deg in ("", "2"):
            return f"√({body})"
        return f"{to_superscript(deg)}√({body})"
    if tag == "d":
        dpr = _child(node, "dPr")
        beg = _attr(_child(dpr, "begChr"), "val") if dpr is not None else ""
        end = _attr(_child(dpr, "endChr"), "val") if dpr is not None else ""
        beg = beg if beg else "("
        end = end if end else ")"
        parts = [_omml_to_text(e) for e in _children(node, "e")]
        return f"{beg}{', '.join(p for p in parts if p)}{end}"
    if tag == "nary":
        npr = _child(node, "naryPr")
        chr_val = ""
        if npr is not None:
            chr_val = _attr(_child(npr, "chr"), "val")
        op = chr_val or "∫"
        sub = _omml_to_text(_child(node, "sub"))
        sup = _omml_to_text(_child(node, "sup"))
        body = _omml_to_text(_child(node, "e"))
        prefix = op + (to_subscript(sub) if sub else "") + (to_superscript(sup) if sup else "")
        return f"{prefix} {body}".strip() if body else prefix
    if tag == "func":
        name = _omml_to_text(_child(node, "fName"))
        body = _omml_to_text(_child(node, "e"))
        return f"{name} {body}".strip() if name and body else (name or body)
    if tag in ("limLow", "limUpp"):
        base = _omml_to_text(_child(node, "e"))
        lim = _omml_to_text(_child(node, "lim"))
        return base + (to_subscript(lim) if tag == "limLow" else to_superscript(lim))
    if tag == "eqArr":
        rows = [_omml_to_text(e) for e in _children(node, "e")]
        return "；".join(r for r in rows if r)
    if tag == "m":
        rows = []
        for mr in _children(node, "mr"):
            cells = [_omml_to_text(e) for e in _children(mr, "e")]
            rows.append(" ".join(c for c in cells if c))
        return "；".join(r for r in rows if r)
    if tag in ("fPr", "naryPr", "radPr", "dPr", "sSupPr", "sSubPr", "funcPr", "limLowPr", "limUppPr", "mPr", "eqArrPr", "boxPr", "accPr", "barPr", "groupChrPr", "borderBoxPr", "sPrePr"):
        return ""
    # 未知节点：递归拼接子节点
    return "".join(_omml_to_text(child) for child in node)


def _paragraph_text(para) -> str:
    parts: list[str] = []

    def walk(node) -> None:
        for child in node:
            tag = _local(child.tag)
            if tag in ("pPr", "bookmarkStart", "bookmarkEnd", "proofErr", "commentRangeStart", "commentRangeEnd", "sectPr"):
                continue
            if tag == "r":
                text = _run_text(child)
                if not text:
                    continue
                vert = _run_vert_align(child)
                if vert == "superscript" and text.strip():
                    parts.append(to_superscript(text.strip()))
                elif vert == "subscript" and text.strip():
                    parts.append(to_subscript(text.strip()))
                else:
                    parts.append(text)
            elif tag in ("oMath", "oMathPara"):
                parts.append(_omml_to_text(child))
            elif tag in ("hyperlink", "ins", "smartTag", "sdt", "sdtContent", "fldSimple", "moveTo"):
                walk(child)

    walk(para)
    return "".join(parts).strip()


def _collect_paragraphs(elem):
    for child in elem:
        tag = _local(child.tag)
        if tag == "p":
            yield child
        elif tag in ("tbl", "tr", "tc", "sdt", "sdtContent"):
            yield from _collect_paragraphs(child)


def _read_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            xml_bytes = zf.read("word/document.xml")
    except (zipfile.BadZipFile, KeyError) as exc:
        raise DocumentError("docx 文件损坏或不是有效的 Word 文档") from exc
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise DocumentError(f"docx 文档 XML 解析失败：{exc}") from exc
    body = _child(root, "body")
    paragraphs: list[str] = []
    for para in _collect_paragraphs(body if body is not None else root):
        line = _paragraph_text(para)
        if line:
            paragraphs.append(line)
    return "\n".join(paragraphs)


# ======================================================================
# PDF：按坐标重建文本行，处理上下标、分式与脱离基线的字母
# ======================================================================


@dataclass
class _PdfSegment:
    text: str
    x0: float
    x1: float
    size: float


@dataclass
class _PdfLine:
    segments: list[_PdfSegment] = field(default_factory=list)
    x0: float = 0.0
    y0: float = 0.0
    x1: float = 0.0
    y1: float = 0.0

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    def add_segment(self, seg: _PdfSegment) -> None:
        if not self.segments:
            self.x0, self.y0, self.x1, self.y1 = seg.x0, seg.y0, seg.x1, seg.y1
        else:
            self.x0 = min(self.x0, seg.x0)
            self.y0 = min(self.y0, seg.y0)
            self.x1 = max(self.x1, seg.x1)
            self.y1 = max(self.y1, seg.y1)
        self.segments.append(seg)


@dataclass
class _PdfSpan:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    size: float
    baseline: float
    flags: int
    block: int
    chars: list = field(default_factory=list)  # [[char_text, (x0, y0, x1, y1)], ...]
    font: str = ""

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2


def _rebuild_span_text(span: _PdfSpan) -> None:
    span.text = "".join(ch[0] for ch in span.chars) if span.chars else ""


def _is_cjk(ch: str) -> bool:
    return bool(ch) and "\u4e00" <= ch <= "\u9fff"


def _should_space(prev: str, cur: str, gap: float, size: float) -> bool:
    if not prev or not cur:
        return False
    if prev in _CJK_PUNCT or cur in _CJK_PUNCT:
        return False
    prev_ascii_alnum = prev.isascii() and prev.isalnum()
    cur_ascii_alnum = cur.isascii() and cur.isalnum()
    if prev_ascii_alnum and cur_ascii_alnum:
        return gap >= max(1.0, 0.22 * size)
    if (prev_ascii_alnum and _is_cjk(cur)) or (_is_cjk(prev) and cur_ascii_alnum):
        return True
    if prev_ascii_alnum and cur in "([{":
        return gap >= max(1.2, 0.25 * size)
    if prev in ")]}" and cur_ascii_alnum:
        return gap >= max(1.0, 0.22 * size)
    return False


def _segments_to_text(segments: list[_PdfSegment]) -> str:
    ordered = sorted(segments, key=lambda s: s.x0)
    out = ""
    prev_seg: _PdfSegment | None = None
    for seg in ordered:
        text = seg.text
        if not text:
            continue
        if not out:
            out = text
            prev_seg = seg
            continue
        gap = seg.x0 - prev_seg.x1 if prev_seg is not None else 0.0
        if gap < 0:
            gap = 0.0
        if _should_space(out[-1], text[0], gap, min(seg.size, prev_seg.size if prev_seg else seg.size) or 10):
            out += " "
        out += text
        prev_seg = seg
    return out.strip()


def _weighted_median(values: list[tuple[float, float]]) -> float:
    """values: (value, weight)。"""
    if not values:
        return 0.0
    ordered = sorted(values, key=lambda item: item[0])
    total = sum(max(1.0, weight) for _value, weight in ordered)
    acc = 0.0
    for value, weight in ordered:
        acc += max(1.0, weight)
        if acc >= total / 2:
            return value
    return ordered[-1][0]


def _line_main_metrics(line: _PdfLine) -> tuple[float, float]:
    """返回 (主体字号, 主体基线)。"""
    spans = getattr(line, "_raw_spans", [])
    if not spans:
        sizes = [(seg.size, len(seg.text)) for seg in line.segments if seg.text]
        size = _weighted_median(sizes) if sizes else 10.0
        return size, (line.y0 + line.y1) / 2
    sizes = [(s.size, len(s.text.strip()) or 1) for s in spans]
    main_size = _weighted_median(sizes)
    baselines = [(s.baseline, len(s.text.strip()) or 1) for s in spans if s.size >= 0.82 * main_size]
    main_baseline = _weighted_median(baselines) if baselines else _weighted_median([(s.baseline, 1) for s in spans])
    return main_size, main_baseline


_CMEX_CHAR_MAP = {
    "P": "∑", "Q": "∏", "R": "∫", "S": "⋃", "T": "⋂",
    "U": "⨄", "V": "⋀", "W": "⋁", "X": "∑", "Y": "∏", "Z": "∫",
    "p": "√", "q": "√", "r": "√",
}

# CMEX10 中的大定界符与分段函数花括号片段：直接丢弃会丢括号，原样保留会变成控制/私用区乱码。
_CMEX_DELIM_MAP = {
    "\x00": "(", "\x01": ")", "\x02": "[", "\x03": "]",
    "\x04": "{", "\x05": "}", "\x10": "(", "\x11": ")", "\x12": "(", "\x13": ")",
    "\x0c": "", "\x0d": "", "\x0e": "", "\x0f": "",  # 大括号/大括号的纵向延伸段
    "\uf8f1": "⎧", "\uf8f2": "⎨", "\uf8f3": "⎩", "\uf8f4": "⎪",
}
_BRACE_GLYPHS = set("⎧⎨⎩⎪")


def _map_pdf_glyph(font: str, char: str) -> str:
    """修正 PDF 字体的错误映射：CMEX 运算符/大定界符，以及数学斜体字母。"""
    if char and len(char) == 1:
        if "CMEX" in (font or "").upper():
            if char in _CMEX_DELIM_MAP:
                return _CMEX_DELIM_MAP[char]
            return _CMEX_CHAR_MAP.get(char, char)
        if 0x1D400 <= ord(char) <= 0x1D7FF:
            return normalize_math_alphanumerics(char)
    return char


def _collect_page_spans(page) -> list[_PdfSpan]:
    # rawdict 带逐字符 bbox，便于把上划线等附加符号准确附到对应字母
    try:
        data = page.get_text("rawdict")
    except Exception:  # noqa: BLE001
        data = page.get_text("dict")
    spans: list[_PdfSpan] = []
    for block_idx, block in enumerate(data.get("blocks", [])):
        if block.get("type", 0) != 0:
            continue
        for line in block.get("lines", []):
            for sp in line.get("spans", []):
                font_name = str(sp.get("font", ""))
                chars_raw = sp.get("chars")
                chars: list[list] = []
                raw = ""
                if isinstance(chars_raw, list) and chars_raw:
                    text_parts: list[str] = []
                    for ch in chars_raw:
                        c = _map_pdf_glyph(font_name, str(ch.get("c", "")))
                        cb = ch.get("bbox", sp.get("bbox", (0, 0, 0, 0)))
                        cb = tuple(float(v) for v in cb)
                        if len(cb) != 4:
                            cb = tuple(float(v) for v in sp.get("bbox", (0, 0, 0, 0)))
                        chars.append([c, cb])
                        text_parts.append(c)
                    raw = "".join(text_parts)
                else:
                    raw = str(sp.get("text", ""))
                    if "CMEX" in font_name.upper():
                        raw = "".join(
                            _CMEX_DELIM_MAP.get(c, _CMEX_CHAR_MAP.get(c, c)) for c in raw
                        )
                    raw = normalize_math_alphanumerics(raw)
                if not raw.strip():
                    continue
                bbox = sp.get("bbox", (0, 0, 0, 0))
                x0, y0, x1, y1 = (float(v) for v in bbox)
                if x1 <= x0 or y1 <= y0:
                    continue
                size = float(sp.get("size") or (y1 - y0) or 10.0)
                origin = sp.get("origin") or (x0, y1)
                baseline = float(origin[1]) if len(origin) > 1 else y1
                if not chars:
                    # 旧接口无逐字符信息时按等宽近似
                    width = (x1 - x0) / max(1, len(raw))
                    chars = [
                        [c, (x0 + width * i, y0, x0 + width * (i + 1), y1)]
                        for i, c in enumerate(raw)
                    ]
                spans.append(
                    _PdfSpan(
                        text=raw,
                        x0=x0,
                        y0=y0,
                        x1=x1,
                        y1=y1,
                        size=size,
                        baseline=baseline,
                        flags=int(sp.get("flags", 0)),
                        block=block_idx,
                        chars=chars,
                        font=font_name,
                    )
                )
    return spans


_OVERLINE_SPACING = {
    "¯": "\u0305", "‾": "\u0305", "￣": "\u0305", "ˉ": "\u0305",
    "ˆ": "\u0302", "˜": "\u0303", "˙": "\u0307", "¨": "\u0308", "˘": "\u0306", "ˇ": "\u030c",
}
_STANDALONE_COMBINING = {
    "\u0305": "\u0305", "\u0304": "\u0305", "\u0302": "\u0302", "\u0303": "\u0303",
    "\u0307": "\u0307", "\u0308": "\u0308", "\u20d7": "\u20d7",
}
_HIGH_BAR_GLYPHS = set("-−–—_")


def _apply_overline_to_chars(spans: list[_PdfSpan], targets: list[tuple[int, int]]) -> None:
    """把上划线附着到字符：单字符直接加组合上划线；连续多字符加括号后整体上划线。"""
    unique = sorted(set(targets), key=lambda p: spans[p[0]].chars[p[1]][1][0])
    if not unique:
        return
    if len(unique) == 1:
        si, ci = unique[0]
        ch = spans[si].chars[ci]
        ch[0] = ch[0].strip() + "\u0305"
        _rebuild_span_text(spans[si])
        return
    first_si, first_ci = unique[0]
    last_si, last_ci = unique[-1]
    first = spans[first_si].chars[first_ci]
    last = spans[last_si].chars[last_ci]
    first[0] = "(" + first[0].strip()
    last[0] = last[0].strip() + ")\u0305"
    _rebuild_span_text(spans[first_si])
    _rebuild_span_text(spans[last_si])


def _attach_overline_chars(spans: list[_PdfSpan]) -> list[_PdfSpan]:
    """把独立的分离式上划线/重音字符（¯ ‾ ￣ ˆ ˜ 或位于字母上方的高位短横）按其几何位置附到对应字母上。"""
    bar_refs: list[tuple[int, int, tuple[float, float, float, float], float, float, str, bool]] = []
    for si, sp in enumerate(spans):
        span_text = sp.text.strip()
        for ci, ch in enumerate(sp.chars):
            c = ch[0]
            if len(c) == 1 and c in _OVERLINE_SPACING:
                bx0, by0, bx1, by1 = ch[1]
                bar_refs.append((si, ci, (bx0, by0, bx1, by1), sp.size, sp.baseline, _OVERLINE_SPACING[c], False))
            elif len(c) == 1 and c in _STANDALONE_COMBINING and span_text == c:
                bx0, by0, bx1, by1 = ch[1]
                bar_refs.append((si, ci, (bx0, by0, bx1, by1), sp.size, sp.baseline, _STANDALONE_COMBINING[c], False))
            elif len(c) == 1 and c in _HIGH_BAR_GLYPHS:
                bx0, by0, bx1, by1 = ch[1]
                bar_refs.append((si, ci, (bx0, by0, bx1, by1), sp.size, sp.baseline, "\u0305", True))
    if not bar_refs:
        return spans
    bar_keys = {(si, ci) for si, ci, *_ in bar_refs}
    for si, ci, (bx0, by0, bx1, by1), bar_size, bar_baseline, mark, requires_high in bar_refs:
        bar_cx = (bx0 + bx1) / 2
        bar_w = max(bx1 - bx0, 1.0)
        candidates: list[tuple[float, int, int, float]] = []
        fallback_candidates: list[tuple[float, int, int]] = []
        for tj, sp in enumerate(spans):
            for cj, ch in enumerate(sp.chars):
                if (tj, cj) in bar_keys or not ch[0].strip():
                    continue
                base = ch[0].strip()[0]
                if not (base.isascii() and base.isalnum() or "\u0370" <= base <= "\u03ff" or base == ")"):
                    continue
                cx0, cy0, cx1, cy1 = ch[1]
                char_w = max(cx1 - cx0, 1.0)
                vy = sp.baseline - bar_baseline
                if not (-0.3 * max(sp.size, bar_size) <= vy <= 0.95 * max(sp.size, bar_size)):
                    continue
                if requires_high and not (0.2 * max(sp.size, bar_size) <= vy <= 0.65 * max(sp.size, bar_size)):
                    continue
                overlap = min(bx1, cx1) - max(bx0, cx0)
                center_in = bx0 - 0.6 * char_w <= (cx0 + cx1) / 2 <= bx1 + 0.6 * char_w
                if overlap >= 0.3 * char_w or center_in:
                    candidates.append((overlap if overlap > 0 else -abs((cx0 + cx1) / 2 - bar_cx), tj, cj, char_w))
                else:
                    dist = abs((cx0 + cx1) / 2 - bar_cx)
                    fallback_candidates.append((dist, tj, cj))
        if not candidates and fallback_candidates:
            fallback_candidates.sort(key=lambda item: item[0])
            dist, tj, cj = fallback_candidates[0]
            char_w = max(spans[tj].chars[cj][1][2] - spans[tj].chars[cj][1][0], 1.0)
            # 普通短横（减号）必须明显压在字符正上方才当上划线，不能吸附到旁边的数字
            limit = max(0.6 * char_w, 2.0) if requires_high else max(2.2 * char_w, 2.5 * bar_size)
            if dist <= limit:
                candidates.append((0.0, tj, cj, char_w))
        if not candidates:
            continue
        candidates.sort(key=lambda item: item[0], reverse=True)
        wide = bar_w > 1.4 * candidates[0][3]
        covers = candidates[:4] if wide else candidates[:1]
        targets = [(tj, cj) for _overlap, tj, cj, _cw in covers]
        if candidates[0][0] < -0.8 * max(candidates[0][3], bar_w):
            continue
        if mark == "\u0305":
            _apply_overline_to_chars(spans, targets)
        else:
            for tj, cj in targets:
                ch = spans[tj].chars[cj]
                ch[0] = ch[0].strip() + mark
                _rebuild_span_text(spans[tj])
        # 移除已处理的上划线字符
        spans[si].chars[ci][0] = ""
    result: list[_PdfSpan] = []
    for sp in spans:
        _rebuild_span_text(sp)
        if sp.text.strip():
            result.append(sp)
    return result


@dataclass
class _BraceToken:
    x0: float
    y0: float
    x1: float
    y1: float
    char: str


def _extract_brace_tokens(spans: list[_PdfSpan]) -> tuple[list[_PdfSpan], list[_BraceToken]]:
    """把 CMEX 分段函数花括号片段从正文 span 中剥离，避免高大的括号字形把多行公式粘成一行。"""
    tokens: list[_BraceToken] = []
    kept: list[_PdfSpan] = []
    for sp in spans:
        if not sp.chars:
            if any(ch in _BRACE_GLYPHS for ch in sp.text):
                for ch in sp.text:
                    if ch in _BRACE_GLYPHS:
                        tokens.append(_BraceToken(sp.x0, sp.y0, sp.x1, sp.y1, ch))
                continue
            kept.append(sp)
            continue
        new_chars: list[list] = []
        for ch in sp.chars:
            text = ch[0]
            if len(text) == 1 and text in _BRACE_GLYPHS:
                bx0, by0, bx1, by1 = ch[1]
                tokens.append(_BraceToken(bx0, by0, bx1, by1, text))
            else:
                new_chars.append(ch)
        if not new_chars:
            continue
        if len(new_chars) != len(sp.chars):
            sp.chars = new_chars
            _rebuild_span_text(sp)
            boxes = [c[1] for c in new_chars]
            sp.x0 = min(b[0] for b in boxes)
            sp.y0 = min(b[1] for b in boxes)
            sp.x1 = max(b[2] for b in boxes)
            sp.y1 = max(b[3] for b in boxes)
        if sp.text.strip():
            kept.append(sp)
    return kept, tokens


def _attach_overline_rules(
    spans: list[_PdfSpan],
    rules: list[tuple[float, float, float]],
    used_rules: set[int],
) -> set[int]:
    """把文本上方紧贴的短横线（矢量上划线）转成对应字母的组合上划线。"""
    consumed: set[int] = set()
    for rule_idx, (rx0, rx1, ry) in enumerate(rules):
        if rule_idx in used_rules:
            continue
        rule_w = rx1 - rx0
        if rule_w < 2:
            continue
        covered: list[tuple[int, int]] = []
        max_size = 10.0
        for si, sp in enumerate(spans):
            for ci, ch in enumerate(sp.chars):
                c = ch[0].strip()
                if len(c) != 1:
                    continue
                base = c
                if not (base.isascii() and base.isalnum() or "\u0370" <= base <= "\u03ff" or base in ")]"):
                    continue
                cx0, cy0, cx1, cy1 = ch[1]
                char_size = max(cy1 - cy0, sp.size, 1.0)
                max_size = max(max_size, char_size)
                # 横线应在字符上方（y 更小），范围兼顾字形顶部与基线以上区域
                top_limit = min(cy0 - max(0.45 * char_size, 4.5), sp.baseline - 1.15 * char_size)
                bottom_limit = max(cy0 + max(0.25 * char_size, 3.0), sp.baseline - 0.22 * char_size)
                if not (top_limit <= ry <= bottom_limit):
                    continue
                overlap = min(rx1, cx1) - max(rx0, cx0)
                char_w = max(cx1 - cx0, 1.0)
                if overlap < 0.45 * char_w:
                    continue
                covered.append((si, ci))
        if not covered or len(covered) > 8:
            continue
        # 横线长度应与覆盖字符宽度相符，避免把表格线/下划线误判为上划线
        xs = [spans[si].chars[ci][1] for si, ci in covered]
        cover_x0 = min(b[0] for b in xs)
        cover_x1 = max(b[2] for b in xs)
        cover_w = max(cover_x1 - cover_x0, 1.0)
        if rule_w > 3.0 * cover_w + 8 or rule_w < 0.55 * cover_w - 2:
            continue
        if rule_w > 8.0 * max_size:
            continue
        _apply_overline_to_chars(spans, covered)
        consumed.add(rule_idx)
    return consumed


def _span_text_for_line(spans: list[_PdfSpan]) -> list[_PdfSegment]:
    """把同一行内的 spans 转成段：处理上下标（转换为 Unicode 字符）。"""
    # 临时用 line 计算主体字号/基线
    line = _PdfLine()
    line._raw_spans = sorted(spans, key=lambda s: s.x0)  # type: ignore[attr-defined]
    main_size, main_baseline = _line_main_metrics(line)
    entries: list[tuple[_PdfSpan, str, str]] = []
    for span in sorted(spans, key=lambda s: s.x0):
        text = span.text.strip("\n").strip()
        if not text:
            continue
        script = ""
        # 上下标典型特征：字号明显小于正文且相对基线偏移；
        # 字号接近正文的略高/略低字母视为“脱离基线的正常字母”，保持原样。
        if span.size > 0 and span.size <= 0.86 * main_size:
            dy = span.baseline - main_baseline
            if dy < -0.10 * main_size or (span.flags & 1 and dy < -0.05 * main_size):
                script = "sup"
            elif dy > 0.10 * main_size:
                script = "sub"
        if script and (len(text) > 12 or _CJK_RE.search(text)):
            script = ""
        entries.append((span, script, text))

    segments: list[_PdfSegment] = []
    i = 0
    while i < len(entries):
        span, script, text = entries[i]
        if script:
            # 相邻的同类上下标 span（如 e 的 “−” 与 “λx”）合起来再转换，避免出现 “⁻^(λx)”
            pieces = [text]
            x0, x1 = span.x0, span.x1
            last_x1 = span.x1
            j = i + 1
            while j < len(entries):
                nspan, nscript, ntext = entries[j]
                if nscript != script:
                    break
                if nspan.x0 - last_x1 > max(span.size * 1.8, 4.0):
                    break
                pieces.append(ntext)
                x1 = nspan.x1
                last_x1 = nspan.x1
                j += 1
            raw_script = "".join(pieces)
            converted = to_superscript(raw_script) if script == "sup" else to_subscript(raw_script)
            if segments and segments[-1].text and (x0 - segments[-1].x1) < max(span.size * 2.0, 6.0):
                segments[-1].text += converted
                segments[-1].x1 = max(segments[-1].x1, x1)
            else:
                segments.append(_PdfSegment(converted, x0, x1, span.size))
            i = j
            continue
        segments.append(_PdfSegment(text, span.x0, span.x1, span.size))
        i += 1
    return segments


def _span_group_box(group: list[_PdfSpan]) -> tuple[float, float, float, float]:
    return (
        min(s.x0 for s in group),
        min(s.y0 for s in group),
        max(s.x1 for s in group),
        max(s.y1 for s in group),
    )


def _cluster_spans_to_lines(spans: list[_PdfSpan]) -> list[_PdfLine]:
    lines: list[_PdfLine] = []
    line_spans: list[list[_PdfSpan]] = []
    for span in sorted(spans, key=lambda s: (s.cy, s.x0)):
        best_index = -1
        best_score = -1.0
        for idx, line_spans_list in enumerate(line_spans):
            line = lines[idx]
            line_h = line.height
            span_h = span.y1 - span.y0
            min_h = min(line_h, span_h)
            overlap = min(span.y1, line.y1) - max(span.y0, line.y0)
            vertical_ok = overlap >= 0.28 * min_h or abs(span.cy - line.cy) <= 0.55 * max(span.size, line_h)
            if not vertical_ok:
                continue
            dx = max(0.0, span.x0 - line.x1, line.x0 - span.x1)
            same_block = any(s.block == span.block for s in line_spans_list)
            # 同一文本块内允许较大间距；跨块只在很近时才合并（避免把双栏内容并到一行）
            gap_limit = max(80.0, 6.0 * max(span.size, 10.0)) if same_block else max(16.0, 1.6 * max(span.size, 10.0))
            if dx > gap_limit:
                continue
            score = overlap + (10.0 if same_block else 0.0) - dx * 0.01
            if score > best_score:
                best_score = score
                best_index = idx
        if best_index >= 0:
            line_spans[best_index].append(span)
            line = lines[best_index]
            line.x0 = min(line.x0, span.x0)
            line.y0 = min(line.y0, span.y0)
            line.x1 = max(line.x1, span.x1)
            line.y1 = max(line.y1, span.y1)
        else:
            line = _PdfLine(x0=span.x0, y0=span.y0, x1=span.x1, y1=span.y1)
            line._raw_spans = [span]  # type: ignore[attr-defined]
            lines.append(line)
            line_spans.append([span])

    # 上标/下标（如 O(n²) 的 ²、Σ 的上下限）会因字号小、基线偏而成独立行；
    # 若它与某条正文行在同一视觉行带内，则并回该行，交给 _span_text_for_line 转上下标。
    active = [True] * len(line_spans)
    changed = True
    while changed:
        changed = False
        for i, small in enumerate(line_spans):
            if not active[i] or not small or len(small) > 12:
                continue
            small_size = max(s.size for s in small)
            sx0, sy0, sx1, sy1 = _span_group_box(small)
            if sy1 - sy0 > 1.25 * small_size:
                continue
            best_j = -1
            best_score = -1e9
            for j, big in enumerate(line_spans):
                if i == j or not active[j] or not big:
                    continue
                bx0, by0, bx1, by1 = _span_group_box(big)
                big_h = max(by1 - by0, 1.0)
                big_size = max(s.size for s in big)
                if small_size > 0.86 * big_size:
                    continue
                if sy0 < by0 - 0.35 * big_h or sy1 > by1 + 0.35 * big_h:
                    continue
                if sx1 < bx0 - 0.8 * big_size or sx0 > bx1 + 0.8 * big_size:
                    continue
                score = min(sx1, bx1) - max(sx0, bx0)
                if score <= 0:
                    score = -min(abs(sx0 - bx1), abs(sx1 - bx0))
                if score > best_score:
                    best_score = score
                    best_j = j
            if best_j >= 0 and best_score > -0.8 * small_size:
                line_spans[best_j].extend(small)
                line_spans[i] = []
                active[i] = False
                changed = True

    # 生成段落与文本
    result: list[_PdfLine] = []
    for group in line_spans:
        if not group:
            continue
        segs = _span_text_for_line(group)
        if not segs:
            continue
        new_line = _PdfLine(segments=segs)
        new_line.x0 = min(s.x0 for s in segs)
        new_line.x1 = max(s.x1 for s in segs)
        new_line.y0 = min(sp.y0 for sp in group)
        new_line.y1 = max(sp.y1 for sp in group)
        new_line._raw_spans = group  # type: ignore[attr-defined]
        result.append(new_line)
    return result


def _merge_superscript_segments(segments: list[_PdfSegment]) -> list[_PdfSegment]:
    # 由 _span_text_for_line 已经合并；保留接口以便后续扩展
    return segments


def _horizontal_rules(page) -> list[tuple[float, float, float]]:
    rules: list[tuple[float, float, float]] = []
    try:
        drawings = page.get_drawings()
    except Exception:  # noqa: BLE001
        return rules
    for drawing in drawings:
        try:
            rect = drawing.get("rect")
            if rect is not None and 4 <= rect.width and rect.height <= 4.5:
                rules.append((float(rect.x0), float(rect.x1), float((rect.y0 + rect.y1) / 2)))
        except Exception:  # noqa: BLE001
            pass
        for item in drawing.get("items", []):
            try:
                kind = item[0]
                if kind == "l":
                    p1, p2 = item[1], item[2]
                    if abs(p1.y - p2.y) <= 1.5 and abs(p2.x - p1.x) >= 4:
                        rules.append((min(p1.x, p2.x), max(p1.x, p2.x), (p1.y + p2.y) / 2))
                elif kind == "re":
                    rect = item[1]
                    if rect.height <= 4.5 and rect.width >= 4:
                        rules.append((rect.x0, rect.x1, (rect.y0 + rect.y1) / 2))
                elif kind == "qu":
                    quad = item[1]
                    xs = [quad.ul.x, quad.ur.x, quad.ll.x, quad.lr.x]
                    ys = [quad.ul.y, quad.ur.y, quad.ll.y, quad.lr.y]
                    if max(ys) - min(ys) <= 4.5 and max(xs) - min(xs) >= 4:
                        rules.append((min(xs), max(xs), (min(ys) + max(ys)) / 2))
            except Exception:  # noqa: BLE001
                continue
    # 去重并保持顺序
    unique: list[tuple[float, float, float]] = []
    seen: set[tuple[float, float, float]] = set()
    for x0, x1, y in rules:
        key = (round(x0, 1), round(x1, 1), round(y, 1))
        if key in seen:
            continue
        seen.add(key)
        unique.append((x0, x1, y))
    return unique


def _math_only_text(text: str) -> bool:
    t = (text or "").strip()
    if not t or len(t) > 40:
        return False
    if _CJK_RE.search(t):
        return False
    # 全是数学字符（含单独的运算符/逗号）即视为公式片段，不再要求必须含字母数字
    return all(_MATH_CHARS_RE.fullmatch(ch) for ch in t)


def _find_bar(rules: list[tuple[float, float, float]], x0: float, x1: float, y_top: float, y_bottom: float) -> float | None:
    width = max(1e-6, x1 - x0)
    for rx0, rx1, ry in rules:
        if not (y_top - 3.0 <= ry <= y_bottom + 3.0):
            continue
        inter = min(x1, rx1) - max(x0, rx0)
        if inter >= 0.45 * width:
            return ry
    return None


@dataclass
class _FractionToken:
    text: str
    x0: float
    x1: float
    y: float
    size: float


def _render_span_group(spans: list[_PdfSpan]) -> str:
    if not spans:
        return ""
    segs = _span_text_for_line(spans)
    return _segments_to_text(segs)


def _fraction_part_ok(text: str) -> bool:
    """分式分子/分母文本校验：允许纯符号与中文短语，拒绝句子标点。"""
    t = (text or "").strip()
    if not t or len(t) > 48:
        return False
    if any(ch in t for ch in "。！？；;，,、\n"):
        return False
    if not re.search(r"[A-Za-z0-9\u0370-\u03ff\u4e00-\u9fff]", t):
        return False
    allowed = set("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+-−×÷·=<>≤≥≠≈±∞∑∏∫√∂∆^_().[]{}|/*∈∉⊂⊆⊇∪∩⋃⋂∅∁∖→←↔ '′″!")
    for ch in t:
        if (
            "\u4e00" <= ch <= "\u9fff"
            or "\u0370" <= ch <= "\u03ff"
            or "\u0300" <= ch <= "\u036f"
            or "\u2070" <= ch <= "\u209f"
            or ch in "²³¹⁰′″°"
            or ch in allowed
        ):
            continue
        return False
    return True


def _detect_span_fractions(
    spans: list[_PdfSpan], rules: list[tuple[float, float, float]]
) -> tuple[list[_PdfSpan], list[_FractionToken], set[int]]:
    """利用矢量分数线（水平细线）在 span 层识别分式，避免分子/分母被拆成上下标或丢序。"""
    used: set[int] = set()
    used_rules: set[int] = set()
    tokens: list[_FractionToken] = []
    for rule_idx, (rx0, rx1, ry) in enumerate(rules):
        if rule_idx in used_rules:
            continue
        rule_w = rx1 - rx0
        if rule_w < 4:
            continue
        above: list[int] = []
        below: list[int] = []
        for idx, sp in enumerate(spans):
            if idx in used:
                continue
            margin = max(1.8, 0.22 * sp.size)
            if sp.x1 < rx0 - margin or sp.x0 > rx1 + margin:
                continue
            # 候选分子/分母必须与分数线有实质重叠，排除仅贴边的括号/积分号等大定界符
            overlap = min(rx1, sp.x1) - max(rx0, sp.x0)
            if overlap < 0.5 * max(sp.x1 - sp.x0, 1.0):
                continue
            above_gap = ry - sp.y1
            below_gap = sp.y0 - ry
            gap_tol = max(0.8 * sp.size, 4.0)
            if -1.2 <= above_gap and above_gap <= gap_tol:
                above.append(idx)
            elif -1.2 <= below_gap and below_gap <= gap_tol:
                below.append(idx)
        if not above or not below:
            continue
        above_spans = [spans[i] for i in sorted(above, key=lambda i: spans[i].x0)]
        below_spans = [spans[i] for i in sorted(below, key=lambda i: spans[i].x0)]
        num_text = _render_span_group(above_spans)
        den_text = _render_span_group(below_spans)
        if not _fraction_part_ok(num_text) or not _fraction_part_ok(den_text):
            continue
        # 分子、分母的基线应在分数线两侧且相距足够远，避免把文本上方的上划线误判成分式
        num_baseline = _weighted_median([(s.baseline, max(1, len(s.text.strip()))) for s in above_spans])
        den_baseline = _weighted_median([(s.baseline, max(1, len(s.text.strip()))) for s in below_spans])
        line_size = max(max(s.size for s in above_spans), max(s.size for s in below_spans), 1e-6)
        if not (num_baseline < ry < den_baseline):
            continue
        sep = den_baseline - num_baseline
        if not (0.75 * line_size <= sep <= 3.6 * line_size):
            continue
        # 若分子/分母的基线其实属于其它正文行（同行远处还有文字），说明不是分式而是正文上的上划线误配
        above_ids = set(above)
        below_ids = set(below)

        def _has_peer_line(component_baseline: float) -> bool:
            for idx, sp in enumerate(spans):
                if idx in above_ids or idx in below_ids or idx in used:
                    continue
                if abs(sp.baseline - component_baseline) > max(1.2, 0.18 * sp.size):
                    continue
                if sp.x1 < rx0 - max(6.0, rule_w) or sp.x0 > rx1 + max(6.0, rule_w):
                    # 只有正文类文字（含中文/标点）才说明该基线属于普通正文行；同一行其它孤立公式分式不算
                    if not _math_only_text(sp.text):
                        return True
            return False

        if _has_peer_line(num_baseline) or _has_peer_line(den_baseline):
            continue
        num_w = max(1e-6, max(s.x1 for s in above_spans) - min(s.x0 for s in above_spans))
        den_w = max(1e-6, max(s.x1 for s in below_spans) - min(s.x0 for s in below_spans))
        text_w = max(num_w, den_w)
        # 分数线长度应与分子/分母宽度相当，避免把表格横线/下划线误判为分式
        if rule_w > 2.6 * text_w + 8 or rule_w < 0.5 * text_w - 4:
            continue
        bar_cx = (rx0 + rx1) / 2
        num_cx = (min(s.x0 for s in above_spans) + max(s.x1 for s in above_spans)) / 2
        den_cx = (min(s.x0 for s in below_spans) + max(s.x1 for s in below_spans)) / 2
        if abs(bar_cx - num_cx) > 0.75 * max(rule_w, text_w) or abs(bar_cx - den_cx) > 0.75 * max(rule_w, text_w):
            continue
        used.update(above)
        used.update(below)
        used_rules.add(rule_idx)
        size = max(max(s.size for s in above_spans), max(s.size for s in below_spans), 10.0)
        x0 = min(rx0, min(s.x0 for s in above_spans), min(s.x0 for s in below_spans))
        x1 = max(rx1, max(s.x1 for s in above_spans), max(s.x1 for s in below_spans))
        tokens.append(_FractionToken(fraction_text(num_text, den_text), x0, x1, ry, size))
    remaining = [sp for idx, sp in enumerate(spans) if idx not in used]
    return remaining, tokens, used_rules


def _attach_fraction_tokens(lines: list[_PdfLine], tokens: list[_FractionToken]) -> list[_PdfLine]:
    for token in tokens:
        pseudo = _PdfLine(
            segments=[_PdfSegment(token.text, token.x0, token.x1, token.size)],
            x0=token.x0,
            y0=token.y - 0.5 * token.size,
            x1=token.x1,
            y1=token.y + 0.5 * token.size,
        )
        best: _PdfLine | None = None
        best_overlap = 0.0
        for line in lines:
            overlap = min(pseudo.y1, line.y1) - max(pseudo.y0, line.y0)
            min_h = max(1e-6, min(pseudo.height, line.height))
            ratio = overlap / min_h
            if overlap > 0 and ratio > best_overlap:
                best_overlap = ratio
                best = line
        if best is not None and best_overlap >= 0.2:
            best.segments.append(pseudo.segments[0])
            best.x0 = min(best.x0, pseudo.x0)
            best.x1 = max(best.x1, pseudo.x1)
            best.y0 = min(best.y0, pseudo.y0)
            best.y1 = max(best.y1, pseudo.y1)
        else:
            lines.append(pseudo)
    return lines


def _detect_fractions(lines: list[_PdfLine], rules: list[tuple[float, float, float]]) -> list[_PdfLine]:
    """识别上下两行组成的竖排分式，合并为线性分式并放回基准行。"""
    original_count = len(lines)
    texts = [_segments_to_text(line.segments) for line in lines]
    used: set[int] = set()
    fraction_segments: list[_PdfSegment] = []
    for i in range(original_count):
        if i in used:
            continue
        a = lines[i]
        a_text = texts[i]
        if not _math_only_text(a_text):
            continue
        for j in range(i + 1, original_count):
            if j in used:
                continue
            b = lines[j]
            b_text = texts[j]
            if not _math_only_text(b_text):
                continue
            gap = b.y0 - a.y1
            max_size = max(max(seg.size for seg in a.segments), max(seg.size for seg in b.segments), 10.0)
            if gap < -2.0 or gap > max(1.6 * max_size, 20.0):
                continue
            inter = min(a.x1, b.x1) - max(a.x0, b.x0)
            max_width = max(a.width, b.width, 1e-6)
            if inter < 0.55 * max_width:
                continue
            if abs(a.cx - b.cx) > 0.45 * max_width:
                continue
            bar_y = _find_bar(rules, min(a.x0, b.x0), max(a.x1, b.x1), a.y1, b.y0)
            is_fraction = False
            if bar_y is not None:
                is_fraction = True
            elif gap <= 0.25 * max_size and inter >= 0.75 * max_width and abs(a.cx - b.cx) <= 0.2 * max_width:
                if not (("=" in a_text or "≠" in a_text) and ("=" in b_text or "≠" in b_text)):
                    is_fraction = True
            if not is_fraction:
                continue
            used.add(i)
            used.add(j)
            text = fraction_text(a_text, b_text)
            center_y = bar_y if bar_y is not None else (a.y1 + b.y0) / 2
            x0 = min(a.x0, b.x0)
            x1 = max(a.x1, b.x1)
            fraction_segments.append(
                _PdfSegment(
                    text=text,
                    x0=x0,
                    x1=x1,
                    size=max_size,
                )
            )
            # 记录伪线（仅用于找到基准行）
            pseudo = _PdfLine(segments=[_PdfSegment(text, x0, x1, max_size)])
            pseudo.x0, pseudo.x1 = x0, x1
            pseudo.y0 = center_y - 0.5 * max_size
            pseudo.y1 = center_y + 0.5 * max_size
            pseudo._fraction = True  # type: ignore[attr-defined]
            lines.append(pseudo)
            break

    base_lines = [line for idx, line in enumerate(lines) if idx not in used and not getattr(line, "_fraction", False)]
    pseudo_lines = [line for line in lines if getattr(line, "_fraction", False)]
    for pseudo in pseudo_lines:
        seg = pseudo.segments[0]
        target = None
        best_overlap = 0.0
        for line in base_lines:
            overlap = min(pseudo.y1, line.y1) - max(pseudo.y0, line.y0)
            min_h = max(1e-6, min(pseudo.height, line.height))
            if overlap > 0 and overlap / min_h >= 0.25 and overlap / min_h > best_overlap:
                best_overlap = overlap / min_h
                target = line
        if target is not None:
            target.segments.append(seg)
            target.x0 = min(target.x0, seg.x0)
            target.x1 = max(target.x1, seg.x1)
            target.y0 = min(target.y0, pseudo.y0)
            target.y1 = max(target.y1, pseudo.y1)
        else:
            base_lines.append(pseudo)
    return base_lines


def _merge_lines_with_same_baseline(lines: list[_PdfLine]) -> list[_PdfLine]:
    """把同一水平基线上的零散片段（含分式 token 桥接后的公式）合并成完整一行。

    以垂直重叠聚成簇，再按 x 排序；只有遇到未被任何片段填充的大间隔才拆成两行，
    既能把 “m̅ = 1/(n+1)(…)” 合成一行，又不会把左右分栏/表格两列并到一起。
    """
    if not lines:
        return []
    ordered = sorted(lines, key=lambda l: (l.cy, l.x0))
    # 以“垂直重叠 ≥40%”对行做并查集聚类：同一视觉行拆出的片段（含大定界符单独占位）最终归为一簇
    n = len(ordered)
    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        a = ordered[i]
        for j in range(i + 1, n):
            b = ordered[j]
            if b.y0 >= a.y1:
                # 已按 cy 排序，后续不会再与 a 垂直相交（除非 b 很高，这里按实际 bbox 判断）
                if b.y0 > a.y1 + 0.5:
                    continue
            overlap = min(a.y1, b.y1) - max(a.y0, b.y0)
            if overlap <= 0:
                continue
            min_h = max(1e-6, min(max(a.y1 - a.y0, 0.1), max(b.y1 - b.y0, 0.1)))
            if overlap / min_h >= 0.4:
                union(i, j)

    cluster_map: dict[int, list[_PdfLine]] = {}
    for idx, line in enumerate(ordered):
        cluster_map.setdefault(find(idx), []).append(line)
    clusters = list(cluster_map.values())

    merged: list[_PdfLine] = []
    for cluster in clusters:
        segs: list[_PdfSegment] = []
        for line in cluster:
            segs.extend(line.segments)
        segs.sort(key=lambda s: (s.x0, -s.size))
        if not segs:
            continue
        y0 = min(l.y0 for l in cluster)
        y1 = max(l.y1 for l in cluster)
        sizes = [s.size for s in segs if s.size > 0] or [10.0]
        gap_limit = max(10.0, 1.5 * max(sizes))
        run: list[_PdfSegment] = []
        for seg in segs:
            if run and seg.x0 - max(s.x1 for s in run) > gap_limit:
                merged.append(_make_line_from_segments(run, y0, y1))
                run = []
            run.append(seg)
        if run:
            merged.append(_make_line_from_segments(run, y0, y1))
    return merged


def _make_line_from_segments(segments: list[_PdfSegment], y0: float, y1: float) -> _PdfLine:
    line = _PdfLine(segments=list(segments))
    line.x0 = min(s.x0 for s in segments)
    line.x1 = max(s.x1 for s in segments)
    line.y0 = y0
    line.y1 = y1
    return line


def _row_count(spans: list[_PdfSpan]) -> int:
    ys = sorted(s.cy for s in spans)
    if not ys:
        return 0
    rows = 1
    prev = ys[0]
    for y in ys[1:]:
        if y - prev > 4.0:
            rows += 1
            prev = y
    return rows


def _split_columns(spans: list[_PdfSpan]) -> list[list[_PdfSpan]]:
    """按纵向空白沟检测多栏排版，返回从左到右的栏内 span 组；单栏时返回原组。"""
    if len(spans) < 4:
        return [spans]
    min_x = min(s.x0 for s in spans)
    max_x = max(s.x1 for s in spans)
    group_w = max_x - min_x
    if group_w <= 40:
        return [spans]
    best_x: int | None = None
    best_score = -1
    start = int(min_x + 0.22 * group_w)
    end = int(min_x + 0.78 * group_w)
    for x in range(start, end + 1, 2):
        crossing = False
        left: list[_PdfSpan] = []
        right: list[_PdfSpan] = []
        for sp in spans:
            if sp.x1 <= x:
                left.append(sp)
            elif sp.x0 >= x:
                right.append(sp)
            else:
                crossing = True
                break
        if crossing or len(left) < 2 or len(right) < 2:
            continue
        # 两侧都必须各自有多行，避免把同一行的多个片段/公式误判成两栏
        if _row_count(left) < 2 or _row_count(right) < 2:
            continue
        # 栏间空白沟必须足够宽，避免把目录点线/表格单元格间的小缝隙误判成多栏
        left_edge = max(s.x1 for s in left)
        right_edge = min(s.x0 for s in right)
        if right_edge - left_edge < max(12.0, 0.04 * group_w):
            continue
        l_min = min(s.cy for s in left)
        l_max = max(s.cy for s in left)
        r_min = min(s.cy for s in right)
        r_max = max(s.cy for s in right)
        overlap = min(l_max, r_max) - max(l_min, r_min)
        total_y = max(l_max, r_max) - min(l_min, r_min)
        if total_y <= 0 or overlap < 0.25 * total_y:
            continue
        score = min(len(left), len(right))
        if score > best_score:
            best_score = score
            best_x = x
    if best_x is None:
        return [spans]
    left = [sp for sp in spans if sp.x1 <= best_x]
    right = [sp for sp in spans if sp.x0 >= best_x]
    if len(left) + len(right) != len(spans):
        return [spans]
    columns: list[list[_PdfSpan]] = []
    for part in (left, right):
        if len(part) >= 4:
            sub = _split_columns(part)
            columns.extend(sub if len(sub) > 1 or sub[0] is not part else [part])
        else:
            columns.append(part)
    return columns


def _attach_big_operator_limits(spans: list[_PdfSpan]) -> list[_PdfSpan]:
    """把 CMEX 大运算符（∑/∏/∫/⋃/⋂ 等）上下方的上下限并入运算符文本，并让其回到正文基线行。"""
    if not spans:
        return spans
    big_ops = [
        sp
        for sp in spans
        if "CMEX" in (sp.font or "").upper() and any(ch in "∑∏∫∮⋃⋂⨄⨆⨁⨂⋀⋁" for ch in sp.text)
    ]
    if not big_ops:
        return spans
    used_limit_ids: set[int] = set()
    for op in big_ops:
        # 估计该公式所在正文行的基线
        nearby = [
            sp
            for sp in spans
            if sp is not op
            and "CMEX" not in (sp.font or "").upper()
            and sp.size >= 0.78 * op.size
            and abs(sp.cy - op.cy) <= 1.5 * op.size
            and op.x0 - 7.0 * op.size <= sp.x0 <= op.x1 + 7.0 * op.size
            and not any(sp is b for b in big_ops)
        ]
        if nearby:
            # 大运算符字形较高，其所在行的正文基线通常在其中心下方；优先取运算符右侧的文本，
            # 避免把上一行正文误当成公式所在行。
            right_side = [sp for sp in nearby if sp.baseline > op.cy and sp.x0 >= op.x1 - 2.0]
            pool = right_side or [sp for sp in nearby if sp.baseline > op.cy] or nearby
            main_baseline = _weighted_median([(s.baseline, max(1, len(s.text.strip()))) for s in pool])
        else:
            main_baseline = op.baseline + 0.6 * op.size
        upper: list[_PdfSpan] = []
        lower: list[_PdfSpan] = []
        for sp in spans:
            if sp is op or id(sp) in used_limit_ids or "CMEX" in (sp.font or "").upper():
                continue
            if sp.size > 0.86 * op.size:
                continue
            # 上下限紧贴运算符右侧（或与运算符水平范围重叠），不能把后面 A_i 的下标、
            # 相邻分式的分子分母也吃进来
            if not (op.x0 - 1.5 <= sp.x0 and sp.x1 <= op.x1 + 0.95 * op.size):
                continue
            # 上下限只在运算符所在行上下 ~1.4 倍字号内，避免把下一行的小字（分数/编号）吞进来
            if not (main_baseline - 1.4 * op.size <= sp.baseline <= main_baseline + 1.4 * op.size):
                continue
            if not (main_baseline - 1.7 * op.size <= sp.cy <= main_baseline + 1.7 * op.size):
                continue
            if sp.baseline < main_baseline - 0.08 * op.size:
                upper.append(sp)
            elif sp.baseline > main_baseline + 0.08 * op.size:
                lower.append(sp)
        if not upper and not lower:
            continue
        upper.sort(key=lambda s: s.x0)
        lower.sort(key=lambda s: s.x0)
        upper_text = _segments_to_text(_span_text_for_line(upper)) if upper else ""
        lower_text = _segments_to_text(_span_text_for_line(lower)) if lower else ""
        token = op.text.strip()
        if lower_text:
            token += to_subscript(lower_text.strip())
        if upper_text:
            token += to_superscript(upper_text.strip())
        if lower_text or upper_text:
            token += " "
        op.chars = [[token, op.chars[0][1] if op.chars else (op.x0, op.y0, op.x1, op.y1)]]
        op.text = token
        # 让大运算符按正文行基线参与聚合，避免因字形升高被拆成独立一行
        op.y0 = main_baseline - 0.8 * op.size
        op.y1 = main_baseline + 0.25 * op.size
        op.baseline = main_baseline
        for sp in upper + lower:
            used_limit_ids.add(id(sp))
    if not used_limit_ids:
        return spans
    return [sp for sp in spans if id(sp) not in used_limit_ids]


def _join_row_fragments(fragments: list[str]) -> str:
    out = ""
    for part in fragments:
        part = part.strip()
        if not part:
            continue
        if not out:
            out = part
        elif out[-1] in "([{/" or part[0] in ",.;:)]}，。；：":
            out += part
        else:
            out += " " + part
    return out


def _compose_piecewise(lines: list[_PdfLine], brace_tokens: list[_BraceToken]) -> list[_PdfLine]:
    """把分段函数的 CMEX 花括号片段与右侧各行合并成紧凑的线性写法。"""
    if not brace_tokens:
        return lines
    tokens = sorted(brace_tokens, key=lambda t: (t.x0, t.y0))
    groups: list[dict] = []
    for token in tokens:
        target = None
        for group in groups:
            if abs(token.x0 - group["x0"]) <= 6.0 and (
                token.y0 <= group["y1"] + 12.0 and token.y1 >= group["y0"] - 12.0
            ):
                target = group
                break
        if target is None:
            groups.append({"x0": token.x0, "x1": token.x1, "y0": token.y0, "y1": token.y1, "count": 1})
        else:
            target["x0"] = min(target["x0"], token.x0)
            target["x1"] = max(target["x1"], token.x1)
            target["y0"] = min(target["y0"], token.y0)
            target["y1"] = max(target["y1"], token.y1)
            target["count"] += 1

    consumed: set[int] = set()
    composed: list[_PdfLine] = []
    for group in sorted(groups, key=lambda g: g["y0"]):
        if group["count"] < 2 or group["y1"] - group["y0"] < 8.0:
            continue
        gx0, gx1, gy0, gy1 = group["x0"], group["x1"], group["y0"], group["y1"]
        row_lines: list[_PdfLine] = []
        prefix_lines: list[_PdfLine] = []
        used_indexes: set[int] = set()
        for idx, line in enumerate(lines):
            if idx in consumed:
                continue
            if line.cy < gy0 - 6.0 or line.cy > gy1 + 6.0:
                continue
            left_segs = [s for s in line.segments if s.x1 <= gx0 + 3.0]
            right_segs = [s for s in line.segments if s.x0 >= gx1 - 2.0]
            if not left_segs and not right_segs:
                continue
            used_indexes.add(idx)
            if right_segs:
                row_lines.append(_make_line_from_segments(sorted(right_segs, key=lambda s: s.x0), line.y0, line.y1))
            if left_segs:
                prefix_lines.append(_make_line_from_segments(sorted(left_segs, key=lambda s: s.x0), line.y0, line.y1))
        if not row_lines:
            continue

        # 同一行的取值与条件可能相距较远，被拆成多条线；按基线聚回同一行
        row_lines.sort(key=lambda l: (l.cy, l.x0))
        row_groups: list[list[_PdfLine]] = []
        for line in row_lines:
            placed = False
            for rg in row_groups:
                ref = rg[0]
                tol = max(3.0, 0.35 * max(ref.y1 - ref.y0, line.y1 - line.y0, 8.0))
                if abs(line.cy - ref.cy) <= tol:
                    rg.append(line)
                    placed = True
                    break
            if not placed:
                row_groups.append([line])
        row_texts: list[str] = []
        for rg in row_groups:
            rg.sort(key=lambda l: l.x0)
            fragments = [_segments_to_text(l.segments) for l in rg]
            text = _join_row_fragments(fragments)
            if text:
                row_texts.append(text)
        if not row_texts:
            continue

        prefix_lines.sort(key=lambda l: (l.y0, l.x0))
        prefix_text = _join_row_fragments([_segments_to_text(l.segments) for l in prefix_lines])
        body = "；".join(row_texts)
        text = f"{prefix_text} {{ {body} }}" if prefix_text else f"{{ {body} }}"
        if not text.endswith(("。", "；", ";")):
            text += "。"

        consumed.update(used_indexes)
        pseudo = _PdfLine(segments=[_PdfSegment(text, gx0, gx1, 10.0)])
        pseudo.x0 = min([gx0] + [lines[i].x0 for i in used_indexes]) if used_indexes else gx0
        pseudo.x1 = max([gx1] + [lines[i].x1 for i in used_indexes]) if used_indexes else gx1
        pseudo.y0 = gy0
        pseudo.y1 = gy1
        composed.append(pseudo)

    result = [line for idx, line in enumerate(lines) if idx not in consumed]
    result.extend(composed)
    return result


def _process_span_group(spans: list[_PdfSpan], rules: list[tuple[float, float, float]]) -> list[str]:
    spans, brace_tokens = _extract_brace_tokens(spans)
    spans = _attach_overline_chars(spans)
    spans = _attach_big_operator_limits(spans)
    spans, tokens, used_rules = _detect_span_fractions(spans, rules)
    _attach_overline_rules(spans, rules, used_rules)
    lines = _cluster_spans_to_lines(spans)
    lines = _detect_fractions(lines, [])
    lines = _attach_fraction_tokens(lines, tokens)
    lines = _merge_lines_with_same_baseline(lines)
    lines = _compose_piecewise(lines, brace_tokens)
    lines.sort(key=lambda l: (l.y0, l.x0))
    result: list[str] = []
    for line in lines:
        text = _segments_to_text(line.segments)
        if text:
            result.append(text)
    return result


def _extract_pdf_locally(doc) -> str:
    pages_text: list[str] = []
    for page in doc:
        spans = _collect_page_spans(page)
        if not spans:
            fallback = page.get_text("text") or ""
            if fallback.strip():
                pages_text.append(fallback)
            continue
        rules = _horizontal_rules(page)
        columns = _split_columns(spans)
        column_texts: list[str] = []
        for group in columns:
            lines = _process_span_group(group, rules)
            if lines:
                column_texts.append("\n".join(lines))
        if not column_texts:
            fallback = page.get_text("text") or ""
            if fallback.strip():
                column_texts.append(fallback)
        pages_text.append("\n\n".join(column_texts))
    return "\n".join(pages_text)


def _read_pdf(path: Path) -> str:
    """优先用 PyMuPDF 按坐标重建文本（保留上下标/分式/脱离基线字母），失败时回退 pypdf。"""
    try:
        import pymupdf  # type: ignore
    except ImportError:
        pymupdf = None
    if pymupdf is not None:
        try:
            doc = pymupdf.open(str(path))
        except Exception as exc:  # noqa: BLE001 - 第三方库异常类型不固定
            raise DocumentError(f"PDF 解析失败：{exc}") from exc
        try:
            if getattr(doc, "needs_pass", False) and not doc.authenticate(""):
                raise DocumentError("这个 PDF 已加密，请先解除密码后再导入")
            page_count = doc.page_count
            has_images = False
            for page in doc:
                if page.get_images(full=True):
                    has_images = True
                    break
            try:
                text = _extract_pdf_locally(doc)
            except Exception:  # noqa: BLE001 - 布局重建失败时回退普通提取
                text = "\n".join(page.get_text("text") or "" for page in doc)
        except DocumentError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise DocumentError(f"PDF 解析失败：{exc}") from exc
        finally:
            doc.close()
        if text.strip():
            return text
        if has_images:
            raise DocumentError(
                f"这个 PDF（{page_count} 页）没有可提取的文字，疑似扫描件/图片型 PDF；"
                "请先做 OCR 或换成带文字层的 PDF 再导入"
            )
        raise DocumentError(f"这个 PDF（{page_count} 页）没有可提取的文字")

    # ---------- pypdf 回退 ----------
    try:
        from pypdf import PdfReader  # type: ignore
    except ImportError as exc:
        raise DocumentError("当前环境缺少 PDF 解析组件（PyMuPDF / pypdf），请重新安装依赖") from exc
    try:
        reader = PdfReader(str(path))
        if getattr(reader, "is_encrypted", False):
            try:
                decrypted = reader.decrypt("")
            except Exception:  # noqa: BLE001
                decrypted = 0
            if not decrypted:
                raise DocumentError("这个 PDF 已加密，请先解除密码后再导入")
        text = "\n".join((page.extract_text() or "") for page in reader.pages)
    except DocumentError:
        raise
    except Exception as exc:  # noqa: BLE001 - 第三方解析异常五花八门
        raise DocumentError(f"PDF 解析失败：{exc}") from exc
    if not text.strip():
        raise DocumentError(
            "这个 PDF 没有可提取的文字，疑似扫描件/图片型 PDF；请先做 OCR 或换成带文字层的 PDF 再导入"
        )
    return text


def extract_text(path: str | Path) -> str:
    path = Path(path)
    if not path.exists():
        raise DocumentError(f"文件不存在：{path}")
    suffix = path.suffix.lower()
    if suffix in (".txt", ".md", ".markdown"):
        text = _read_txt(path)
    elif suffix == ".docx":
        text = _read_docx(path)
    elif suffix == ".pdf":
        text = _read_pdf(path)
    else:
        raise DocumentError(f"暂不支持的文件格式：{suffix or '未知'}（支持 txt / md / docx / pdf）")
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not text:
        raise DocumentError("文档内容为空，未读取到文字")
    return normalize_math_text(text)


_HEADING_PATTERNS = (
    re.compile(r"^#{1,6}\s+(.+?)\s*#*$"),
    re.compile(r"^第\s*[一二三四五六七八九十百0-9]+\s*[章节课讲篇](?:\s+.*|\s*[^\s].*)?$"),
    re.compile(r"^[一二三四五六七八九十]+\s*[、.．]\s*\S.*$"),
    re.compile(r"^【(?:知识点|练习|例题|考点|本章|附录|答案|解析|总结|重点|难点|补充)\s*】.*$"),
    re.compile(r"^(?:单元|模块|专题)\s*\d+.*$"),
    re.compile(r"^附录\s*[A-Za-z0-9一二三四五六七八九十]+.*$"),
    re.compile(r"^\d+(?:\.\d+)+\s+[\u4e00-\u9fffA-Za-z【(（].*$"),
)
_CHAPTER_ONLY_RE = re.compile(r"^第\s*[一二三四五六七八九十百0-9]+\s*[章节课讲篇]$")
_HEADING_SENTENCE_PUNCT = "。；;！？!?"


def _strip_brackets(text: str) -> str:
    return re.sub(r"[（(][^（()）]*[）)]", "", text)


def _match_heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 60:
        return None
    if any(ch in stripped for ch in _HEADING_SENTENCE_PUNCT):
        return None
    # 表格行（如“一、选择题 5 题 15 分互斥事件…；最大值的概率…”）不是标题
    outer = _strip_brackets(stripped)
    if "，" in outer or "," in outer:
        return None
    for pattern in _HEADING_PATTERNS:
        m = pattern.match(stripped)
        if m:
            title = m.group(1).strip() if m.groups() else stripped
            return re.sub(r"\s+", " ", title).strip() or stripped
    return None


def _split_long(text: str, max_chars: int) -> list[str]:
    text = text.strip()
    if len(text) <= max_chars:
        return [text] if text else []
    pieces: list[str] = []
    for para in re.split(r"\n\s*\n", text):
        para = para.strip()
        if not para:
            continue
        if len(para) <= max_chars:
            pieces.append(para)
            continue
        buffer = ""

        def flush() -> None:
            nonlocal buffer
            if buffer.strip():
                pieces.append(buffer.strip())
            buffer = ""

        for raw_line in para.split("\n"):
            line = raw_line.strip()
            if not line:
                continue
            if len(line) <= max_chars:
                candidate = line if not buffer else buffer + "\n" + line
                if len(candidate) <= max_chars:
                    buffer = candidate
                else:
                    flush()
                    buffer = line
                continue
            # 超长单行：按句拆分，优先在标点/空格处截断，避免截断公式或单位
            if buffer:
                flush()
            for sentence in re.split(r"(?<=[。！？!?；;])", line):
                sentence = sentence.strip()
                if not sentence:
                    continue
                while len(sentence) > max_chars:
                    if buffer:
                        flush()
                    cut = max_chars
                    window = sentence[:max_chars]
                    for sep in ("。", "；", ";", "，", ",", " "):
                        pos = window.rfind(sep)
                        if pos >= int(max_chars * 0.6):
                            cut = pos + 1
                            break
                    pieces.append(sentence[:cut].strip())
                    sentence = sentence[cut:].strip()
                if not sentence:
                    continue
                if len(buffer) + len(sentence) > max_chars and buffer:
                    flush()
                buffer += sentence
        flush()
    return [p for p in pieces if p]


def split_chunks(text: str, max_chars: int = 900) -> list[Chunk]:
    """按标题切分知识点，过长段落按句切分到 max_chars 以内；避免产生孤立公式片段。"""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    sections: list[tuple[str, list[str]]] = []
    current_title = ""
    current_lines: list[str] = []

    def flush() -> None:
        body = "\n".join(current_lines).strip()
        if body or current_title:
            sections.append((current_title, [body] if body else []))

    raw_lines = text.split("\n")
    idx = 0
    while idx < len(raw_lines):
        line = raw_lines[idx]
        title = _match_heading(line)
        if title is not None:
            # “第二章”与下一行章名被拆开时合并为完整标题
            if _CHAPTER_ONLY_RE.fullmatch(title) and idx + 1 < len(raw_lines):
                nxt = raw_lines[idx + 1].strip()
                if (
                    nxt
                    and len(nxt) <= 24
                    and _match_heading(nxt) is None
                    and not any(ch in nxt for ch in "。；;，,：:")
                ):
                    title = f"{title} {nxt}"
                    idx += 1
            flush()
            current_title = title
            current_lines = []
        else:
            current_lines.append(line)
        idx += 1
    flush()

    # 前置封面/目录/课程总览（位于第一个编号小节之前）合并为一个无标题片段，
    # 避免封面图表碎片被当成独立知识点；总长过大时保持原样，防止误并正文。
    if len(sections) >= 2:
        first_num = next(
            (i for i, (t, _) in enumerate(sections) if re.match(r"^\d+(?:\.\d+)+\s+", (t or "").strip())),
            None,
        )
        if first_num is not None and first_num >= 2:
            parts: list[str] = []
            for t, bodies in sections[:first_num]:
                if (t or "").strip():
                    parts.append(t.strip())
                for b in bodies:
                    if b.strip():
                        parts.append(b.strip())
            merged_body = "\n".join(parts)
            if merged_body and len(merged_body) <= 2000:
                sections = [("", [merged_body])] + sections[first_num:]

    chunks: list[Chunk] = []
    counter = 1
    for title, bodies in sections:
        for body in bodies:
            if not body.strip():
                continue
            for piece in _split_long(body, max_chars):
                chunks.append(Chunk(id=f"c{counter:03d}", title=title, content=piece))
                counter += 1
    if not chunks:
        for piece in _split_long(text, max_chars):
            chunks.append(Chunk(id=f"c{counter:03d}", title="", content=piece))
            counter += 1
    return _merge_orphan_formula_chunks(chunks)


def _merge_orphan_formula_chunks(chunks: list[Chunk]) -> list[Chunk]:
    """兜底：若某个 chunk 只有孤立公式没有说明，则合并到相邻同主题 chunk。"""
    if len(chunks) <= 1:
        return chunks
    from .purify import is_formula_only_text

    result: list[Chunk] = []
    for chunk in chunks:
        if is_formula_only_text(chunk.content) and result and result[-1].title == chunk.title:
            result[-1].content = result[-1].content + "\n" + chunk.content
            continue
        result.append(chunk)
    # 若第一个 chunk 是孤立公式，合并进后一个 chunk
    if len(result) >= 2 and is_formula_only_text(result[0].content):
        first = result.pop(0)
        result[0].content = first.content + "；" + result[0].content
    # 按顺序重排 id 保持稳定
    for idx, chunk in enumerate(result, start=1):
        chunk.id = f"c{idx:03d}"
    return result


def load_document(path: str | Path, max_chars: int = 900) -> Document:
    path = Path(path)
    raw = extract_text(path)
    text = purify_text(raw)
    if not text:
        raise DocumentError("文档清洗后没有可用内容（可能只有目录、页码或水印等噪声），请检查文档")
    doc_id = uuid.uuid4().hex[:10]
    chunks = split_chunks(text, max_chars=max_chars)
    return Document(
        id=doc_id,
        name=path.name,
        source_path=str(path),
        added_at=datetime.now().strftime("%Y-%m-%d %H:%M"),
        char_count=len(text),
        chunks=chunks,
    )
