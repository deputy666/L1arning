"""数学文本规范化：上下标、分式/根号与 LaTeX 常用写法转为易读的纯文本公式。"""

from __future__ import annotations

import re
import unicodedata

_SUPER_MAP = {
    "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴",
    "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹",
    "+": "⁺", "-": "⁻", "=": "⁼", "(": "⁽", ")": "⁾",
    "n": "ⁿ", "i": "ⁱ",
}
_SUB_MAP = {
    "0": "₀", "1": "₁", "2": "₂", "3": "₃", "4": "₄",
    "5": "₅", "6": "₆", "7": "₇", "8": "₈", "9": "₉",
    "+": "₊", "-": "₋", "=": "₌", "(": "₍", ")": "₎",
    "a": "ₐ", "e": "ₑ", "h": "ₕ", "i": "ᵢ", "j": "ⱼ", "k": "ₖ",
    "l": "ₗ", "m": "ₘ", "n": "ₙ", "o": "ₒ", "p": "ₚ", "r": "ᵣ",
    "s": "ₛ", "t": "ₜ", "u": "ᵤ", "v": "ᵥ", "x": "ₓ",
}

_GREEK = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "θ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "pi": "π", "rho": "ρ", "varrho": "ρ", "sigma": "σ", "varsigma": "ς", "tau": "τ",
    "upsilon": "υ", "phi": "φ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ", "Pi": "Π",
    "Sigma": "Σ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
}

_COMMAND_SYMBOLS = {
    **_GREEK,
    "cdot": "·", "times": "×", "div": "÷", "pm": "±", "mp": "∓",
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠",
    "approx": "≈", "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅", "propto": "∝",
    "infty": "∞", "sum": "∑", "prod": "∏", "int": "∫", "partial": "∂",
    "nabla": "∇", "to": "→", "rightarrow": "→", "leftarrow": "←",
    "leftrightarrow": "↔", "Rightarrow": "⇒", "Leftarrow": "⇐", "Leftrightarrow": "⇔",
    "iff": "⇔", "implies": "⇒", "to": "→",
    "in": "∈", "notin": "∉", "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇",
    "cup": "∪", "cap": "∩", "setminus": "∖", "emptyset": "∅", "varnothing": "∅",
    "complement": "∁", "forall": "∀", "exists": "∃", "therefore": "∴", "because": "∵",
    "wedge": "∧", "land": "∧", "vee": "∨", "lor": "∨", "neg": "¬", "lnot": "¬",
    "perp": "⊥", "parallel": "∥", "angle": "∠", "triangle": "△", "mid": "|",
    "gt": ">", "lt": "<", "geqq": "≧", "leqq": "≦",
    "infty": "∞", "degree": "°", "circ": "°",
    "ldots": "…", "cdots": "…", "dots": "…", "prime": "′",
    "sin": "sin", "cos": "cos", "tan": "tan", "cot": "cot", "sec": "sec", "csc": "csc",
    "arcsin": "arcsin", "arccos": "arccos", "arctan": "arctan",
    "sinh": "sinh", "cosh": "cosh", "tanh": "tanh",
    "log": "log", "ln": "ln", "lg": "lg", "exp": "exp", "lim": "lim",
    "max": "max", "min": "min", "sup": "sup", "inf": "inf", "det": "det", "gcd": "gcd",
    "left": "", "right": "", "quad": " ", "qquad": " ", "text": "", "mathrm": "",
    "mathbf": "", "mathit": "", "operatorname": "", "limits": "", "nolimits": "",
    "mathbb": "", "mathcal": "", "mathfrak": "", "mathsf": "", "mathtt": "",
    "boldsymbol": "", "bm": "", "displaystyle": "", "textstyle": "", "scriptstyle": "",
    "phantom": "",
}

_FULLWIDTH_MATH = {
    "＝": "=", "＋": "+", "－": "-", "＜": "<", "＞": ">", "∗": "*", "−": "-",
    "／": "/", "％": "%",
}
_FULLWIDTH_MATH_RE = re.compile(r"[＝＋－＜＞∗−／％]")

