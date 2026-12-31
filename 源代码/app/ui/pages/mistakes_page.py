"""错题本页：集中查看答错的题目，并直接在这里重新刷题（全部本地缓存，不调用 API）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QListWidget, QListWidgetItem, QStackedWidget, QVBoxLayout, QWidget

from ...core.quiz import QuizItem
from ...core.store import Store
from ..quiz_view import QuizView
from ..widgets import EmptyState, label, page_header

if TYPE_CHECKING:
    from ..main_window import MainWindow


class MistakePage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.store: Store = window.store
        self._syncing = False

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(
            page_header("错题本", "答错的题目可一键收入；在这里重新刷题，题目与精华知识点都来自本地缓存，不再消耗 API Token。")
        )

        body = QHBoxLayout()
        body.setSpacing(16)
        root.addLayout(body, 1)

        self._left_panel = QWidget()
        self._left_panel.setObjectName("Transparent")
        left = QVBoxLayout(self._left_panel)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(8)
        self._count_label = label("错题本", "Muted")
        left.addWidget(self._count_label)
        self._list = QListWidget()
        self._list.setFixedWidth(310)
        self._list.currentRowChanged.connect(self._on_row_changed)
        left.addWidget(self._list, 1)
        body.addWidget(self._left_panel)

        right = QVBoxLayout()
        right.setSpacing(10)
        body.addLayout(right, 1)

        self._stack = QStackedWidget()
        self._empty_state = EmptyState(
            "错题本还是空的",
            "在「智能出题」中作答，答错的题目点击「加入错题本」后会出现在这里，可随时重新刷题。",
        )
        self._quiz = QuizView(self.store, mistake_mode=True)
        self._quiz.changed.connect(self._sync_row_from_quiz)
        self._quiz.mistakes_changed.connect(self._on_quiz_mistakes_changed)
        self._stack.addWidget(self._empty_state)
        self._stack.addWidget(self._quiz)
        right.addWidget(self._stack, 1)

    # ---------- 列表刷新 ----------
    def refresh(self, preferred_index: int | None = None) -> None:
        mistakes = self.store.list_mistakes()
        self._count_label.setText(f"错题本（{len(mistakes)}）")
        self._syncing = True
        self._list.blockSignals(True)
        self._list.clear()
        for mistake in mistakes:
            stem = " ".join((mistake.question.stem or "").split())
            if len(stem) > 16:
                stem = stem[:16] + "…"
            item = QListWidgetItem(f"{mistake.doc_name or '未知资料'}\n{stem}")
            item.setData(Qt.UserRole, mistake.id)
            item.setToolTip(mistake.question.stem or "")
            self._list.addItem(item)
        self._list.blockSignals(False)
        if not mistakes:
            self._syncing = False
            self._left_panel.hide()
            self._quiz.clear()
            self._stack.setCurrentWidget(self._empty_state)
            return
        self._left_panel.show()
        if preferred_index is None:
            preferred_index = 0
        preferred_index = max(0, min(int(preferred_index), len(mistakes) - 1))
        items = [
            QuizItem(
                question=mistake.question,
                doc_id=mistake.doc_id,
                doc_name=mistake.doc_name,
                mistake_id=mistake.id,
            )
            for mistake in mistakes
        ]
        self._list.blockSignals(True)
        self._list.setCurrentRow(preferred_index)
        self._list.blockSignals(False)
        self._quiz.load_items(items)
        if preferred_index:
            self._quiz.go_to(preferred_index)
        self._stack.setCurrentWidget(self._quiz)
        self._syncing = False

    def _on_row_changed(self, row: int) -> None:
        if self._syncing or row < 0:
            return
        self._quiz.go_to(row)

    def _sync_row_from_quiz(self) -> None:
        if self._syncing or self._quiz.session is None:
            return
        index = self._quiz.session.index
        if self._list.currentRow() != index:
            self._syncing = True
            self._list.setCurrentRow(index)
            self._syncing = False

    def _on_quiz_mistakes_changed(self) -> None:
        preferred = self._quiz.session.index if self._quiz.session is not None else 0
        self.refresh(preferred_index=preferred)
