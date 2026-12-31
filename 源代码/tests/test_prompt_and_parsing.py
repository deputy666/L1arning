import json

import pytest

from app.core.models import Chunk
from app.core.parsing import QuestionParseError, normalize_type, parse_questions
from app.core.prompt import MODE_FIND, MODE_GENERATE, MODE_MIX, build_prompt


def _chunks():
    return [Chunk(id="c001", title="极限", content="极限的定义与性质"), Chunk(id="c002", title="导数", content="导数的几何意义")]


def test_generate_prompt_contains_material_and_params():
    system, user = build_prompt(
        mode=MODE_GENERATE,
        doc_name="高数.md",
        chunks=_chunks(),
        focus="极限",
        question_type="单选题",
        count=3,
        difficulty="中等",
    )
    assert "JSON" in system
    for text in ("极限的定义与性质", "导数的几何意义", "高数.md", "单选题", "中等", "3 道", "极限"):
        assert text in user


def test_prompt_includes_knowledge_catalog_and_strict_kp_rules():
    chunks = [
        Chunk(id="c1", title="第一章 极限", content="极限的定义与性质"),
        Chunk(id="c2", title="片段 1", content="无关片段内容"),
        Chunk(id="c3", title="第二章 导数", content="导数的几何意义"),
    ]
    system, user = build_prompt(mode=MODE_GENERATE, doc_name="高数.md", chunks=chunks, count=2)
    catalog_part = user.split("【知识点资料】")[0]
    assert "【资料知识点目录】" in catalog_part
    assert "- 第一章 极限" in catalog_part and "- 第二章 导数" in catalog_part
    assert "片段 1" not in catalog_part
    assert "禁止填写与答案无关" in system
    assert "knowledge_point 必须优先从【资料知识点目录】中选择" in system


def test_find_prompt_uses_find_instructions():
    system, user = build_prompt(mode=MODE_FIND, doc_name="高数.md", chunks=_chunks(), count=2)
    assert "查找" in system
    assert "2 道" in user


def test_mixed_prompt_combines_original_and_find():
    system, user = build_prompt(mode=MODE_MIX, doc_name="高数.md", chunks=_chunks(), count=4)
    assert "AI 原创" in system and "查找" in system
    assert "混合" in user and "随机" in user
    assert "4 道" in user


def test_per_knowledge_point_prompt_requires_one_question_each():
    chunks = [
        Chunk(id="c1", title="第一章 极限", content="极限的定义与性质"),
        Chunk(id="c2", title="第二章 导数", content="导数的几何意义"),
        Chunk(id="c3", title="第三章 积分", content="定积分的定义"),
    ]
    system, user = build_prompt(
        mode=MODE_MIX,
        doc_name="高数.md",
        chunks=chunks,
        question_type="混合题型",
        count=3,
        per_knowledge_point=True,
    )
    assert "每个知识点只出 1 道题" in user
    assert "共 3 道题" in user
    assert "随机" in user and "混合" in user
    assert "AI原创" in user and "常见题型" in user
    for chunk in chunks:
        assert chunk.title in user and chunk.content in user


def test_per_knowledge_point_prompt_keeps_full_chunk_content():
    chunks = [Chunk(id="c1", title="长知识点", content="字" * 6000 + "末尾标记")]
    _, user = build_prompt(
        mode=MODE_GENERATE,
        doc_name="d",
        chunks=chunks,
        count=1,
        per_knowledge_point=True,
    )
    assert "末尾标记" in user


def test_mixed_source_per_knowledge_point_randomizes_type_even_if_type_selected():
    _, user = build_prompt(
        mode=MODE_MIX,
        doc_name="高数.md",
        chunks=[Chunk(id="c1", title="极限", content="极限定义")],
        question_type="单选题",
        per_knowledge_point=True,
        count=1,
    )
    assert "每道题独立随机选择题型" in user
    assert "随机" in user and "混合" in user


def test_material_truncated_to_budget():
    chunks = [Chunk(id="c1", title="T", content="字" * 5000)]
    _, user = build_prompt(mode=MODE_GENERATE, doc_name="d", chunks=chunks, max_material_chars=300)
    assert user.count("字") <= 300 + 100


