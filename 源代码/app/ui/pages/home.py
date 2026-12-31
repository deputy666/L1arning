"""首页：概览与快捷入口。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget

from ..widgets import Card, ScrollColumn, button, clear_layout, label, page_header

if TYPE_CHECKING:
    from ..main_window import MainWindow


class HomePage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.store = window.store
        self._recent_box: QVBoxLayout | None = None

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(18)
        root.addWidget(page_header("首页", "导入知识点资料，让 AI 帮你出题或查找对应题目，高效冲刺期末。"))

        scroll = ScrollColumn()
        root.addWidget(scroll, 1)

        # 统计卡片
        stats = QHBoxLayout()
        stats.setSpacing(14)
        self._doc_value = self._add_stat(stats, "资料数量", "0")
        self._question_value = self._add_stat(stats, "题目总数", "0")
        self._set_value = self._add_stat(stats, "题目组", "0")
        self._mistake_value = self._add_stat(stats, "错题数量", "0")
        scroll.add(self._row_widget(stats))

        # 当前模型
        model_card = Card()
        model_layout = QHBoxLayout(model_card)
        model_layout.setContentsMargins(18, 14, 18, 14)
        model_layout.addWidget(label("当前模型", "Muted"))
        model_layout.addStretch(1)
        self._model_label = label("未配置", "SectionTitle")
        self._model_label.setStyleSheet("font-size: 15px; font-weight: 600;")
        model_layout.addWidget(self._model_label)
        self._model_btn = button("去设置", "Link")
        self._model_btn.clicked.connect(lambda: self.window.navigate("settings"))
        model_layout.addWidget(self._model_btn)
        scroll.add(model_card)

        # 快捷入口
        quick = Card()
        quick_layout = QHBoxLayout(quick)
        quick_layout.setContentsMargins(20, 18, 20, 18)
        quick_layout.setSpacing(12)
        left = QVBoxLayout()
        left.setSpacing(4)
        left.addWidget(label("快速开始", "SectionTitle"))
        left.addWidget(label("三步完成：导入资料 → 配置接口 → 生成题目", "Muted"))
        quick_layout.addLayout(left, 1)
        btn_import = button("导入资料", "Primary")
        btn_import.clicked.connect(lambda: self.window.navigate("import"))
        btn_generate = button("智能出题")
        btn_generate.clicked.connect(lambda: self.window.navigate("generate"))
        btn_settings = button("配置接口")
        btn_settings.clicked.connect(lambda: self.window.navigate("settings"))
        quick_layout.addWidget(btn_import)
        quick_layout.addWidget(btn_generate)
        quick_layout.addWidget(btn_settings)
        scroll.add(quick)

        # 最近生成
        recent_card = Card()
        recent_layout = QVBoxLayout(recent_card)
        recent_layout.setContentsMargins(20, 18, 20, 14)
        recent_layout.setSpacing(10)
        recent_layout.addWidget(label("最近生成", "SectionTitle"))
        self._recent_box = QVBoxLayout()
        self._recent_box.setSpacing(6)
        recent_layout.addLayout(self._recent_box)
        scroll.add(recent_card)

        scroll.vbox.addStretch(1)

    def _add_stat(self, row: QHBoxLayout, title: str, default: str):
        card = Card()
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(4)
        value = label(default, "StatValue")
        layout.addWidget(value)
        layout.addWidget(label(title, "StatLabel"))
        card.setMinimumHeight(96)
        row.addWidget(card)
        return value

    @staticmethod
    def _row_widget(layout) -> QWidget:
        holder = QWidget()
        holder.setObjectName("Transparent")
        holder.setLayout(layout)
        return holder

    def refresh(self) -> None:
        docs = self.store.list_documents()
        sets = self.store.list_sets()
        config = self.store.active_config()
        self._doc_value.setText(str(len(docs)))
        self._set_value.setText(str(len(sets)))
        self._question_value.setText(str(sum(len(s.questions) for s in sets)))
        self._mistake_value.setText(str(len(self.store.list_mistakes())))
        if config is not None:
            self._model_label.setText(f"{config.provider.name} · {config.model}")
            self._model_btn.hide()
        else:
            self._model_label.setText("未配置")
            self._model_btn.show()

        if self._recent_box is None:
            return
        clear_layout(self._recent_box)
        if not sets:
            self._recent_box.addWidget(label("还没有生成记录，导入资料后开始出题吧。", "Muted"))
            return
        for qset in sets[:4]:
            row = QHBoxLayout()
            row.setSpacing(10)
            row.addWidget(label(qset.doc_name, "AnswerText"))
            row.addWidget(label(f"{qset.mode_label} · {len(qset.questions)} 题 · {qset.created_at}", "Muted"))
            row.addStretch(1)
            view = button("查看", "Link")
            view.setCursor(Qt.PointingHandCursor)
            view.clicked.connect(lambda _=False, sid=qset.id: self.window.open_bank_set(sid))
            row.addWidget(view)
            holder = QWidget()
            holder.setObjectName("Transparent")
            holder.setLayout(row)
            self._recent_box.addWidget(holder)
