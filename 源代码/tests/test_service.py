import json

import pytest

from app.core import service
from app.core.models import Chunk, Document, Question
from app.core.service import ServiceError, generate_questions
from app.core.exporter import export_set, set_to_markdown


def _doc():
    return Document(
        id="d1",
        name="高数.md",
        source_path="C:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=10,
        chunks=[Chunk(id="c001", title="极限", content="极限的定义")],
    )


def test_generate_requires_config(store):
    with pytest.raises(ServiceError, match="设置"):
        generate_questions(store, _doc(), mode="generate")


def test_generate_saves_question_set(store, monkeypatch):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    captured = {}

    def fake_chat(config, system, user, **kwargs):
        captured["config"] = config
        captured["user"] = user
        return json.dumps(
            [
                {
                    "type": "单选题",
                    "stem": "极限的定义是什么？",
                    "options": ["A. 选项一", "B. 选项二", "C. 选项三", "D. 选项四"],
                    "answer": "A",
                    "explanation": "依据定义",
                    "knowledge_point": "极限",
                    "difficulty": "简单",
                }
            ],
            ensure_ascii=False,
        )

    monkeypatch.setattr(service, "chat", fake_chat)
    qset = generate_questions(store, _doc(), mode="find", focus="极限", question_type="单选题", count=1, difficulty="简单")
    assert captured["config"].provider.id == "deepseek"
    assert "查找" in captured["user"] or "聚焦知识点：极限" in captured["user"]
    assert len(qset.questions) == 1
    assert qset.mode == "find" and qset.mode_label == "查找题目"
    assert qset.provider_name == "DeepSeek" and qset.model == "deepseek-chat"
    saved = store.list_sets()
    assert len(saved) == 1 and saved[0].id == qset.id


def test_missing_knowledge_point_is_filled_from_material(store, monkeypatch):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    doc = Document(
        id="d2",
        name="高数.md",
        source_path="C:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=30,
        chunks=[Chunk(id="c001", title="第一章 极限", content="极限的定义与性质，函数极限的描述性定义。")],
    )

    def fake_chat(config, system, user, **kwargs):
        return json.dumps(
            [
                {
                    "type": "单选题",
                    "stem": "关于极限的定义，下列说法正确的是？",
                    "options": ["A. 描述性定义", "B. 无关选项", "C. 无关选项", "D. 无关选项"],
                    "answer": "A",
                    "explanation": "极限的定义与性质：函数值无限接近某个常数。",
                }
            ],
            ensure_ascii=False,
        )

    monkeypatch.setattr(service, "chat", fake_chat)
    qset = generate_questions(store, doc, mode="generate", question_type="单选题", count=1)
    assert qset.questions[0].knowledge_point == "第一章 极限"


def test_generate_rejects_empty_document(store, monkeypatch):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    doc = _doc()
    doc.chunks = []
    with pytest.raises(ServiceError, match="知识点"):
        generate_questions(store, doc, mode="generate")


def _many_chunks(n=10):
    return Document(
        id="d-many",
        name="大学物理.md",
        source_path="C:/tmp/大学物理.md",
        added_at="2026-12-31 10:00",
        char_count=200,
        chunks=[
            Chunk(id=f"c{i:03d}", title=f"第{i}章 主题{i}", content=f"第{i}个知识点的正文内容。")
            for i in range(1, n + 1)
        ],
    )


def test_per_knowledge_point_generates_one_question_per_chunk_in_batches(store, monkeypatch):
    import re

    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    doc = _many_chunks(10)
    calls = []

    def fake_chat(config, system, user, **kwargs):
        calls.append(user)
        material = user.split("【知识点资料】")[-1]
        titles = re.findall(r"【([^】]+)】", material)
        questions = [
            {
                "type": "单选题",
                "stem": f"{title} 的题目",
                "options": ["A. 甲", "B. 乙", "C. 丙", "D. 丁"],
                "answer": "A",
                "explanation": "解析",
                "knowledge_point": title,
                "difficulty": "中等",
                "source": "AI原创" if i % 2 == 0 else "常见题型",
            }
            for i, title in enumerate(titles)
        ]
        return json.dumps(questions, ensure_ascii=False)

    monkeypatch.setattr(service, "chat", fake_chat)
    qset = generate_questions(
        store, doc, mode="mix", question_type="混合题型", per_knowledge_point=True
    )
    # 10 个知识点分两批（8 + 2）调用，每批严格对应各自知识点
    assert len(calls) == 2
    assert "每个知识点只出 1 道题" in calls[0] and "共 8 道题" in calls[0]
    assert "共 2 道题" in calls[1]
    assert "第9章 主题9" not in calls[0] and "第9章 主题9" in calls[1]
    assert "随机" in calls[0]
    assert len(qset.questions) == 10
    assert [q.knowledge_point for q in qset.questions] == [c.title for c in doc.chunks]
    assert qset.mode == "mix" and qset.mode_label == "混合出题"

    # 再次请求：命中生成缓存，不再调用 API
    again = generate_questions(
        store, doc, mode="mix", question_type="混合题型", per_knowledge_point=True
    )
    assert len(calls) == 2
    assert again.from_cache is True and again.id == qset.id

    # 聚焦知识点只对命中的知识点出题
    focused = generate_questions(
        store, doc, mode="generate", focus="第2章 主题2", per_knowledge_point=True
    )
    assert len(calls) == 3
    assert "共 1 道题" in calls[-1]
    assert len(focused.questions) == 1
    assert focused.questions[0].knowledge_point == "第2章 主题2"


def test_per_knowledge_point_fills_missing_kp_with_chunk_title(store, monkeypatch):
    store.save_provider_config("deepseek", "deepseek-chat", "sk-test")
    doc = Document(
        id="d-kp",
        name="高数.md",
        source_path="C:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=30,
        chunks=[
            Chunk(id="c1", title="第一章 极限", content="极限的定义"),
            Chunk(id="c2", title="第二章 导数", content="导数的定义"),
        ],
    )

    def fake_chat(config, system, user, **kwargs):
        return json.dumps(
            [
                {"type": "简答题", "stem": "题一", "options": [], "answer": "答一", "explanation": "解一"},
                {"type": "简答题", "stem": "题二", "options": [], "answer": "答二", "explanation": "解二"},
            ],
            ensure_ascii=False,
        )

    monkeypatch.setattr(service, "chat", fake_chat)
    qset = generate_questions(store, doc, mode="generate", per_knowledge_point=True)
    assert [q.knowledge_point for q in qset.questions] == ["第一章 极限", "第二章 导数"]


def test_markdown_export(store, tmp_path):
    from app.core.models import QuestionSet

    qset = QuestionSet(
        id="s1",
        doc_id="d1",
        doc_name="高数.md",
        mode="generate",
        created_at="2026-12-31 10:01",
        provider_name="DeepSeek",
        model="deepseek-chat",
        questions=[
            Question(type="单选题", stem="题干一", options=["A. 1", "B. 2"], answer="A", explanation="解析", knowledge_point="极限")
        ],
    )
    md = set_to_markdown(qset)
    assert "# 高数.md · AI 出题" in md
    assert "题干一" in md and "**答案**：A" in md and "极限" in md
    path = export_set(qset, tmp_path / "exports")
    assert path.exists() and path.read_text(encoding="utf-8") == md
