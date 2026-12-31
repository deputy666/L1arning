import pytest

from app.core.essence import get_essence, prime_essence
from app.core.models import Chunk, Document, Question
from app.core.quiz import QuizItem, QuizSession, answer_option_indices, display_options, is_choice_question
from app.core.store import Store


def _single():
    return Question(
        type="单选题",
        stem="1 + 1 = ?",
        options=["A. 1", "B. 2", "C. 3", "D. 4"],
        answer="B",
        explanation="基础加法。",
        knowledge_point="加法",
    )


def _multi():
    return Question(
        type="多选题",
        stem="下列哪些是偶数？",
        options=["A. 2", "B. 3", "C. 4", "D. 5"],
        answer="AC",
        explanation="2 和 4 是偶数。",
        knowledge_point="偶数",
    )


def _judge():
    return Question(type="判断题", stem="地球是圆的。", options=[], answer="错误", explanation="常识。", knowledge_point="判断")


def _short():
    return Question(type="简答题", stem="简述极限的定义。", options=[], answer="ε-δ 定义。", explanation="见教材。", knowledge_point="极限")


@pytest.fixture
def doc(store):
    return store.add_document(
        Document(
            id="d1",
            name="高数.md",
            source_path="C:/tmp/高数.md",
            added_at="2026-12-31 10:00",
            char_count=20,
            chunks=[Chunk(id="c001", title="第一章 加法", content="加法是把两个数合并成一个数的运算。")],
        )
    )


def test_option_detection_and_answer_parsing():
    assert display_options(_judge()) == ["A. 正确", "B. 错误"]
    assert not is_choice_question(_short())
    assert is_choice_question(_single())
    assert answer_option_indices(_single()) == {1}
    assert answer_option_indices(_multi()) == {0, 2}
    assert answer_option_indices(_judge()) == {1}


def test_single_choice_correct_flow(store, doc):
    item = QuizItem(question=_single(), doc_id=doc.id, doc_name=doc.name, source_set_id="s1")
    session = QuizSession([item], store)
    assert session.answered_count() == 0
    session.toggle_option(1)
    assert session.submit() is True
    state = session.current_state()
    assert state.submitted and state.is_correct is True
    assert session.answered_count() == 1
    assert not session.can_add_mistake()
    assert session.correct_answer_display() == "B. 2"
    prime_essence(store, item.question, doc)
    essence = session.essence()
    assert essence["title"] == "加法"
    assert "基础加法" in essence["explanation"]
    assert "加法是把两个数" in essence["excerpt"]


def test_wrong_answer_and_mistake_book(store, doc):
    item = QuizItem(question=_single(), doc_id=doc.id, doc_name=doc.name, source_set_id="s1")
    session = QuizSession([item], store)
    session.toggle_option(0)
    assert session.submit() is False
    assert session.can_add_mistake()
    session.add_current_to_mistakes()  # 第一次可能因测试隔离为新增
    mistakes = store.list_mistakes()
    assert len(mistakes) == 1
    assert mistakes[0].question.stem == "1 + 1 = ?"
    assert mistakes[0].doc_name == "高数.md"
    assert session.current_state().in_mistakes is True
    assert not session.can_add_mistake()
    assert session.add_current_to_mistakes() is None


def test_multi_choice_requires_exact_set(store, doc):
    item = QuizItem(question=_multi(), doc_id=doc.id, doc_name=doc.name)
    session = QuizSession([item], store)
    session.toggle_option(0)
    assert session.submit() is False
    # 新会话选择完整正确组合
    item2 = QuizItem(question=_multi(), doc_id=doc.id, doc_name=doc.name)
    session2 = QuizSession([item2], store)
    session2.toggle_option(0)
    session2.toggle_option(2)
    assert session2.submit() is True
    # 再点一次可取消选择
    session3 = QuizSession([item2], store)
    session3.toggle_option(0)
    session3.toggle_option(0)
    assert session3.current_state().selected == set()


def test_judgement_and_short_answer_self_assessment(store, doc):
    j_item = QuizItem(question=_judge(), doc_id=doc.id, doc_name=doc.name)
    j_session = QuizSession([j_item], store)
    j_session.toggle_option(1)  # A=正确、B=错误；正确答案是“错误”→B
    assert j_session.submit() is True

    s_item = QuizItem(question=_short(), doc_id=doc.id, doc_name=doc.name)
    s_session = QuizSession([s_item], store)
    assert not s_session.auto_checkable()
    s_session.reveal_answer()
    state = s_session.current_state()
    assert state.submitted and state.revealed and state.is_correct is None
    s_session.self_assess(False)
    assert state.is_correct is False
    assert s_session.can_add_mistake()
    s_session.add_current_to_mistakes()
    assert len(store.list_mistakes()) == 1


def test_navigation_keeps_answered_state(store, doc):
    items = [
        QuizItem(question=_single(), doc_id=doc.id, doc_name=doc.name, source_set_id="s1"),
        QuizItem(question=_multi(), doc_id=doc.id, doc_name=doc.name, source_set_id="s1"),
        QuizItem(question=_judge(), doc_id=doc.id, doc_name=doc.name, source_set_id="s1"),
    ]
    session = QuizSession(items, store)
    assert session.go_prev() is False
    session.toggle_option(1)
    assert session.submit() is True
    assert session.go_next() is True
    session.toggle_option(0)
    assert session.submit() is False
    assert session.go_next() is True
    assert session.go_next() is False
    assert session.index == 2
    assert session.answered_count() == 2
    assert session.go_prev() is True
    assert session.index == 1 and session.current_state().is_correct is False
    assert session.go_prev() is True
    assert session.index == 0 and session.current_state().is_correct is True
    assert session.current_state().selected == {1}


def test_repractice_mistake_and_remove_when_correct(store, doc):
    mistake, added = store.add_mistake(
        _single(), doc_id=doc.id, doc_name=doc.name, source="s1"
    )
    assert added is True
    item = QuizItem(question=mistake.question, doc_id=doc.id, doc_name=doc.name, mistake_id=mistake.id)
    session = QuizSession([item], store)
    assert session.current_state().in_mistakes is True
    session.toggle_option(0)
    session.submit()
    assert not session.can_remove_mistake()
    # 重刷答对
    item2 = QuizItem(question=mistake.question, doc_id=doc.id, doc_name=doc.name, mistake_id=mistake.id)
    session2 = QuizSession([item2], store)
    session2.toggle_option(1)
    session2.submit()
    assert session2.can_remove_mistake()
    assert session2.remove_current_from_mistakes() is True
    assert store.list_mistakes() == []


def test_essence_cache_hit_after_first_compute(store, doc):
    store.cache.reset_stats()
    first = get_essence(store, _single(), doc)
    second = get_essence(store, _single(), doc)
    assert first["title"] == "加法"
    assert second == first
    stats = store.cache.stats()
    assert stats["misses"] == 1 and stats["hits"] == 1
