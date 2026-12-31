"""文档内容净化。

目标：
1. 去掉页眉页脚、页码、目录点线、推广水印、装饰分隔符等噪声；
2. 保留并规范化数学公式（分式、根号、上下标、希腊字母、单位），不误删公式行；
3. 合并 PDF/Word 抽取造成的硬换行与脱离公式的孤立式子，保证公式与题干、条件、
   定义、推导说明、单位、上下文保持在同一语义段落中；
4. 输出结构清晰、紧凑、适合送入 API 的纯文本。
"""

from __future__ import annotations

import re
from collections import Counter

from .mathtext import looks_like_formula_line, normalize_math_text

_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2060\ufeff]")
_SPACE_RE = re.compile(r"[ \t\u3000\xa0]{2,}")
_PAGE_NUMBER_PATTERNS = (
    re.compile(r"^[-—–~－\s]*\d{1,4}[-—–~－\s]*$"),
    re.compile(r"^第\s*\d+\s*页(?:\s*[,，/]?\s*共\s*\d+\s*页)?$"),
    re.compile(r"^第\s*[ivxlcdm]+\s*页(?:\s*[,，/]?\s*共\s*[ivxlcdm]+\s*页)?$", re.I),
    re.compile(r"^共\s*\d+\s*页\s*[,，/]?\s*第\s*\d+\s*页$"),
    re.compile(r"^(?:page|p\.?)\s*\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?$", re.I),
    re.compile(r"^\d{1,4}\s*/\s*\d{1,4}$"),
)
_SEPARATOR_PATTERNS = (
    re.compile(r"^[-=_*—–·.~+]{3,}$"),
    re.compile(r"^[★☆※◆◇■□▲△●○◎✦✧❖]{2,}$"),
)
_TOC_LINE_RE = re.compile(r"(?:\.{3,}|…{2,}|·{3,}|\.{4,})\s*\d*\s*$")
_TOC_TITLES = {"目录", "目 录", "contents", "table of contents"}
_WATERMARK_KEYWORDS = (
    "公众号",
    "扫码",
    "二维码",
    "QQ群",
    "qq群",
    "更多资料",
    "免费领取",
    "关注我们",
    "网盘",
    "淘宝",
    "闲鱼",
    "拼多多",
    "联系删除",
    "侵权",
    "仅供学习交流",
    "请勿商用",
    "打印版",
    "水印",
)
_URL_ONLY_RE = re.compile(r"^(?:https?://|www\.)\S+$", re.I)
_EMAIL_ONLY_RE = re.compile(r"^[\w.+-]+@[\w-]+\.[\w.-]+$")
_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+|第\s*[一二三四五六七八九十百0-9]+\s*[章节课讲篇]|[一二三四五六七八九十]+\s*[、.．]"
    r"|【[^】]{1,12}】|(?:单元|模块|专题)\s*\d+|附录\s*[A-Za-z0-9一二三四五六七八九十]"
    r"|\d+(?:\.\d+)+\s+[\u4e00-\u9fffA-Za-z【(（])"
)
_BULLET_RE = re.compile(
    r"^(?:[-*+•·▪◦](?:\s+|(?=[\u4e00-\u9fff【]))|\d+\s*[.、．)）]\s*|\(\s*\d+\s*\)|（\s*\d+\s*）|[①-⑳]|[A-Za-z]\s*[.、．)）]\s*)"
)
_TERMINAL_PUNCT = ("。", "！", "？", "!", "?", "；", ";", "：", ":", ".")
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")
_CJK_PUNCT = "，。；：、！？（）【】《》“”‘’「」『』…—,.;:!?()[]{}"
_MATH_SYMBOL_RE = re.compile(r"[=≠≈≤≥<>±×÷√∑∏∫∂∆∞→←↔^_/∈∉⊂⊆⊇∪∩⋃⋂∅∁∖∀∃⇒⇔∧∨¬]")
_CN_CONNECTOR_RE = re.compile(
    r"^(?:其中|式中|这里|此处|即|当|若|则|故|所以|因此|说明|注\s*[:：]|其|条件|单位|适用范围|结论|由|根据|可得|表示|可见|从而)"
)


def _has_cjk(text: str) -> bool:
    return bool(_CJK_RE.search(text or ""))


def is_formula_only_text(text: str) -> bool:
    """判断一段文本是否只由公式行组成（缺少中文说明）。"""
    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    return bool(lines) and all(looks_like_formula_line(line) for line in lines)


