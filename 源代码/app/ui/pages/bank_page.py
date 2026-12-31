"""题库页：回看、筛选、导出、删除已生成的题目组。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ...core.exporter import export_set
from ...core.store import Store
from ..widgets import (
    EmptyState,
    QuestionCard,
    ScrollColumn,
    button,
    clear_layout,
    label,
    page_header,
)

if TYPE_CHECKING:
    from ..main_window import MainWindow


class BankPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.store: Store = window.store
        self._current_set_id: str | None = None
        self._show_answer = True
        self._search_text = ""
        self._confirm_delete = False

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(page_header("题库", "生成过的题目会自动保存在这里，可查找、隐藏答案或导出 Markdown。"))

        body = QHBoxLayout()
        body.setSpacing(16)
        root.addLayout(body, 1)

        self._left_panel = QWidget()
        self._left_panel.setObjectName("Transparent")
        left = QVBoxLayout(self._left_panel)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(8)
        self._count_label = label("全部题目组", "Muted")
        left.addWidget(self._count_label)
        self._set_list = QListWidget()
        self._set_list.setFixedWidth(310)
        self._set_list.currentItemChanged.connect(self._on_set_selected)
        left.addWidget(self._set_list, 1)
        body.addWidget(self._left_panel)

        right = QVBoxLayout()
        right.setSpacing(10)
        body.addLayout(right, 1)

        self._header_box = QWidget()
        self._header_box.setObjectName("Transparent")
        hl = QVBoxLayout(self._header_box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(8)
        self._title_label = label("", "SectionTitle", wrap=True)
        hl.addWidget(self._title_label)
        self._meta_label = label("", "Muted", wrap=True)
        hl.addWidget(self._meta_label)
        tools = QHBoxLayout()
        tools.setSpacing(8)
        self._search_edit = QLineEdit()
        self._search_edit.setPlaceholderText("搜索题干 / 知识点 / 答案")
        self._search_edit.setClearButtonEnabled(True)
        self._search_edit.textChanged.connect(self._on_search_changed)
        tools.addWidget(self._search_edit, 1)
        self._toggle_btn = button("隐藏答案")
        self._toggle_btn.clicked.connect(self._toggle_answer)
        tools.addWidget(self._toggle_btn)
        self._export_btn = button("导出 Markdown")
        self._export_btn.clicked.connect(self._export)
        tools.addWidget(self._export_btn)
        self._delete_btn = button("删除题目组", "Danger")
        self._delete_btn.clicked.connect(self._on_delete_clicked)
        tools.addWidget(self._delete_btn)
        hl.addLayout(tools)
        right.addWidget(self._header_box)

        self._scroll = ScrollColumn()
        right.addWidget(self._scroll, 1)
        self._empty_state = EmptyState(
            "题库还是空的",
            "到「智能出题」生成题目后，结果会自动保存到这里。",
        )
        self._empty_state.hide()
        right.addWidget(self._empty_state, 1)

    # ---------- 列表 ----------
    def refresh(self) -> None:
        sets = self.store.list_sets()
        self._count_label.setText(f"全部题目组（{len(sets)}）")
        previous_id = self._current_set_id
        self._set_list.blockSignals(True)
        self._set_list.clear()
        selected_row = -1
        for row, qset in enumerate(sets):
            item = QListWidgetItem(
                f"{qset.doc_name}\n{qset.mode_label} · {len(qset.questions)} 题 · {qset.created_at}"
            )
            item.setData(Qt.UserRole, qset.id)
            self._set_list.addItem(item)
            if qset.id == self._current_set_id:
                selected_row = row
        if selected_row == -1 and sets:
            selected_row = 0
        if selected_row >= 0:
            self._set_list.setCurrentRow(selected_row)
        self._set_list.blockSignals(False)
        self._reset_delete_confirm()
        if selected_row >= 0:
            new_id = sets[selected_row].id
            if new_id != previous_id:
                self._search_text = ""
                self._search_edit.blockSignals(True)
                self._search_edit.clear()
                self._search_edit.blockSignals(False)
            self._current_set_id = new_id
        else:
            self._current_set_id = None
        self._render()

    def select_set(self, set_id: str) -> None:
        self._current_set_id = set_id
        self.refresh()

    def _on_set_selected(self, current: QListWidgetItem | None, _previous) -> None:
        self._reset_delete_confirm()
        self._current_set_id = current.data(Qt.UserRole) if current is not None else None
        self._search_text = ""
        self._search_edit.blockSignals(True)
        self._search_edit.clear()
        self._search_edit.blockSignals(False)
        self._render()

    # ---------- 渲染 ----------
    def _on_search_changed(self, text: str) -> None:
        self._search_text = text.strip().lower()
        self._render()

    def _render(self) -> None:
        self._scroll.clear()
        qset = self.store.get_set(self._current_set_id) if self._current_set_id else None
        if qset is None:
            # 题库为空：隐藏左侧列表与右侧工具区，空提示铺满整页并居中
            self._left_panel.hide()
            self._header_box.hide()
            self._scroll.hide()
            self._empty_state.show()
            return
        self._left_panel.show()
        self._header_box.show()
        self._scroll.show()
        self._empty_state.hide()
        self._title_label.setText(f"{qset.doc_name} · {qset.mode_label}")
        query = self._search_text
        filtered = []
        for idx, question in enumerate(qset.questions, start=1):
            haystack = " ".join(
                [
                    question.stem,
                    question.answer,
                    question.explanation,
                    question.knowledge_point,
                    question.source,
                    " ".join(question.options),
                ]
            ).lower()
            if not query or query in haystack:
                filtered.append((idx, question))
        meta = (
            f"{qset.mode_label} · 共 {len(qset.questions)} 题 · {qset.provider_name} / {qset.model} · {qset.created_at}"
        )
        if query:
            meta += f" · 筛选到 {len(filtered)} 题"
        self._meta_label.setText(meta)
        self._toggle_btn.setText("隐藏答案" if self._show_answer else "显示答案")
        if not filtered:
            self._scroll.add(EmptyState("没有匹配的题目", "换一个关键词试试。"))
            return
        for idx, question in filtered:
            self._scroll.add(QuestionCard(idx, question, show_answer=self._show_answer))
        self._scroll.vbox.addStretch(1)

    def _toggle_answer(self) -> None:
        self._show_answer = not self._show_answer
        self._render()

    # ---------- 导出 / 删除 ----------
    def _export(self) -> None:
        qset = self.store.get_set(self._current_set_id) if self._current_set_id else None
        if qset is None:
            return
        try:
            path = export_set(qset, self.store.exports_dir)
        except OSError as exc:
            self.window.toast.show_message(f"导出失败：{exc}")
            return
        self._meta_label.setToolTip(str(path))
        self.window.toast.show_message(f"已导出到：{path}")

    def _reset_delete_confirm(self) -> None:
        self._confirm_delete = False
        if hasattr(self, "_delete_btn"):
            self._delete_btn.setText("删除题目组")

    def _on_delete_clicked(self) -> None:
        qset = self.store.get_set(self._current_set_id) if self._current_set_id else None
        if qset is None:
            return
        if not self._confirm_delete:
            self._confirm_delete = True
            self._delete_btn.setText("再次点击确认删除")
            QTimer.singleShot(3500, self._reset_delete_confirm)
            return
        self.store.delete_set(qset.id)
        self._reset_delete_confirm()
        self._current_set_id = None
        self.refresh()
        self.window.toast.show_message("已删除题目组")