_GREEK_NAMES_RE = re.compile(r"\\(" + "|".join(sorted(map(re.escape, _GREEK), key=len, reverse=True)) + r")(?![A-Za-z])")
_COMMAND_RE = re.compile(r"\\(" + "|".join(sorted(map(re.escape, _COMMAND_SYMBOLS), key=len, reverse=True)) + r")(?![A-Za-z])")
_SUP_BRACE_RE = re.compile(r"\^\s*\{([^{}]*)\}")
_SUP_CHAR_RE = re.compile(r"\^\s*([0-9+\-=ni])(?![A-Za-z0-9])")
_SUB_BRACE_RE = re.compile(r"_\s*\{([^{}]*)\}")
_SUB_CHAR_RE = re.compile(r"_\s*([0-9+\-=aehijklmnoprstuvx])(?![A-Za-z0-9])")
_SIMPLE_ATOM_RE = re.compile(r"^[A-Za-z0-9\u0370-\u03ff\u2070-\u209f\u00b0\u2032\u2033′″⁰-⁹₀-₉.]+$")
_OPERATOR_RE = re.compile(r"[+\-−×÷·/=<>≤≥≠≈±\s]")


def to_superscript(text: str) -> str:
    """把上标内容转为 Unicode 上标；无法映射时退回 ^x / ^(expr)。"""
    text = str(text)
    if text and all(ch in _SUPER_MAP for ch in text):
        return "".join(_SUPER_MAP[ch] for ch in text)
    if len(text) == 1:
        return "^" + text
    return "^(" + text + ")"


def to_subscript(text: str) -> str:
    """把下标内容转为 Unicode 下标；无法映射时退回 _x / _(expr)。"""
    text = str(text)
    if text and all(ch in _SUB_MAP for ch in text):
        return "".join(_SUB_MAP[ch] for ch in text)
    if len(text) == 1:
        return "_" + text
    return "_(" + text + ")"


def _wrap_expr(expr: str) -> str:
    expr = expr.strip()
    if not expr:
        return expr
    if _SIMPLE_ATOM_RE.fullmatch(expr):
        return expr
    if expr.startswith("(") and expr.endswith(")") and _balanced_parens(expr):
        return expr
    return f"({expr})"


def _balanced_parens(text: str) -> bool:
    depth = 0
    for ch in text:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth < 0:
                return False
    return depth == 0


def fraction_text(numerator: str, denominator: str) -> str:
    """分式转为线性文本：简单原子写成 a/b，复杂分子分母加括号。"""
    num = _wrap_expr(numerator)
    den = _wrap_expr(denominator)
    return f"{num}/{den}"


def _read_group(text: str, index: int) -> tuple[str | None, int]:
    """读取 {group} 或单个 token；返回 (内容, 新下标)。"""
    i = index
    n = len(text)
    while i < n and text[i].isspace():
        i += 1
    if i >= n:
        return None, i
    if text[i] == "{":
        depth = 0
        start = i + 1
        for j in range(i, n):
            if text[j] == "{":
                depth += 1
            elif text[j] == "}":
                depth -= 1
                if depth == 0:
                    return text[start:j], j + 1
        return text[start:], n
    if text[i] == "\\":
        j = i + 1
        while j < n and text[j].isalpha():
            j += 1
        return text[i:j], j
    return text[i], i + 1


def _replace_two_arg(text: str, command: str, builder) -> str:
    """把 \\command{arg1}{arg2} 替换为 builder(arg1, arg2)，支持嵌套。"""
    out: list[str] = []
    i = 0
    while True:
        idx = text.find(command, i)
        if idx == -1:
            out.append(text[i:])
            break
        after = idx + len(command)
        if after < len(text) and text[after].isalpha():
            out.append(text[i:after])
            i = after
            continue
        arg1, j = _read_group(text, after)
        arg2, k = _read_group(text, j)
        if arg1 is None or arg2 is None:
            out.append(text[i:after])
            i = after
            continue
        out.append(text[i:idx])
        out.append(builder(normalize_math_text(arg1), normalize_math_text(arg2)))
        i = k
    return "".join(out)


def _replace_sqrt(text: str) -> str:
    out: list[str] = []
    i = 0
    while True:
        idx = text.find("\\sqrt", i)
        if idx == -1:
            out.append(text[i:])
            break
        after = idx + len("\\sqrt")
        if after < len(text) and text[after].isalpha():
            out.append(text[i:after])
            i = after
            continue
        out.append(text[i:idx])
        j = after
        while j < len(text) and text[j].isspace():
            j += 1
        degree = ""
        if j < len(text) and text[j] == "[":
            end = text.find("]", j)
            if end != -1:
                degree = text[j + 1 : end]
                j = end + 1
        body, k = _read_group(text, j)
        if body is None:
            out.append("\\sqrt")
            i = after
            continue
        body = normalize_math_text(body)
        if degree.strip() in ("", "2"):
            out.append(f"√({body})")
        else:
            deg = normalize_math_text(degree)
            out.append(f"{to_superscript(deg)}√({body})")
        i = k
    return "".join(out)


