"""解析 AI 返回的题目文本。"""

from __future__ import annotations

import json
import re

from .models import Question


class QuestionParseError(Exception):
    """AI 返回内容无法解析为题目，message 面向用户。"""


_TYPE_ALIASES = {
    "单选": "单选题",
    "单选题": "单选题",
    "single_choice": "单选题",
    "multiple_choice": "多选题",
    "多选": "多选题",
    "多选题": "多选题",
    "填空": "填空题",
    "填空题": "填空题",
    "判断": "判断题",
    "判断题": "判断题",
    "简答": "简答题",
    "简答题": "简答题",
    "问答": "简答题",
    "计算": "计算题",
    "计算题": "计算题",
    "名词解释": "名词解释",
    "论述题": "论述题",
}


def normalize_type(raw: str, options: list[str]) -> str:
    key = (raw or "").strip()
    if key in _TYPE_ALIASES:
        return _TYPE_ALIASES[key]
    for token, target in _TYPE_ALIASES.items():
        if token and token in key:
            return target
    return "单选题" if len(options) >= 2 else "简答题"


def _normalize_options(raw) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    result: list[str] = []
    for idx, item in enumerate(raw):
        text = str(item).strip()
        if not text:
            continue
        if not re.match(r"^[A-Ha-h]\s*[.、．:：)）]", text):
            text = f"{chr(65 + idx)}. {text}"
        result.append(text)
    return result


def _answer_text(raw) -> str:
    if isinstance(raw, list):
        parts = [str(x).strip() for x in raw if str(x).strip()]
        if parts and all(len(p) == 1 and p.isalpha() for p in parts):
            return "".join(parts)
        return "；".join(parts)
    if raw is None:
        return ""
    return str(raw).strip()


def _question_from_dict(item: dict) -> Question | None:
    stem = str(item.get("stem") or item.get("question") or "").strip()
    if not stem:
        return None
    options = _normalize_options(item.get("options"))
    qtype = normalize_type(str(item.get("type", "")), options)
    kp = item.get("knowledge_point") or item.get("knowledge") or ""
    if isinstance(kp, list):
        kp = "、".join(str(x) for x in kp)
    return Question(
        type=qtype,
        stem=stem,
        options=options,
        answer=_answer_text(item.get("answer")),
        explanation=str(item.get("explanation") or item.get("analysis") or "").strip(),
        knowledge_point=str(kp).strip(),
        difficulty=str(item.get("difficulty") or "").strip(),
        source=str(item.get("source") or "").strip(),
    )


def _repair_json_text(text: str) -> str:
    """修复模型输出 JSON 的常见小毛病：非法反斜杠转义（LaTeX 命令）、原始换行、尾逗号。"""
    s = text.strip()
    s = s.replace("\r", " ").replace("\n", " ").replace("\t", " ")
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", s)
    # \lambda、\(、\)、\_ 等非 JSON 合法转义：补成双反斜杠
    s = re.sub(r'\\(?![\\/"bfnrtu])', r"\\\\", s)
    # \n \t \r \b \f 后紧跟字母（如 \neq、\theta、\right、\frac）按 LaTeX 处理
    s = re.sub(r"\\([bfnrt])(?=[A-Za-z])", r"\\\\\1", s)
    # \u 后面不是 4 位十六进制
    s = re.sub(r"\\u(?![0-9a-fA-F]{4})", r"\\\\u", s)
    # 尾逗号
    s = re.sub(r",\s*([\]}])", r"\1", s)
    return s


def _load_json_payload(raw: str):
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", cleaned, flags=re.S | re.I)
    candidates = []
    if fence:
        candidates.append(fence.group(1).strip())
    candidates.append(cleaned)
    # 截取数组 / 对象主体再试
    start = cleaned.find("[")
    end = cleaned.rfind("]")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        for attempt in (candidate, _repair_json_text(candidate)):
            if not attempt:
                continue
            try:
                return json.loads(attempt)
            except json.JSONDecodeError:
                continue
    return None


def _matching_brace(text: str, start: int) -> int:
    depth = 0
    in_string = False
    escape = False
    for idx in range(start, len(text)):
        ch = text[idx]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return idx
    return -1


