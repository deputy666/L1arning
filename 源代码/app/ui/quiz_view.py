"""题目交互组件：选择题点选作答、提交判分、精华知识点、上一题/下一题、错题本操作。"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from ..core.models import Question
from ..core.quiz import AnswerState, QuizItem, QuizSession
from ..core.store import Store
from .richtext import rich_label
from .widgets import Card, ScrollColumn, button, label, pill


def _repolish(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)
    widget.update()


class QuizView(QWidget):
    changed = Signal()
    mistakes_changed = Signal()

    def __init__(self, store: Store, *, mistake_mode: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.mistake_mode = mistake_mode
        self.session: QuizSession | None = None
        self._option_buttons: list[QPushButton] = []
        self._submit_btn: QPushButton | None = None
        self._current_card: QWidget | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(10)

        top = QHBoxLayout()
        top.setSpacing(10)
        self._progress_label = label("", "SectionTitle")
        self._answered_label = label("", "Muted")
        top.addWidget(self._progress_label)
        top.addWidget(self._answered_label)
        top.addStretch(1)
        root.addLayout(top)

        self._scroll = ScrollColumn()
        root.addWidget(self._scroll, 1)

        nav = QHBoxLayout()
        nav.setSpacing(8)
        self._prev_btn = button("上一题")
        self._prev_btn.clicked.connect(self._go_prev)
        self._next_btn = button("下一题")
        self._next_btn.clicked.connect(self._go_next)
        self._pos_label = label("", "Muted")
        self._pos_label.setAlignment(Qt.AlignCenter)
        nav.addWidget(self._prev_btn)
        nav.addStretch(1)
        nav.addWidget(self._pos_label)
        nav.addStretch(1)
        nav.addWidget(self._next_btn)
        root.addLayout(nav)

    # ---------- 数据 ----------
    def load_items(self, items: list[QuizItem]) -> None:
        self.session = QuizSession(items, self.store)
        self.refresh()

    def clear(self) -> None:
        self.session = None
        self.refresh()

    def _set_visible(self, visible: bool) -> None:
        for widget in (
            self._progress_label,
            self._answered_label,
            self._prev_btn,
            self._next_btn,
            self._pos_label,
        ):
            widget.setVisible(visible)

    # ---------- 导航 ----------
    def _go_prev(self) -> None:
        if self.session and self.session.go_prev():
            self.refresh()
            self.changed.emit()

    def _go_next(self) -> None:
        if self.session and self.session.go_next():
            self.refresh()
            self.changed.emit()

    def go_to(self, index: int) -> None:
        if self.session and self.session.go_to(index):
            self.refresh()
            self.changed.emit()

    # ---------- 作答动作 ----------
    def _toggle(self, index: int) -> None:
        if self.session is None:
            return
        self.session.toggle_option(index)
        self.refresh()
        self.changed.emit()

    def _submit(self) -> None:
        if self.session is None:
            return
        self.session.submit()
        self.refresh()
        self.changed.emit()

    def _reveal(self) -> None:
        if self.session is None:
            return
        self.session.reveal_answer()
        self.refresh()
        self.changed.emit()

    def _self_assess(self, correct: bool) -> None:
        if self.session is None:
            return
        self.session.self_assess(correct)
        self.refresh()
        self.changed.emit()

    def _add_mistake(self) -> None:
        if self.session is None:
            return
        if self.session.add_current_to_mistakes() is not None:
            self.refresh()
            self.changed.emit()
            self.mistakes_changed.emit()

    def _remove_mistake(self) -> None:
        if self.session is None:
            return
        if self.session.remove_current_from_mistakes():
            self.refresh()
            self.changed.emit()
            self.mistakes_changed.emit()

    # ---------- 渲染 ----------
    def refresh(self) -> None:
        self._scroll.clear()
        self._current_card = None
        self._option_buttons = []
        self._submit_btn = None
        session = self.session
        if session is None or not session.has_items:
            self._set_visible(False)
            return
        self._set_visible(True)
        question = session.current_question()
        state = session.current_state()
        if question is None or state is None:
            return
        options = session.options()
        index = session.index

        self._progress_label.setText(f"第 {index + 1} / {session.total} 题")
        self._answered_label.setText(f"已作答 {session.answered_count()} / {session.total}")
        self._pos_label.setText(f"{index + 1} / {session.total}")
        self._prev_btn.setEnabled(index > 0)
        self._next_btn.setEnabled(index < session.total - 1)

        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        tags = QHBoxLayout()
        tags.setSpacing(8)
        tags.addWidget(pill(question.type, "PillType"))
        if question.difficulty:
            tags.addWidget(pill(question.difficulty))
        if question.knowledge_point:
            kp = pill(question.knowledge_point)
            kp.setMaximumWidth(280)
            kp.setToolTip(question.knowledge_point)
            tags.addWidget(kp)
        tags.addStretch(1)
        layout.addLayout(tags)

        layout.addWidget(label(question.stem, "Stem", wrap=True, selectable=True))

        if options:
            if question.type == "多选题":
                layout.addWidget(label("多选题：可选择多项，选好后点击「提交答案」。", "Muted"))
            elif question.type == "判断题":
                layout.addWidget(label("判断题：请选择「正确」或「错误」。", "Muted"))
            correct = session.correct_indices() if state.submitted else set()
            options_box = QVBoxLayout()
            options_box.setSpacing(24)  # 选项之间留出更宽的竖直间距，减少下方空白并给解析留空间
            for opt_index, option in enumerate(options):
                btn = QPushButton(option)
                btn.setObjectName("OptionButton")
                btn.setMinimumHeight(42)
                state_prop = ""
                if state.submitted and state.is_correct is not None:
                    if opt_index in correct:
                        state_prop = "correct"
                    elif opt_index in state.selected:
                        state_prop = "wrong"
                elif opt_index in state.selected:
                    state_prop = "selected"
                btn.setProperty("state", state_prop)
                _repolish(btn)
                if state.submitted:
                    btn.setCursor(QCursor(Qt.ArrowCursor))
                else:
                    btn.setCursor(QCursor(Qt.PointingHandCursor))
                    btn.clicked.connect(lambda _=False, i=opt_index: self._toggle(i))
                self._option_buttons.append(btn)
                options_box.addWidget(btn)
            layout.addLayout(options_box)
        else:
            layout.addWidget(
                label(f"本题为{question.type}，请先自行作答，再点击「查看参考答案」对照解析。", "Muted", wrap=True)
            )

        # 作答后把反馈、正确答案与解析压到卡片下方（上方留弹性空白）；未作答时提交按钮紧跟选项
        if state.submitted:
            layout.addStretch(1)
        self._build_action_area(layout, session, question, state)
        if not state.submitted:
            layout.addStretch(1)
        # 卡片占满做题区域，避免下方出现大片空白
        self._current_card = card
        self._scroll.add(card)
        self._fit_card()
        QTimer.singleShot(0, self._fit_card)

    def _fit_card(self) -> None:
        """让答题卡片至少铺满当前可视区域高度（内容更多时可滚动）。"""
        if self._current_card is None:
            return
        available = self._scroll.viewport().height()
        if available > 0:
            self._current_card.setMinimumHeight(available)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._fit_card()

    def _build_action_area(
        self,
        layout: QVBoxLayout,
        session: QuizSession,
        question: Question,
        state: AnswerState,
    ) -> None:
        if not state.submitted:
            row = QHBoxLayout()
            row.setSpacing(8)
            if session.auto_checkable():
                submit_btn = button("提交答案", "Primary")
                submit_btn.setEnabled(bool(state.selected))
                submit_btn.clicked.connect(self._submit)
                self._submit_btn = submit_btn
                row.addWidget(submit_btn)
            else:
                reveal_btn = button("查看参考答案", "Primary")
                reveal_btn.clicked.connect(self._reveal)
                row.addWidget(reveal_btn)
            row.addStretch(1)
            layout.addLayout(row)
            return

        # 非选择题：查看参考答案后先自评
        if state.revealed and state.is_correct is None:
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label("请对照参考答案自评：", "Muted"))
            ok_btn = button("我答对了")
            ok_btn.clicked.connect(lambda: self._self_assess(True))
            wrong_btn = button("我答错了")
            wrong_btn.clicked.connect(lambda: self._self_assess(False))
            row.addWidget(ok_btn)
            row.addWidget(wrong_btn)
            row.addStretch(1)
            layout.addLayout(row)

        # 判分反馈 + 错题本按钮
        row = QHBoxLayout()
        row.setSpacing(8)
        if state.is_correct is True:
            row.addWidget(label("回答正确", "FeedbackCorrect"))
        elif state.is_correct is False:
            row.addWidget(label("回答错误", "FeedbackWrong"))
        else:
            row.addWidget(label("已查看参考答案", "SectionTitle"))
        row.addStretch(1)

        item = session.current_item()
        if state.is_correct is False:
            if state.in_mistakes:
                added_btn = button("已加入错题本", "Danger")
                added_btn.setEnabled(False)
                row.addWidget(added_btn)
            else:
                add_btn = button("加入错题本", "Danger")
                add_btn.clicked.connect(self._add_mistake)
                row.addWidget(add_btn)
        if (
            self.mistake_mode
            and state.is_correct is True
            and state.in_mistakes
            and item is not None
            and item.mistake_id
        ):
            remove_btn = button("移出错题本")
            remove_btn.clicked.connect(self._remove_mistake)
            row.addWidget(remove_btn)
        layout.addLayout(row)

        if session.options():
            answer_text = session.correct_answer_display()
        else:
            answer_text = (question.answer or "（无）").strip()
        layout.addWidget(rich_label(f"正确答案：{answer_text}", "AnswerText"))

        essence = session.essence()
        if essence:
            box = QFrame()
            box.setObjectName("EssenceBox")
            box_layout = QVBoxLayout(box)
            box_layout.setContentsMargins(14, 12, 14, 12)
            box_layout.setSpacing(8)
            head = QHBoxLayout()
            head.setSpacing(8)
            head.addWidget(pill("精华知识点", "PillAnswer"))
            head.addWidget(label(str(essence.get("title") or "相关知识点"), "EssenceTitle", wrap=True))
            head.addStretch(1)
            box_layout.addLayout(head)
            explanation = str(essence.get("explanation") or "").strip()
            if explanation:
                exp_row = QHBoxLayout()
                exp_row.setSpacing(8)
                exp_row.addWidget(pill("解析"), 0, Qt.AlignTop)
                exp_row.addWidget(rich_label(explanation, "EssenceText"), 1)
                box_layout.addLayout(exp_row)
            layout.addWidget(box)