def _apply_sup_sub(text: str) -> str:
    for _ in range(3):
        new = _SUP_BRACE_RE.sub(lambda m: to_superscript(m.group(1)), text)
        new = _SUB_BRACE_RE.sub(lambda m: to_subscript(m.group(1)), new)
        if new == text:
            break
        text = new
    text = _SUP_CHAR_RE.sub(lambda m: to_superscript(m.group(1)), text)
    text = _SUB_CHAR_RE.sub(lambda m: to_subscript(m.group(1)), text)
    return text


def _strip_group_braces(text: str) -> str:
    for _ in range(3):
        new = re.sub(r"\{([^{}]*)\}", r"\1", text)
        if new == text:
            break
        text = new
    return text


def _strip_math_dollar(match: re.Match) -> str:
    inner = match.group(1)
    # 含中文或纯数字/金额（如 "$5 和 $10"）不当作数学定界符
    if re.search(r"[\u4e00-\u9fff]", inner):
        return match.group(0)
    if not re.search(r"[A-Za-z\\=+\-*/^_<>≤≥≠≈√∑∫]", inner):
        return match.group(0)
    return inner


_OVERLINE_SPACING = "¯‾￣ˉ"
_SPACING_ACCENT_MAP = {
    "¯": "\u0305", "‾": "\u0305", "￣": "\u0305", "ˉ": "\u0305",
    "ˆ": "\u0302", "˜": "\u0303", "˙": "\u0307", "¨": "\u0308", "˘": "\u0306", "ˇ": "\u030c",
}
_SPACING_ACCENTS = "".join(_SPACING_ACCENT_MAP)
_ACCENT_MARKS = {
    "overline": "\u0305",
    "bar": "\u0305",
    "hat": "\u0302",
    "widehat": "\u0302",
    "tilde": "\u0303",
    "widetilde": "\u0303",
    "vec": "\u20d7",
    "dot": "\u0307",
    "ddot": "\u0308",
}


def _accent_text(arg: str, mark: str) -> str:
    arg = arg.strip()
    if not arg:
        return ""
    if len(arg) == 1:
        return arg + mark
    return f"({arg}){mark}"


def _replace_accent_commands(text: str) -> str:
    for command, mark in _ACCENT_MARKS.items():
        command_text = "\\" + command
        i = 0
        out: list[str] = []
        while True:
            idx = text.find(command_text, i)
            if idx == -1:
                out.append(text[i:])
                break
            after = idx + len(command_text)
            if after < len(text) and text[after].isalpha():
                out.append(text[i:after])
                i = after
                continue
            arg, end = _read_group(text, after)
            if arg is None:
                out.append(text[i:after])
                i = after
                continue
            out.append(text[i:idx])
            out.append(_accent_text(normalize_math_text(arg), mark))
            i = end
        text = "".join(out)
    return text


def normalize_math_alphanumerics(text: str) -> str:
    """把 Unicode 数学字母（𝑋、𝑤、𝐴、𝛼 等，U+1D400–U+1D7FF）还原成普通字母。

    中文教材常用这类斜体/粗体数学字母，保留原码位会让后续公式识别、上划线附着、
    关键词匹配全部失效；还原后仍是纯 Unicode 文本，不丢失公式语义。
    """
    if not text:
        return text
    if not any(0x1D400 <= ord(ch) <= 0x1D7FF for ch in text):
        return text
    out: list[str] = []
    for ch in text:
        if 0x1D400 <= ord(ch) <= 0x1D7FF:
            normalized = unicodedata.normalize("NFKC", ch)
            out.append(normalized or ch)
        else:
            out.append(ch)
    return "".join(out)


