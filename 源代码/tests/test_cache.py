import json

import pytest

from app.core import service
from app.core.cache import (
    AppCache,
    canonical_focus,
    doc_fingerprint,
    make_generation_key,
    question_fingerprint,
)
from app.core.essence import get_essence, prime_essence
from app.core.models import ApiConfig, Chunk, Document, Question, QuestionSet
from app.core.providers import get_provider
from app.core.store import Store


def _config(provider_id="deepseek", model="deepseek-flash"):
    return ApiConfig(provider=get_provider(provider_id), model=model, api_key="sk-test")


def _doc(content="极限的定义与性质。", doc_id="d1"):
    return Document(
        id=doc_id,
        name="高数.md",
        source_path="C:/tmp/高数.md",
        added_at="2026-12-31 10:00",
        char_count=len(content),
        chunks=[Chunk(id="c001", title="第一章 极限", content=content)],
    )


def _qset(n=2):
    questions = [
        Question(
            type="单选题",
            stem=f"题目 {i}",
            options=["A. 甲", "B. 乙", "C. 丙", "D. 丁"],
            answer="A",
            explanation="解析",
            knowledge_point="极限",
        )
        for i in range(1, n + 1)
    ]
    return QuestionSet(
        id="s1",
        doc_id="d1",
        doc_name="高数.md",
        mode="generate",
        created_at="2026-12-31 10:00",
        provider_name="DeepSeek",
        model="deepseek-flash",
        questions=questions,
    )


def test_canonical_focus_normalizes_similar_phrasings():
    variants = [
        "第三章 极限",
        "第3章：极限。",
        "第 3 章 极限",
        "第3章极限",
        "极限 第三章",
        "第3章；极限",
        "第3章 极限",
        " 第 3 章：极限！ ",
    ]
    canon = {canonical_focus(v) for v in variants}
    assert len(canon) == 1
    assert canonical_focus("") == ""
    assert canonical_focus("第三章 极限") != canonical_focus("第四章 暴涨")


def test_generation_key_similar_queries_hit_same_key():
    doc = _doc()
    cfg = _config()
    base = dict(mode="generate", question_type="单选题", count=5, difficulty="中等")
    key = make_generation_key(cfg, doc, focus="第三章 极限", **base)
    assert make_generation_key(cfg, doc, focus="第3章：极限。", **base) == key
    assert make_generation_key(cfg, doc, focus=" 极限 第三章 ", **base) == key
    # 参数 / 模型 / 文档内容变化应失效
    assert make_generation_key(cfg, doc, focus="第三章 极限", **{**base, "count": 6}) != key
    assert make_generation_key(cfg, doc, focus="第三章 极限", **{**base, "mode": "find"}) != key
    # 「每个知识点一道题」与普通出题缓存互不混用
    assert make_generation_key(cfg, doc, focus="第三章 极限", **{**base, "per_knowledge_point": True}) != key
    assert make_generation_key(_config(model="deepseek-v4-pro"), doc, focus="第三章 极限", **base) != key
    assert make_generation_key(cfg, _doc("极限的定义与性质（修订）。", "d1"), focus="第三章 极限", **base) != key
    # 同一份净化内容、不同文档 id 可继续命中
    assert make_generation_key(cfg, _doc("极限的定义与性质。", "d2"), focus="第三章 极限", **base) == key


def test_question_fingerprint_stable_and_content_sensitive():
    q1, q2 = _qset(2).questions
    assert question_fingerprint(q1) == question_fingerprint(q1)
    assert question_fingerprint(q1) != question_fingerprint(q2)


def test_cache_persistence_lru_and_no_secret(tmp_path):
    cache_path = tmp_path / "cache.json"
    cache = AppCache(cache_path, max_generation=2, max_essence=1)
    assert cache.get_generation("missing") is None
    assert cache.misses == 1 and cache.hits == 0
    cache.put_generation("k1", _qset(1))
    cache.put_generation("k2", _qset(2))
    hit = cache.get_generation("k1")
    assert hit is not None and hit.id == "s1"
    assert cache.hits == 1
    cache.put_generation("k3", _qset(3))  # 最近最少使用的 k2 被淘汰
    reloaded = AppCache(cache_path, max_generation=2, max_essence=1)
    assert reloaded.peek("generation", "k1") is not None
    assert reloaded.peek("generation", "k3") is not None
    assert reloaded.peek("generation", "k2") is None
    cache.put_essence("e1", {"title": "极限"})
    cache.put_essence("e2", {"title": "导数"})
    assert cache.peek("essence", "e1") is None
    raw = cache_path.read_text(encoding="utf-8")
    assert "sk-test" not in raw


