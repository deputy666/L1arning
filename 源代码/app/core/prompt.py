"""提示词构造：AI 出题 / 查找题目 / 混合出题 / 每个知识点一道题。"""

from __future__ import annotations

import re

from .models import Chunk

MODE_GENERATE = "generate"
MODE_FIND = "find"
MODE_MIX = "mix"

QUESTION_TYPE_OPTIONS = ("混合题型", "单选题", "多选题", "填空题", "判断题", "简答题", "计算题")
DIFFICULTY_OPTIONS = ("简单", "中等", "较难", "不限")

DEFAULT_MATERIAL_CHARS = 5000
_GENERIC_TITLE_RE = re.compile(r"^(?:片段|知识点)?\s*\d+$")

_JSON_SCHEMA = """严格输出一个 JSON 数组，不要输出 Markdown 代码块、解释或任何多余文字。
数组每个元素格式如下：
{
  "type": "单选题 | 多选题 | 填空题 | 判断题 | 简答题 | 计算题",
  "stem": "题干",
  "options": ["A. 选项内容", "B. 选项内容", "C. 选项内容", "D. 选项内容"],
  "answer": "参考答案，选择题写选项字母如 B 或 ABC",
  "explanation": "简短解析，说明为什么（必须与知识点对应并给出依据）",
  "knowledge_point": "本题直接考查的核心知识点或公式/定理名称（必填）",
  "difficulty": "简单 | 中等 | 较难",
  "source": "来源（AI 原创题填“AI原创”；查找题填“常见题型”或留空，不确定时不编造）"
}
规则：
- 填空题、判断题、简答题、计算题的 options 必须是空数组 []；
- 单选题提供 4 个选项，多选题提供 4 个及以上选项；
- answer 必须有确定答案，不能写“略”；
- 每道题必须填写 knowledge_point，且必须与题干、答案、解析直接对应；禁止填写与答案无关、牵强或资料中不存在的知识点；
- knowledge_point 必须优先从【资料知识点目录】中选择最相关的一项；若目录为空或没有合适项，则使用资料原文中明确出现的概念/公式/定理名称，宁缺毋滥；
- explanation 必须说明答案依据，并与 knowledge_point 对应；
- 全部使用中文；公式用纯文本或 Unicode 符号（如 λ、Δx、x²）书写；
- JSON 字符串内严禁出现未转义的反斜杠或 LaTeX 命令（如 \\lambda、\\frac、\\( \\)），否则会导致解析失败；"""

_RANDOM_TYPE_HINT = "若题型要求为“混合题型”，每道题请从 单选题/多选题/填空题/判断题/简答题/计算题 中独立随机选择，避免所有题都是同一种题型。"


def _knowledge_catalog(chunks: list[Chunk]) -> list[str]:
    titles: list[str] = []
    for chunk in chunks:
        title = re.sub(r"^#{1,6}\s*", "", (chunk.title or "").strip()).strip()
        if not title or _GENERIC_TITLE_RE.match(title):
            continue
        if title not in titles:
            titles.append(title)
        if len(titles) >= 40:
            break
    return titles


def format_material(chunks: list[Chunk], max_chars: int = DEFAULT_MATERIAL_CHARS) -> str:
    parts: list[str] = []
    left = max_chars
    for idx, chunk in enumerate(chunks, start=1):
        if left <= 0:
            break
        title = chunk.title.strip() or f"片段 {idx}"
        content = chunk.content.strip()
        entry = f"【{title}】\n{content}"
        if len(entry) > left:
            entry = entry[:left]
        parts.append(entry)
        left -= len(entry)
    return "\n\n".join(parts)


def _full_material_chars(chunks: list[Chunk]) -> int:
    return sum(len(c.title.strip()) + len(c.content.strip()) + 8 for c in chunks) + 50


