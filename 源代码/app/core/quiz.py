"""选择题交互与答题状态机（与界面无关，便于测试）。"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from .essence import get_essence
from .models import Document, MistakeItem, Question
from .store import Store

CHOICE_TYPES = ("单选题", "多选题", "判断题")

_OPTION_PREFIX_RE = re.compile(r"^\s*[A-Ha-h]\s*[.、．:：)）]\s*")


def strip_option_prefix(text: str) -> str:
    return _OPTION_PREFIX_RE.sub("", str(text or "")).strip()


def option_letter(option: str, index: int) -> str:
    match = re.match(r"^\s*([A-Ha-h])\s*[.、．:：)）]", option)
    return match.group(1).upper() if match else chr(65 + index)


def display_options(question: Question) -> list[str]:
    """界面展示的选项：判断题没有选项时补「正确 / 错误」；非选择题返回空列表。"""
    options = list(question.options or [])
    if options:
        return options
    if question.type == "判断题":
        return ["A. 正确", "B. 错误"]
    return []


def is_choice_question(question: Question) -> bool:
    return question.type in CHOICE_TYPES and bool(display_options(question))


def _judge_truth(answer: str) -> bool | None:
    text = strip_option_prefix(answer).strip().lower()
    true_words = {"正确", "对", "是", "√", "✓", "t", "true", "y", "yes", "1"}
    false_words = {"错误", "错", "否", "×", "✗", "f", "false", "n", "no", "0"}
    if text in true_words:
        return True
    if text in false_words:
        return False
    return None


def answer_option_indices(question: Question, options: list[str] | None = None) -> set[int]:
    """把参考答案解析为选项下标集合；无法判定时返回空集合。"""
    options = display_options(question) if options is None else options
    if not options:
        return set()
    if question.type == "判断题":
        truth = _judge_truth(question.answer)
        if truth is not None:
            target_words = ({"对", "正确", "是", "√", "true", "t", "1"} if truth else {"错", "错误", "否", "×", "false", "f", "0"})
            for idx, opt in enumerate(options):
                body = strip_option_prefix(opt).strip().lower()
                if body in target_words:
                    return {idx}
            return {0 if truth else 1}
    letters = set(re.findall(r"[A-H]", (question.answer or "").upper()))
    index_by_letter = {option_letter(opt, idx): idx for idx, opt in enumerate(options)}
    result = {index_by_letter[letter] for letter in letters if letter in index_by_letter}
    if result:
        return result
    # 答案直接写了选项文本
    answer_text = strip_option_prefix(question.answer or "").strip().lower()
    if answer_text:
        for idx, opt in enumerate(options):
            body = strip_option_prefix(opt).strip().lower()
            if body and (body == answer_text or body in answer_text):
                result.add(idx)
    return result


@dataclass
class QuizItem:
    question: Question
    doc_id: str = ""
    doc_name: str = ""
    source_set_id: str = ""
    mistake_id: str = ""  # 来自错题本时非空


@dataclass
class AnswerState:
    selected: set[int] = field(default_factory=set)
    submitted: bool = False
    revealed: bool = False  # 非选择题查看参考答案
    is_correct: bool | None = None
    in_mistakes: bool = False
    added_this_session: bool = False


class QuizSession:
    """一次刷题会话：作答、查看精华知识点、上一题/下一题、错题加入/移出。"""

    def __init__(self, items: list[QuizItem], store: Store) -> None:
        self.items = list(items)
        self.store = store
        self.index = 0
        self.states = [AnswerState(in_mistakes=bool(item.mistake_id)) for item in self.items]

    # ---------- 基础访问 ----------
    @property
    def total(self) -> int:
        return len(self.items)

    @property
    def has_items(self) -> bool:
        return bool(self.items)

    def current_item(self) -> QuizItem | None:
        if not self.items:
            return None
        return self.items[self.index]

    def current_question(self) -> Question | None:
        item = self.current_item()
        return item.question if item is not None else None

    def current_state(self) -> AnswerState | None:
        if not self.items:
            return None
        return self.states[self.index]

    def options(self) -> list[str]:
        question = self.current_question()
        return display_options(question) if question is not None else []

    def auto_checkable(self) -> bool:
        question = self.current_question()
        if question is None:
            return False
        return is_choice_question(question) and bool(answer_option_indices(question, self.options()))

    def correct_indices(self) -> set[int]:
        question = self.current_question()
        if question is None:
            return set()
        return answer_option_indices(question, self.options())

    def correct_answer_display(self) -> str:
        question = self.current_question()
        if question is None:
            return ""
        options = self.options()
        indices = sorted(answer_option_indices(question, options))
        if indices:
            parts = []
            for idx in indices:
                letter = option_letter(options[idx], idx)
                body = strip_option_prefix(options[idx])
                parts.append(f"{letter}. {body}" if body else letter)
            return "；".join(parts)
        return (question.answer or "（无）").strip()

    # ---------- 导航 ----------
    def go_to(self, index: int) -> bool:
        if not self.items:
            return False
        index = max(0, min(int(index), len(self.items) - 1))
        if index == self.index:
            return False
        self.index = index
        return True

    def go_prev(self) -> bool:
        return self.go_to(self.index - 1)

    def go_next(self) -> bool:
        return self.go_to(self.index + 1)

    def answered_count(self) -> int:
        return sum(1 for state in self.states if state.submitted)

    # ---------- 作答 ----------
    def toggle_option(self, option_index: int) -> None:
        state = self.current_state()
        question = self.current_question()
        if state is None or question is None or state.submitted:
            return
        if not (0 <= option_index < len(self.options())):
            return
        if question.type == "多选题":
            if option_index in state.selected:
                state.selected.remove(option_index)
            else:
                state.selected.add(option_index)
        else:
            state.selected = {option_index}

    def submit(self) -> bool | None:
        """提交选择题答案；返回是否答对，无法判定时返回 None。"""
        state = self.current_state()
        if state is None or state.submitted or not self.auto_checkable():
            return state.is_correct if state is not None else None
        if not state.selected:
            return None
        state.submitted = True
        state.is_correct = state.selected == self.correct_indices()
        return state.is_correct

    def reveal_answer(self) -> None:
        """非选择题：查看参考答案。"""
        state = self.current_state()
        if state is None or state.submitted:
            return
        state.submitted = True
        state.revealed = True
        state.is_correct = None

    def self_assess(self, correct: bool) -> None:
        """非选择题自评结果。"""
        state = self.current_state()
        if state is None or not state.revealed or state.is_correct is not None:
            return
        state.is_correct = bool(correct)

    # ---------- 错题本 ----------
    def can_add_mistake(self) -> bool:
        state = self.current_state()
        return bool(state and state.submitted and state.is_correct is False and not state.in_mistakes)

    def add_current_to_mistakes(self) -> MistakeItem | None:
        if not self.can_add_mistake():
            return None
        item = self.current_item()
        state = self.current_state()
        if item is None or state is None:
            return None
        mistake, added = self.store.add_mistake(
            item.question,
            doc_id=item.doc_id,
            doc_name=item.doc_name,
            source=item.source_set_id or "manual",
        )
        state.in_mistakes = True
        state.added_this_session = added
        return mistake

    def can_remove_mistake(self) -> bool:
        item = self.current_item()
        state = self.current_state()
        if item is None or state is None:
            return False
        return bool(item.mistake_id and state.in_mistakes and state.submitted and state.is_correct is True)

    def remove_current_from_mistakes(self) -> bool:
        if not self.can_remove_mistake():
            return False
        item = self.current_item()
        state = self.current_state()
        if item is None or state is None:
            return False
        removed = self.store.remove_mistake(item.mistake_id)
        if removed:
            state.in_mistakes = False
        return removed

    # ---------- 精华知识点 ----------
    def essence(self) -> dict:
        item = self.current_item()
        if item is None:
            return {}
        question = item.question
        doc: Document | None = self.store.get_document(item.doc_id) if item.doc_id else None
        return get_essence(self.store, question, doc)