def test_cache_corrupted_file_falls_back(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text("{oops", encoding="utf-8")
    cache = AppCache(path)
    assert cache.stats() == {"hits": 0, "misses": 0, "total": 0, "hit_rate": 0.0}
    cache.put_generation("k", _qset(1))
    assert AppCache(path).peek("generation", "k") is not None


def test_old_cache_schema_is_invalidated(tmp_path):
    path = tmp_path / "cache.json"
    old = {"version": 1, "seq": 1, "generation": {"k": {"at": 1, "value": _qset(1).to_dict()}}, "essence": {}}
    path.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    cache = AppCache(path)
    assert cache.peek("generation", "k") is None


def test_service_cache_avoids_second_api_call_and_primes_essence(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.save_provider_config("deepseek", "deepseek-flash", "sk-test")
    doc = store.add_document(_doc())
    calls = {"count": 0}

    def fake_chat(config, system, user, **kwargs):
        calls["count"] += 1
        payload = [
            {
                "type": "单选题",
                "stem": f"第 {i} 题",
                "options": ["A. 甲", "B. 乙", "C. 丙", "D. 丁"],
                "answer": "A",
                "explanation": "解析",
                "knowledge_point": "极限",
            }
            for i in range(1, 3)
        ]
        return json.dumps(payload, ensure_ascii=False)

    monkeypatch.setattr(service, "chat", fake_chat)
    params = dict(mode="generate", question_type="单选题", count=2, difficulty="简单")
    first = service.generate_questions(store, doc, focus="第一章 极限", **params)
    second = service.generate_questions(store, doc, focus="第1章：极限。", **params)
    assert calls["count"] == 1
    assert first.from_cache is False
    assert second.from_cache is True
    assert second.id == first.id
    assert len(store.list_sets()) == 1
    assert store.cache.stats() == {"hits": 1, "misses": 1, "total": 2, "hit_rate": 0.5}

    # 生成时已预热精华知识点缓存：后续读取全部命中
    store.cache.reset_stats()
    e1 = get_essence(store, first.questions[0], doc)
    e2 = get_essence(store, first.questions[0], doc)
    assert e1 == e2 and e1["title"] == "极限"
    assert store.cache.stats() == {"hits": 2, "misses": 0, "total": 2, "hit_rate": 1.0}
    assert calls["count"] == 1

    # 换模型 → 未命中，重新调用
    store.save_provider_config("deepseek", "deepseek-v4-pro", "sk-test")
    third = service.generate_questions(store, doc, focus="第一章 极限", **params)
    assert third.from_cache is False
    assert calls["count"] == 2


def test_service_cache_restores_deleted_set_without_api_call(tmp_path, monkeypatch):
    store = Store(tmp_path / "data")
    store.save_provider_config("deepseek", "deepseek-flash", "sk-test")
    doc = store.add_document(_doc())
    calls = {"count": 0}

    def fake_chat(config, system, user, **kwargs):
        calls["count"] += 1
        return json.dumps(
            [
                {
                    "type": "单选题",
                    "stem": "题",
                    "options": ["A. 1", "B. 2"],
                    "answer": "A",
                    "explanation": "解析",
                    "knowledge_point": "极限",
                }
            ],
            ensure_ascii=False,
        )

    monkeypatch.setattr(service, "chat", fake_chat)
    first = service.generate_questions(store, doc, mode="generate", question_type="单选题", count=1)
    assert store.delete_set(first.id) is True
    second = service.generate_questions(store, doc, mode="generate", question_type="单选题", count=1)
    assert calls["count"] == 1
    assert second.from_cache is True
    assert store.get_set(second.id) is not None