def build_prompt(
    *,
    mode: str,
    doc_name: str,
    chunks: list[Chunk],
    focus: str = "",
    question_type: str = "混合题型",
    count: int = 5,
    difficulty: str = "不限",
    max_material_chars: int = DEFAULT_MATERIAL_CHARS,
    per_knowledge_point: bool = False,
) -> tuple[str, str]:
    # 每个知识点一道题时不能截断知识点，否则会出现漏题
    limit = max(max_material_chars, _full_material_chars(chunks)) if per_knowledge_point else max_material_chars
    material = format_material(chunks, max_chars=limit)
    focus_text = focus.strip() or "（未指定，覆盖整份资料的重点）"
    catalog = _knowledge_catalog(chunks)
    catalog_block = ""
    if catalog:
        catalog_block = "\n\n【资料知识点目录】\n" + "\n".join(f"- {title}" for title in catalog)

    if mode == MODE_FIND:
        system = (
            "你是一名大学期末复习命题助手，擅长根据知识点整理与该知识点对应的经典试题。"
            "请围绕给定知识点，查找或整理期末考试、教材习题中常见的对应题目，并给出准确答案与解析。"
            "每道题必须给出与答案直接对应的 knowledge_point，禁止编造或硬套无关知识点。"
            "不得编造具体学校、年份等来源信息，不确定来源时 source 留空或写“常见题型”。\n" + _JSON_SCHEMA
        )
    elif mode == MODE_MIX:
        system = (
            "你是一名大学期末复习命题助手，既能依据知识点原创试题，也能整理教材与期末考试中的常见对应题目。"
            "出题时请混合两种来源：一部分为 AI 原创题，一部分为查找整理的常见对应题；"
            "题目必须紧扣资料中的概念、公式与结论，不得超出资料范围随意发挥；"
            "每道题必须给出与答案直接对应的 knowledge_point，禁止编造或硬套无关知识点；"
            "查找题不得编造具体学校、年份等来源信息。\n" + _JSON_SCHEMA
        )
    else:
        system = (
            "你是一名大学期末复习命题助手，擅长依据给定知识点资料编写高质量试题。"
            "命题必须紧扣资料中的概念、公式与结论，不得超出资料范围随意发挥；"
            "每道题必须给出与答案直接对应的 knowledge_point，禁止编造或硬套无关知识点。\n" + _JSON_SCHEMA
        )

    if per_knowledge_point:
        n = len(chunks) or count
        # 混合出题时每道题都随机题型（不沿用下拉里指定的单一题型）
        random_type = question_type == "混合题型" or mode == MODE_MIX
        type_text = "混合题型（每道题独立随机选择题型）" if mode == MODE_MIX else question_type
        task = (
            f"资料《{doc_name}》中给出了 {n} 个知识点（每个【标题】下是一个独立知识点）。\n"
            f"请严格做到：每个知识点只出 1 道题，共 {n} 道题；题目顺序与知识点顺序一一对应，不得遗漏或合并知识点。\n"
            f"每道题的 knowledge_point 必须填写对应知识点的标题；若标题是无意义的“片段 N”，"
            "则从该知识点正文中提取核心概念/公式/定理名作为 knowledge_point。\n"
            f"聚焦知识点：{focus_text}\n"
            f"题型要求：{type_text}\n"
            f"难度要求：{difficulty}\n"
        )
        if random_type:
            task += _RANDOM_TYPE_HINT + "\n"
        if mode == MODE_MIX:
            task += (
                "题目来源混合：每道题独立随机采用「AI 原创」或「查找对应题目」，"
                "source 标注为“AI原创”或“常见题型”。\n"
            )
        elif mode == MODE_FIND:
            task += "题目来源：查找对应题目（期末/教材常见题），source 不确定时写“常见题型”。\n"
        else:
            task += "题目来源：AI 原创，source 填“AI原创”。\n"
    elif mode == MODE_MIX:
        type_hint = f"\n{_RANDOM_TYPE_HINT}" if question_type == "混合题型" else ""
        task = (
            f"请基于资料《{doc_name}》中的知识点，出 {count} 道期末复习题。\n"
            f"题目来源为混合：AI 原创题目与查找对应题目一起，每道题独立随机取一种，"
            "source 分别填“AI原创”或“常见题型”。\n"
            f"聚焦知识点：{focus_text}\n"
            f"题型要求：{question_type}\n"
            f"难度要求：{difficulty}"
            + type_hint
            + "\n题目之间尽量覆盖不同知识点与不同来源，避免重复考同一点；"
            "每道题的 knowledge_point 必须与资料中对应的概念/公式一致，与答案无关的知识点不要填写。"
        )
    elif mode == MODE_FIND:
        task = (
            f"请针对资料《{doc_name}》中的知识点，查找并整理 {count} 道对应题目。\n"
            f"聚焦知识点：{focus_text}\n"
            f"题型要求：{question_type}\n"
            f"难度要求：{difficulty}\n"
            "优先覆盖资料中明确出现的知识点，可补充该学科通用的经典考法；"
            "每道题的 knowledge_point 必须与资料中对应的概念/公式一致，与答案无关的知识点不要填写。"
        )
    else:
        task = (
            f"请基于资料《{doc_name}》中的知识点，原创 {count} 道期末复习题。\n"
            f"聚焦知识点：{focus_text}\n"
            f"题型要求：{question_type}\n"
            f"难度要求：{difficulty}\n"
            "题目之间尽量覆盖不同知识点，避免重复考同一点；"
            "每道题的 knowledge_point 必须与资料中对应的概念/公式一致，与答案无关的知识点不要填写。"
        )

    user = f"{task}{catalog_block}\n\n【知识点资料】\n{material}"
    return system, user
