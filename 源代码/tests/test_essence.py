from app.core.essence import build_essence, suggest_knowledge_point
from app.core.models import Chunk, Document, Question

_NOISE_PREFIX = (
    "E = mc2 hv H+ B·dl 广州大学 大学物理IIIA 总复习 复习导航 第一章 质点运动学 第二章 牛顿定律 "
    "第三章 动量守恒 第四章 能量守恒 第五章 刚体转动 第六章 静电场 第七章 恒定磁场 "
) * 6


def _doc():
    return Document(
        id="d1",
        name="大学物理IIIA-期末总复习.pdf",
        source_path="C:/tmp/大学物理IIIA-期末总复习.pdf",
        added_at="2026-12-31 10:00",
        char_count=800,
        chunks=[
            Chunk(
                id="c001",
                title="",
                content="19-2 关于原子核外电子排布，下列说法正确的是（A）钕（B）钯（C）钨（D）铁。答案：A。",
            ),
            Chunk(
                id="c002",
                title="",
                content=(
                    _NOISE_PREFIX
                    + "德布罗意波长公式：λ = h/(mv) = h/p，其中 p 为动量；非相对论情形下 p = mv，故 λ = h/(mv)。"
                    + " 19-3 康普顿散射中散射光波长变长 1.2 倍，则散射光子能量 ε 与反冲电子动能 EK 之比 ε/EK 为（A）2；（B）3；（C）4；（D）5。"
                ),
            ),
        ],
    )


def _question():
    return Question(
        type="单选题",
        stem="一个质量为 m、速率为 v 的实物粒子，其德布罗意波长为（h 为普朗克常量）（ ）。",
        options=["A. λ = h/(mv)", "B. λ = mv/h", "C. λ = h/(mv²)", "D. λ = 2πh/(mv)"],
        answer="A",
        explanation="德布罗意关系为 λ = h/p，非相对论情形下 p = mv，故 λ = h/(mv)。",
        knowledge_point="德布罗意波长公式",
        difficulty="简单",
    )


def test_essence_picks_relevant_chunk_and_centers_on_knowledge_point():
    essence = build_essence(_question(), _doc())
    assert essence["title"] == "德布罗意波长公式"
    assert "德布罗意" in essence["excerpt"]
    assert "λ = h/(mv)" in essence["excerpt"]
    # 不能截到无关的原子核外电子排布或大段复习导航
    assert "钕" not in essence["excerpt"]
    assert "E = mc2" not in essence["excerpt"]
    assert len(essence["excerpt"]) <= 240


def test_no_forced_excerpt_when_document_has_no_relevant_knowledge():
    unrelated_doc = Document(
        id="d9",
        name="高数.md",
        source_path="C:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=50,
        chunks=[Chunk(id="c1", title="第一章 极限", content="极限的定义：函数值无限接近某个常数。")],
    )
    essence = build_essence(_question(), unrelated_doc)
    assert essence["excerpt"] == ""
    assert essence["doc_title"] == ""
    assert essence["explanation"]  # 仍展示题目自身解析
    assert suggest_knowledge_point(_question(), unrelated_doc) == ""


def test_suggest_knowledge_point_returns_matching_chunk_title():
    doc = Document(
        id="d2",
        name="高数.md",
        source_path="C:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=30,
        chunks=[Chunk(id="c1", title="第一章 极限", content="极限的定义与性质，函数极限的描述性定义。")],
    )
    question = Question(
        type="单选题",
        stem="关于极限的定义，下列说法正确的是？",
        options=["A. 描述性定义", "B. 无关选项"],
        answer="A",
        explanation="极限的定义与性质：函数值无限接近常数。",
    )
    assert suggest_knowledge_point(question, doc) == "第一章 极限"


def test_judgement_like_similar_kp_still_matches():
    question = _question()
    question.knowledge_point = "德布罗意关系"
    essence = build_essence(question, _doc())
    assert "德布罗意" in essence["excerpt"]


def test_generic_fragment_titles_are_not_used_as_knowledge_point():
    doc = Document(
        id="d3",
        name="片段.md",
        source_path="C:/tmp/片段.md",
        added_at="2026-12-31 10:00",
        char_count=20,
        chunks=[Chunk(id="c1", title="片段 1", content="极限的定义与性质。")],
    )
    assert suggest_knowledge_point(Question(stem="什么是极限", explanation="极限的定义与性质"), doc) == ""