def test_parse_plain_json_array():
    raw = json.dumps(
        [
            {
                "type": "单选题",
                "stem": "1+1=?",
                "options": ["2", "3", "4", "5"],
                "answer": "A",
                "explanation": "基础加法",
                "knowledge_point": "加法",
                "difficulty": "简单",
            },
            {"type": "判断", "stem": "地球是圆的", "options": [], "answer": ["对"], "explanation": "常识"},
        ],
        ensure_ascii=False,
    )
    questions = parse_questions(raw)
    assert len(questions) == 2
    assert questions[0].options == ["A. 2", "B. 3", "C. 4", "D. 5"]
    assert questions[0].type == "单选题"
    assert questions[1].type == "判断题"
    assert questions[1].answer == "对"


def test_parse_fenced_json_and_dict_wrapper():
    payload = {"questions": [{"type": "多选", "stem": "选择偶数", "options": ["1", "2", "4"], "answer": ["B", "C"]}]}
    raw = "以下是题目：\n```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
    questions = parse_questions(raw)
    assert len(questions) == 1
    assert questions[0].type == "多选题"
    assert questions[0].answer == "BC"


def test_parse_markdown_fallback():
    raw = (
        "1. 下列说法正确的是\n"
        "A. 加速度是速度的变化率\n"
        "B. 力是维持运动的原因\n"
        "答案：A\n"
        "解析：加速度定义为单位时间速度变化量。"
    )
    questions = parse_questions(raw)
    assert len(questions) == 1
    q = questions[0]
    assert q.stem.startswith("下列说法")
    assert q.options == ["A. 加速度是速度的变化率", "B. 力是维持运动的原因"]
    assert q.answer == "A"
    assert "速度变化量" in q.explanation


def test_parse_json_with_latex_backslash_escapes():
    raw = (
        r'[{"type": "单选题", "stem": "某黑体温度由300K升高到600K，峰值波长 \\lambda_m 与 \\theta 的关系是（  ）。", '
        r'"options": ["A. 变大", "B. 变小", "C. 不变", "D. 无法确定"], "answer": "B", '
        r'"explanation": "由维恩位移定律 \\lambda_m T = b 可知。"}]'
    )
    questions = parse_questions(raw)
    assert len(questions) == 1
    assert r"\lambda_m" in questions[0].stem
    assert r"\theta" in questions[0].stem
    assert r"\lambda_m" in questions[0].explanation
    assert questions[0].options == ["A. 变大", "B. 变小", "C. 不变", "D. 无法确定"]


def test_parse_truncated_json_salvages_complete_questions():
    raw = (
        '[{"type": "单选题", "stem": "题一", "options": ["A. 1", "B. 2"], "answer": "A", '
        '"explanation": "解析一"}, '
        '{"type": "单选题", "stem": "题二", "options": ["A. 1", "B. 2"], "answer": "B"}, '
        '{"type": "单选题", "stem": "题三被截断", "options": ["A. 1'
    )
    questions = parse_questions(raw)
    assert [q.stem for q in questions] == ["题一", "题二"]
    assert questions[0].answer == "A"


def test_parse_json_with_raw_newlines_and_trailing_comma():
    raw = '[{"type": "简答题", "stem": "第一行\n第二行", "options": [], "answer": "要点", },]'
    questions = parse_questions(raw)
    assert len(questions) == 1
    assert "第一行" in questions[0].stem and "第二行" in questions[0].stem
    assert questions[0].type == "简答题"


def test_parse_truncated_garbage_gives_truncation_hint():
    with pytest.raises(QuestionParseError, match="不完整|截断"):
        parse_questions('[{"type": "单选题", "stem": "只有一半')


def test_parse_empty_or_garbage_raises():
    with pytest.raises(QuestionParseError):
        parse_questions("")
    with pytest.raises(QuestionParseError):
        parse_questions("今天天气不错，没有题目")


def test_normalize_type():
    assert normalize_type("single_choice", []) == "单选题"
    assert normalize_type("多选", []) == "多选题"
    assert normalize_type("", ["A. 1", "B. 2"]) == "单选题"
    assert normalize_type("", []) == "简答题"