def _clean_line(line: str) -> str:
    line = line.replace("\u3000", " ").replace("\xa0", " ").replace("\t", " ")
    line = _SPACE_RE.sub(" ", line)
    return line.strip()


def _is_noise_line(line: str) -> bool:
    if not line:
        return False
    low = line.lower()
    if low in _TOC_TITLES:
        return True
    if line in _TOC_TITLES:
        return True
    if any(pattern.match(line) for pattern in _PAGE_NUMBER_PATTERNS):
        return True
    if any(pattern.match(line) for pattern in _SEPARATOR_PATTERNS):
        return True
    if _TOC_LINE_RE.search(line) and len(line) <= 120:
        return True
    if _URL_ONLY_RE.match(line) or _EMAIL_ONLY_RE.match(line):
        return True
    if len(line) <= 80 and any(keyword in line for keyword in _WATERMARK_KEYWORDS):
        return True
    if not re.search(r"[\w\u4e00-\u9fff]", line):
        # 纯符号行：含数学符号的公式行保留（后续与上下文合并），其余视为装饰噪声
        if _MATH_SYMBOL_RE.search(line):
            return False
        return True
    return False


def _repeat_candidate(line: str) -> bool:
    """可能是页眉/页脚/水印的短行：长度 2~30，不含句末标点，不是列表、标题或公式。"""
    if not (2 <= len(line) <= 30):
        return False
    if looks_like_formula_line(line):  # 公式/单位行即使重复也不能当噪声删除
        return False
    if any(ch in line for ch in "。！？!?；;"):
        return False
    if line.startswith("#") or _BULLET_RE.match(line):
        return False
    if _HEADING_RE.match(line):  # 章节/小节标题重复出现在页眉或正文时不能被当噪声删掉
        return False
    return True


def _drop_repeated_short_lines(lines: list[str]) -> list[str]:
    """重复出现 ≥3 次的短行视为页眉/页脚/水印，只保留第一次出现（保留可能的标题）。"""
    counts = Counter(line for line in lines if line and _repeat_candidate(line))
    seen: Counter[str] = Counter()
    result: list[str] = []
    for line in lines:
        if line and _repeat_candidate(line) and counts[line] >= 3:
            seen[line] += 1
            if seen[line] > 1:
                continue
        result.append(line)
    return result


def _needs_space(prev_line: str, cur_line: str) -> bool:
    if not prev_line or not cur_line:
        return False
    a, b = prev_line[-1], cur_line[0]
    if a in _CJK_PUNCT or b in _CJK_PUNCT:
        return False
    a_cjk = bool("\u4e00" <= a <= "\u9fff")
    b_cjk = bool("\u4e00" <= b <= "\u9fff")
    if a_cjk and b_cjk:
        return False
    if a.isascii() and a.isalnum() and b.isascii() and b.isalnum():
        return True
    if (a_cjk and b.isascii() and b.isalnum()) or (a.isascii() and a.isalnum() and b_cjk):
        return True
    return False


def _should_merge(prev: str, cur: str) -> bool:
    if len(prev) < 15:  # 短行多为标题/小标签，不并
        return False
    if prev.rstrip().endswith(_TERMINAL_PUNCT):
        return False
    if _HEADING_RE.match(prev):
        return False
    if _HEADING_RE.match(cur) or _BULLET_RE.match(cur) or cur.startswith("|"):
        return False
    # 公式行交给 _attach_orphan_formulas 与相邻说明合并（使用合适的标点/空格）
    if looks_like_formula_line(prev) or looks_like_formula_line(cur):
        return False
    return True


def _reflow_lines(lines: list[str]) -> list[str]:
    """合并被 PDF/Word 硬换行拆开的段落；保留标题、列表、空行分段。"""
    result: list[str] = []
    for line in lines:
        if not line:
            if result and result[-1] != "":
                result.append("")
            continue
        if result and result[-1] and _should_merge(result[-1], line):
            sep = " " if _needs_space(result[-1], line) else ""
            result[-1] = result[-1] + sep + line
        else:
            result.append(line)
    return result


def _join_explanation(explanation: str) -> str:
    text = explanation.strip()
    if not text:
        return ""
    if text[0] in _CJK_PUNCT or text[0] in ",.;:!?":
        return text
    if _CJK_RE.match(text[0]):
        return "，" + text
    return " " + text


def _append_explanation(prev: str, explanation: str) -> str:
    """把说明句接到已有文本后；前文已有句末/停顿标点时不再重复加逗号。"""
    text = explanation.strip()
    if not text:
        return prev
    if prev.rstrip().endswith(("。", "！", "？", "；", "，", "：", ".")):
        return prev + text
    return prev + _join_explanation(text)