def normalize_math_text(text: str) -> str:
    """规范化数学写法，输出统一、易读、可直接送入 API 的纯文本公式。

    - \\frac{a}{b} → a/b 或 (a)/(b)
    - \\sqrt{x} → √(x)
    - x^{2} / x_1 → x² / x₁（无法映射时保持 ^ / _ 形式）
    - 常见 LaTeX 命令与希腊字母转 Unicode 符号
    - 全角数学运算符转半角
    - 数学斜体/粗体字母还原为普通 ASCII 字母
    """
    if not text:
        return text
    result = normalize_math_alphanumerics(str(text))
    # 去掉行内/行间数学公式的 $ 定界符（仅处理看起来像公式的成对 $...$，避免误伤货币符号）
    result = re.sub(r"\$\$([^$\n]+)\$\$", _strip_math_dollar, result)
    result = re.sub(r"\$([^$\n]+)\$", _strip_math_dollar, result)
    # 公式环境与间距命令
    result = re.sub(r"\\(?:left|right)\b", "", result)
    result = re.sub(r"\\(?:quad|qquad)\b", " ", result)
    result = re.sub(r"\\[,;!:]", " ", result)
    result = result.replace("\\ ", " ")
    result = re.sub(r"\\(?:text|mathrm|mathbf|mathit|operatorname|mathbb|mathcal|mathfrak|mathsf|mathtt|boldsymbol|bm|phantom)\s*\{([^{}]*)\}", r"\1", result)
    result = result.replace("\\(", "").replace("\\)", "").replace("\\[", "").replace("\\]", "")
    # 上划线/帽子/波浪等重音命令（\overline{A}、\bar A、\hat{p} 等）
    result = _replace_accent_commands(result)
    # 分式 / 根号（循环处理嵌套）
    for _ in range(6):
        result = result.replace("\\dfrac", "\\frac").replace("\\tfrac", "\\frac")
        updated = _replace_two_arg(result, "\\frac", fraction_text)
        updated = _replace_sqrt(updated)
        if updated == result:
            break
        result = updated
    # 常见符号与希腊字母
    result = _GREEK_NAMES_RE.sub(lambda m: _GREEK[m.group(1)], result)
    result = _COMMAND_RE.sub(lambda m: _COMMAND_SYMBOLS[m.group(1)], result)
    # 上标角度写法 ^\circ → °
    result = re.sub(r"\^\s*°", "°", result)
    # 上下标
    result = _apply_sup_sub(result)
    # 上划线：组合符号应在字母之后；仅在组合符号位于词首/无基字符时才移到后一个字母
    result = re.sub(
        r"(?<![A-Za-z0-9\u0370-\u03ff\)\]}\u0300-\u036f])([\u0300-\u036f\u20d7])([A-Za-z\u0370-\u03ff])",
        r"\2\1",
        result,
    )
    result = re.sub(
        rf"([A-Za-z\u0370-\u03ff0-9\)\]])\s*([{_SPACING_ACCENTS}])",
        lambda m: m.group(1) + _SPACING_ACCENT_MAP[m.group(2)],
        result,
    )
    result = re.sub(
        rf"(?<![A-Za-z\u0370-\u03ff0-9])([{_SPACING_ACCENTS}])\s*([A-Za-z\u0370-\u03ff])",
        lambda m: m.group(2) + _SPACING_ACCENT_MAP[m.group(1)],
        result,
    )
    result = re.sub(r"([\u0305\u0302\u0303\u0307\u0308\u0306\u030c])\1+", r"\1", result)
    # 全角数学符号
    result = _FULLWIDTH_MATH_RE.sub(lambda m: _FULLWIDTH_MATH[m.group(0)], result)
    # 清理空格：行内多余空白压缩，但保留换行
    lines = []
    for line in result.split("\n"):
        line = re.sub(r"[ \t]{2,}", " ", line).strip()
        line = re.sub(r"([\u0370-\u03ff])\s+(?=[A-Za-z0-9(])", r"\1", line)
        line = re.sub(r"\(\s+", "(", line)
        line = re.sub(r"\s+\)", ")", line)
        lines.append(line)
    return "\n".join(lines)


def looks_like_formula_line(line: str) -> bool:
    """判断一行是否主要是一段数学式子（无中文说明）。"""
    stripped = (line or "").strip()
    if not stripped or len(stripped) > 160:
        return False
    if re.search(r"[\u4e00-\u9fff]", stripped):
        return False
    if not re.search(r"[A-Za-z0-9\u0370-\u03ff]", stripped):
        return False
    if re.search(r"[=≠≈≤≥<>±×÷√∑∏∫∂∆∞→←↔^_/∈∉⊂⊆⊇∪∩⋃⋂∅∁∖]", stripped):
        return True
    if re.search(r"[\u2070-\u209f\u00b2\u00b3\u00b9\u0300-\u036f]", stripped):  # 含上下标/上划线
        return True
    return False