def _scan_question_objects(text: str) -> list[Question]:
    """从截断/损坏的 JSON 文本里逐个抢救完整的题目对象。"""
    questions: list[Question] = []
    i = 0
    n = len(text)
    in_string = False
    escape = False
    while i < n:
        ch = text[i]
        if in_string:
            if escape:
                escape = False
            elif ch == "\\":
                escape = True
            elif ch == '"':
                in_string = False
            i += 1
            continue
        if ch == '"':
            in_string = True
            i += 1
            continue
        if ch == "{":
            end = _matching_brace(text, i)
            if end != -1:
                chunk = text[i : end + 1]
                obj = None
                for attempt in (chunk, _repair_json_text(chunk)):
                    try:
                        obj = json.loads(attempt)
                        break
                    except json.JSONDecodeError:
                        continue
                if isinstance(obj, dict):
                    question = _question_from_dict(obj)
                    if question is not None:
                        questions.append(question)
                        i = end + 1
                        continue
            i += 1
            continue
        i += 1
    return questions


def _salvage_questions(raw: str) -> list[Question]:
    for candidate in (raw, _repair_json_text(raw)):
        found = _scan_question_objects(candidate)
        if found:
            return found
    return []


def _parse_markdown_fallback(raw: str) -> list[Question]:
    """模型没按 JSON 输出时，按常见 Markdown 题号格式兜底。"""
    questions: list[Question] = []
    lines = raw.replace("\r\n", "\n").split("\n")
    current: dict | None = None
    mode: str | None = None

    def flush() -> None:
        nonlocal current
        if current and current.get("stem"):
            questions.append(
                Question(
                    type=normalize_type(current.get("type", ""), current.get("options", [])),
                    stem="\n".join(current["stem"]).strip(),
                    options=current.get("options", []),
                    answer="\n".join(current.get("answer", [])).strip(),
                    explanation="\n".join(current.get("explanation", [])).strip(),
                    knowledge_point="",
                    difficulty="",
                    source="",
                )
            )
        current = None

    for line in lines:
        stripped = line.strip()
        if not stripped:
            mode = None
            continue
        m = re.match(r"^(?:#{1,6}\s*)?(?:\*\*)?(?:第)?\s*(\d+)\s*[.、．)）]\s*(?:\*\*)?\s*(.+)$", stripped)
        if m and not re.match(r"^[A-H]\s*[.、．:：)）]", stripped):
            flush()
            current = {"stem": [m.group(2).replace("**", "").strip()], "options": [], "answer": [], "explanation": []}
            mode = "stem"
            continue
        if current is None:
            continue
        m_opt = re.match(r"^([A-H])\s*[.、．:：)）]\s*(.+)$", stripped)
        if m_opt:
            current["options"].append(f"{m_opt.group(1)}. {m_opt.group(2).strip()}")
            mode = "options"
            continue
        m_ans = re.match(r"^(?:答案|参考答案)\s*[:：]\s*(.+)$", stripped)
        if m_ans:
            current["answer"].append(m_ans.group(1).strip())
            mode = "answer"
            continue
        m_exp = re.match(r"^(?:解析|分析|详解)\s*[:：]\s*(.+)$", stripped)
        if m_exp:
            current["explanation"].append(m_exp.group(1).strip())
            mode = "explanation"
            continue
        m_type = re.match(r"^(?:题型|类型)\s*[:：]\s*(.+)$", stripped)
        if m_type:
            current["type"] = m_type.group(1).strip()
            continue
        if mode in ("stem", "answer", "explanation"):
            key = "stem" if mode == "stem" else mode
            current.setdefault(key, []).append(stripped)
    flush()
    return questions


def parse_questions(raw: str) -> list[Question]:
    """把 AI 返回的文本解析成题目列表；优先 JSON，其次 Markdown 兜底。"""
    if not raw or not raw.strip():
        raise QuestionParseError("AI 返回内容为空，请稍后重试")
    payload = _load_json_payload(raw)
    items: list | None = None
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("questions", "data", "items", "result"):
            value = payload.get(key)
            if isinstance(value, list):
                items = value
                break
        if items is None and payload.get("stem"):
            items = [payload]
    if items is not None:
        questions = [q for q in (_question_from_dict(i) for i in items if isinstance(i, dict)) if q]
        if questions:
            return questions
    # JSON 截断/局部损坏时，逐个抢救完整的题目对象
    salvaged = _salvage_questions(raw)
    if salvaged:
        return salvaged
    questions = _parse_markdown_fallback(raw)
    if questions:
        return questions
    snippet = raw.strip().replace("\n", " ")[:80]
    stripped = raw.strip()
    if stripped.startswith(("[", "{")) or "```" in stripped:
        raise QuestionParseError(
            f"AI 返回的题目 JSON 不完整或格式有误（可能输出被截断，请减少题目数量后重试）。返回片段：{snippet}"
        )
    raise QuestionParseError(f"无法从 AI 返回中解析出题目，请重试或更换模型。返回片段：{snippet}")
