"""缓存命中率验收：覆盖重复提问、相近问法、不同答题流程、错题重刷四类场景。

运行：pytest -q -s tests/test_cache_scenarios.py
统计口径：cache.stats() 记录的「缓存查询命中 / 未命中」次数；首次真正调用 API 记 1 次未命中，
之后同类请求命中生成缓存或精华知识点缓存；错题重刷全部走本地缓存（0 次 API 调用）。
"""

from __future__ import annotations

import json
import re

from app.core import service
from app.core.cache import canonical_focus
from app.core.models import Chunk, Document
from app.core.quiz import QuizItem, QuizSession
from app.core.store import Store

_BASE_QUESTIONS = [
    {
        "type": "单选题",
        "stem": "关于牛顿第二定律，下列说法正确的是？",
        "options": ["A. F=ma", "B. F=m/a", "C. a=Fm", "D. F=ma²"],
        "answer": "A",
        "explanation": "牛顿第二定律 F=ma。",
        "knowledge_point": "牛顿第二定律",
        "difficulty": "中等",
    },
    {
        "type": "多选题",
        "stem": "下列属于电磁学基本定律的有？",
        "options": ["A. 法拉第电磁感应定律", "B. 牛顿第二定律", "C. 安培环路定理", "D. 维恩位移定律"],
        "answer": "AC",
        "explanation": "法拉第电磁感应定律与安培环路定理属于电磁学。",
        "knowledge_point": "电磁感应",
        "difficulty": "中等",
    },
    {
        "type": "判断题",
        "stem": "黑体辐射峰值波长随温度升高而变短。",
        "options": [],
        "answer": "正确",
        "explanation": "由维恩位移定律 λmT=b 可知温度升高峰值波长变短。",
        "knowledge_point": "维恩位移定律",
        "difficulty": "简单",
    },
    {
        "type": "填空题",
        "stem": "维恩位移定律表达式为 λm T = ______。",
        "options": [],
        "answer": "b（常数）",
        "explanation": "常数 b≈2.898×10⁻³ m·K。",
        "knowledge_point": "维恩位移定律",
        "difficulty": "简单",
    },
    {
        "type": "简答题",
        "stem": "简述牛顿第二定律的内容。",
        "options": [],
        "answer": "物体加速度与合外力成正比、与质量成反比，方向与合外力相同。",
        "explanation": "F=ma。",
        "knowledge_point": "牛顿第二定律",
        "difficulty": "中等",
    },
]


def _make_store(root):
    store = Store(root / "data")
    store.save_provider_config("deepseek", "deepseek-flash", "sk-test")
    doc = store.add_document(
        Document(
            id="d1",
            name="大学物理期末重点.md",
            source_path="C:/复习/大学物理期末重点.md",
            added_at="2026-12-31 10:00",
            char_count=160,
            chunks=[
                Chunk(id="c001", title="第一章 力学", content="牛顿第二定律：物体的加速度与合外力成正比，与质量成反比，F=ma。"),
                Chunk(id="c002", title="第二章 热学", content="黑体辐射：维恩位移定律 λm T = b，温度升高时辐射峰值波长变短。"),
                Chunk(id="c003", title="第三章 电磁学", content="法拉第电磁感应定律：感应电动势与磁通量变化率成正比；安培环路定理描述磁场与电流关系。"),
            ],
        )
    )
    return store, doc


def _install_fake_chat(monkeypatch):
    calls = {"count": 0}

    def fake_chat(config, system, user, **kwargs):
        calls["count"] += 1
        match = re.search(r"(\d+)\s*道", user)
        n = int(match.group(1)) if match else 5
        questions = []
        for i in range(n):
            item = dict(_BASE_QUESTIONS[i % len(_BASE_QUESTIONS)])
            item["stem"] = f"{item['stem']}（{i + 1}）"
            questions.append(item)
        return json.dumps(questions, ensure_ascii=False)

    monkeypatch.setattr(service, "chat", fake_chat)
    return calls


def _rate(store: Store) -> tuple[float, dict]:
    stats = store.cache.stats()
    return stats["hit_rate"], stats