def _append_formula(prev: str, formula: str) -> str:
    prev = prev.rstrip()
    if not prev:
        return formula
    if prev[-1] in "：:，,。！？!?；;（([{/":
        sep = ""
    else:
        sep = " "
    return prev + sep + formula


_INLINE_SECTION_RE = re.compile(
    r"(?<=[。！？；;])\s*(?=(?:【[^】]{1,12}】|(?:单元|模块|专题)\s*\d+|第[一二三四五六七八九十百0-9]+[章节课讲篇]|[•●▪◦]))"
)


def _split_inline_sections(line: str) -> list[str]:
    """若标题/小节被抽取成与上一句同一行（如“……。【练习】1.2-A …”），拆回独立行。"""
    if not line or len(line) < 8:
        return [line]
    parts = [part.strip() for part in _INLINE_SECTION_RE.split(line) if part.strip()]
    return parts or [line]


def _attach_orphan_formulas(lines: list[str]) -> list[str]:
    """把孤立的公式行并入相邻的题干/说明，保证公式带有定义、条件、单位等上下文。

    同一说明行只并入一条公式；连续的多条公式保持各自独立成行，避免整个公式块糊成一行。
    """
    result: list[str] = []
    has_formula: list[bool] = []
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i]
        if not line:
            result.append("")
            has_formula.append(False)
            i += 1
            continue
        if not looks_like_formula_line(line):
            result.append(line)
            has_formula.append(False)
            i += 1
            continue

        # 多行公式折行：上一行以运算符结尾且下一行不是新的等式时拼接
        if (
            result
            and result[-1]
            and looks_like_formula_line(result[-1])
            and not _has_cjk(result[-1])
            and result[-1].rstrip()[-1:] in "=+-×÷/,([{"
            and "=" not in line
            and "≠" not in line
        ):
            sep = "" if result[-1].rstrip()[-1:] in "/,([{" else " "
            result[-1] = result[-1].rstrip() + sep + line
            i += 1
            continue

        prev = result[-1] if result else ""
        next_line = lines[i + 1] if i + 1 < n else ""
        prev_has_formula = has_formula[-1] if has_formula else False
        prev_has_math = bool(re.search(r"[=≠≤≥<>]", prev))
        prev_is_text = (
            bool(prev.strip())
            and _has_cjk(prev)
            and not _HEADING_RE.match(prev.strip())
            and not prev_has_formula
            and not prev_has_math
        )
        next_is_text = (
            bool(next_line.strip())
            and _has_cjk(next_line)
            and not _HEADING_RE.match(next_line.strip())
            and not _BULLET_RE.match(next_line.strip())
        )

        if prev_is_text:
            merged = _append_formula(prev, line)
            consumed = 1
            # 若下一行是“其中/式中/即/所以…”等公式说明，一并并入
            if next_is_text and _CN_CONNECTOR_RE.match(next_line.strip()):
                merged = _append_explanation(merged, next_line.strip())
                consumed = 2
            result[-1] = merged
            has_formula[-1] = True
            i += consumed
            continue

        if next_is_text:
            merged = _append_explanation(line, next_line.strip())
            result.append(merged)
            has_formula.append(True)
            i += 2
            continue

        # 前后都没有可附着的说明（例如仅公式的独立小节），保留原行，不做删除
        result.append(line)
        has_formula.append(True)
        i += 1
    return result


def purify_text(text: str) -> str:
    """净化文档文本，返回可直接切分知识点、适合 API 调用的简洁结构化正文。"""
    if not text:
        return ""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _CONTROL_RE.sub("", text)
    # 先把 LaTeX/全角数学写法规范成线性纯文本公式
    text = normalize_math_text(text)
    lines = [_clean_line(line) for line in text.split("\n")]
    lines = [line for line in lines if not _is_noise_line(line)]
    lines = _drop_repeated_short_lines(lines)
    # 先拆分被抽取到同一行的标题/小节（……。【练习】……），再按标题边界合并折行
    split_lines: list[str] = []
    for line in lines:
        if not line:
            split_lines.append("")
            continue
        split_lines.extend(_split_inline_sections(line))
    lines = _reflow_lines(split_lines)
    lines = _attach_orphan_formulas(lines)
    while lines and not lines[0]:
        lines.pop(0)
    while lines and not lines[-1]:
        lines.pop()
    cleaned = "\n".join(lines)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()