def test_cache_hit_rate_stays_above_95_across_scenarios(tmp_path, monkeypatch):
    results: list[tuple[str, dict, int]] = []

    # ---------- 场景 1：重复提问（同样参数连续生成 30 次） ----------
    store, doc = _make_store(tmp_path / "repeat")
    calls = _install_fake_chat(monkeypatch)
    store.cache.reset_stats()
    params = dict(mode="generate", question_type="单选题", count=5, difficulty="中等")
    for _ in range(30):
        service.generate_questions(store, doc, focus="第一章 牛顿第二定律", **params)
    rate, stats = _rate(store)
    assert calls["count"] == 1
    assert rate >= 0.95
    results.append(("重复提问", stats, calls["count"]))

    # ---------- 场景 2：相近问法（空格、标点、中文/阿拉伯章节号、词序） ----------
    store, doc = _make_store(tmp_path / "similar")
    calls = _install_fake_chat(monkeypatch)
    store.cache.reset_stats()
    variants = [
        "第一章 牛顿第二定律",
        "第1章：牛顿第二定律。",
        "第 1 章 牛顿第二定律",
        "第1章牛顿第二定律",
        "牛顿第二定律 第一章",
        "第1章；牛顿第二定律",
        "第一章，牛顿第二定律！",
        " 第 1 章：牛顿第二定律 ",
    ]
    assert len({canonical_focus(v) for v in variants}) == 1
    for i in range(30):
        service.generate_questions(store, doc, focus=variants[i % len(variants)], **params)
    rate, stats = _rate(store)
    assert calls["count"] == 1
    assert rate >= 0.95
    results.append(("相近问法", stats, calls["count"]))

    # ---------- 场景 3：不同答题流程（作答、翻页回看、精华知识点、错题加入） ----------
    store, doc = _make_store(tmp_path / "flow")
    calls = _install_fake_chat(monkeypatch)
    store.cache.reset_stats()
    qset = service.generate_questions(store, doc, mode="generate", question_type="混合题型", count=5, difficulty="中等")
    items = [
        QuizItem(question=q, doc_id=doc.id, doc_name=doc.name, source_set_id=qset.id)
        for q in qset.questions
    ]
    session = QuizSession(items, store)
    for index in range(session.total):
        if session.auto_checkable():
            if index < 2:
                for correct_index in session.correct_indices():
                    session.toggle_option(correct_index)
            else:
                wrong_choices = [i for i in range(len(session.options())) if i not in session.correct_indices()]
                session.toggle_option(wrong_choices[0])
            session.submit()
        else:
            session.reveal_answer()
            session.self_assess(index < 2)
        if session.current_state().is_correct is False:
            session.add_current_to_mistakes()
        session.essence()  # 答题完成后展示精华知识点（读取缓存）
        session.go_next()
    for _round in range(5):  # 反复回看、上一题/下一题切换
        session.go_to(0)
        for _ in range(session.total):
            session.essence()
            if not session.go_next():
                break
    rate, stats = _rate(store)
    assert calls["count"] == 1
    assert rate >= 0.95
    assert len(store.list_mistakes()) == 3
    results.append(("不同答题流程", stats, calls["count"]))

    # ---------- 场景 4：错题重刷（本地题库 + 缓存，多轮重做，零 API 调用） ----------
    store, doc = _make_store(tmp_path / "mistakes")
    calls = _install_fake_chat(monkeypatch)
    qset = service.generate_questions(store, doc, mode="generate", question_type="混合题型", count=5, difficulty="中等")
    setup = QuizSession(
        [QuizItem(question=q, doc_id=doc.id, doc_name=doc.name, source_set_id=qset.id) for q in qset.questions],
        store,
    )
    for _ in range(setup.total):
        if setup.auto_checkable():
            wrong_choices = [i for i in range(len(setup.options())) if i not in setup.correct_indices()]
            setup.toggle_option(wrong_choices[0])
            setup.submit()
        else:
            setup.reveal_answer()
            setup.self_assess(False)
        if setup.current_state().is_correct is False:
            setup.add_current_to_mistakes()
        setup.go_next()
    mistakes = store.list_mistakes()
    assert len(mistakes) == 5
    store.cache.reset_stats()
    for _round in range(5):  # 错题重刷 5 轮
        practice = QuizSession(
            [
                QuizItem(question=m.question, doc_id=m.doc_id, doc_name=m.doc_name, mistake_id=m.id)
                for m in mistakes
            ],
            store,
        )
        for _ in range(practice.total):
            practice.essence()
            if practice.auto_checkable():
                for correct_index in practice.correct_indices():
                    practice.toggle_option(correct_index)
                practice.submit()
            else:
                practice.reveal_answer()
                practice.self_assess(True)
            practice.essence()
            practice.go_next()
    rate, stats = _rate(store)
    assert calls["count"] == 1  # 仅初始生成一次；重刷全程不再调用 API
    assert rate >= 0.95
    results.append(("错题重刷", stats, calls["count"]))

    # ---------- 汇总 ----------
    total_hits = sum(item[1]["hits"] for item in results)
    total_misses = sum(item[1]["misses"] for item in results)
    overall = total_hits / (total_hits + total_misses)
    assert overall >= 0.95

    print("\n[缓存命中率验收结果]")
    print(f"{'场景':<10}{'命中':>6}{'未命中':>8}{'命中率':>10}{'API调用':>9}")
    for name, stats, api_calls in results:
        print(f"{name:<10}{stats['hits']:>6}{stats['misses']:>8}{stats['hit_rate'] * 100:>9.2f}%{api_calls:>9}")
    print(f"{'合计':<10}{total_hits:>6}{total_misses:>8}{overall * 100:>9.2f}%")
