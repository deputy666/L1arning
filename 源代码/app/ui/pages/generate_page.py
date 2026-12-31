"""智能出题页：整页出题设置 + 生成后切换到独立做题页面。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QCheckBox,
    QHBoxLayout,
    QLineEdit,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.exporter import export_set
from ...core.models import Document, QuestionSet
from ...core.prompt import (
    DIFFICULTY_OPTIONS,
    MODE_FIND,
    MODE_GENERATE,
    MODE_MIX,
    QUESTION_TYPE_OPTIONS,
)
from ...core.quiz import QuizItem
from ...core.service import generate_questions, select_knowledge_chunks
from ...core.store import Store
from ..quiz_view import QuizView
from ..widgets import Card, FlatComboBox, TaskWorker, button, label, page_header

if TYPE_CHECKING:
    from ..main_window import MainWindow

MODE_BUTTONS = (
    (MODE_GENERATE, "AI 原创出题", "依据资料原创期末复习题"),
    (MODE_FIND, "查找对应题目", "查找、整理教材与期末考试中的常见对应题"),
    (MODE_MIX, "混合出题", "AI 原创与查找对应题目混合，每道题随机取一种"),
)


class GeneratePage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.store: Store = window.store
        self._worker: TaskWorker | None = None
        self._current_qset: QuestionSet | None = None
        self._generating = False
        self._manual_count = 5

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        root.addWidget(self._stack)

        self._setup_page = self._build_setup_page()
        self._quiz_page = self._build_quiz_page()
        self._stack.addWidget(self._setup_page)
        self._stack.addWidget(self._quiz_page)

    # ---------- 出题设置（整页） ----------
    def _build_setup_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Root")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(16)
        layout.addWidget(
            page_header(
                "智能出题",
                "基于导入的知识点，调用已配置的 AI 原创题目或查找对应题目；生成后进入独立做题页面，作答结果自动存入题库。",
            )
        )

        panel = Card()
        pl = QVBoxLayout(panel)
        pl.setContentsMargins(24, 20, 24, 22)
        pl.setSpacing(10)
        pl.addWidget(label("出题设置", "SectionTitle"))
        pl.addSpacing(2)

        pl.addWidget(label("复习资料", "Muted"))
        self._doc_combo = FlatComboBox()
        self._doc_combo.currentIndexChanged.connect(self._on_doc_or_focus_changed)
        pl.addWidget(self._doc_combo)

        pl.addSpacing(4)
        pl.addWidget(label("题目来源", "Muted"))
        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        self._mode_buttons: dict[str, object] = {}
        for mode, text, tip in MODE_BUTTONS:
            btn = button(text, "Seg", tooltip=tip)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            self._mode_group.addButton(btn)
            self._mode_buttons[mode] = btn
            mode_row.addWidget(btn, 1)
        self._mode_buttons[MODE_GENERATE].setChecked(True)
        pl.addLayout(mode_row)

        pl.addSpacing(4)
        pl.addWidget(label("聚焦知识点（可选）", "Muted"))
        self._focus_edit = QLineEdit()
        self._focus_edit.setPlaceholderText("如：第三章 极限；留空则覆盖整份资料")
        self._focus_edit.textChanged.connect(self._on_doc_or_focus_changed)
        pl.addWidget(self._focus_edit)

        form = QHBoxLayout()
        form.setSpacing(12)
        type_col = QVBoxLayout()
        type_col.setSpacing(6)
        type_col.addWidget(label("题型", "Muted"))
        self._type_combo = FlatComboBox()
        self._type_combo.addItems(QUESTION_TYPE_OPTIONS)
        type_col.addWidget(self._type_combo)
        diff_col = QVBoxLayout()
        diff_col.setSpacing(6)
        diff_col.addWidget(label("难度", "Muted"))
        self._difficulty_combo = FlatComboBox()
        self._difficulty_combo.addItems(DIFFICULTY_OPTIONS)
        diff_col.addWidget(self._difficulty_combo)
        form.addLayout(type_col, 1)
        form.addLayout(diff_col, 1)
        pl.addSpacing(4)
        pl.addLayout(form)

        pl.addSpacing(4)
        count_row = QHBoxLayout()
        count_row.setSpacing(6)
        count_row.addWidget(label("题目数量", "Muted"))
        count_row.addStretch(1)
        self._minus_btn = button("-", "StepButton")
        self._minus_btn.setToolTip("减少一题")
        self._minus_btn.clicked.connect(lambda: self._count_spin.setValue(self._count_spin.value() - 1))
        count_row.addWidget(self._minus_btn)
        self._count_spin = QSpinBox()
        self._count_spin.setRange(1, 20)
        self._count_spin.setValue(5)
        self._count_spin.setButtonSymbols(QSpinBox.NoButtons)
        self._count_spin.setAlignment(Qt.AlignCenter)
        self._count_spin.setFixedWidth(64)
        count_row.addWidget(self._count_spin)
        self._plus_btn = button("+", "StepButton")
        self._plus_btn.setToolTip("增加一题")
        self._plus_btn.clicked.connect(lambda: self._count_spin.setValue(self._count_spin.value() + 1))
        count_row.addWidget(self._plus_btn)
        pl.addLayout(count_row)

        self._per_kp_check = QCheckBox("每个知识点一道题（按知识点数量自动出题）")
        self._per_kp_check.toggled.connect(self._on_per_kp_toggled)
        pl.addWidget(self._per_kp_check)
        self._kp_hint = label("", "Muted", wrap=True)
        self._kp_hint.hide()
        pl.addWidget(self._kp_hint)

        pl.addSpacing(4)
        action_row = QHBoxLayout()
        action_row.setSpacing(12)
        self._generate_btn = button("开始生成", "Primary")
        self._generate_btn.setFixedWidth(200)
        self._generate_btn.setMinimumHeight(40)
        self._generate_btn.clicked.connect(self.start_generate)
        action_row.addWidget(self._generate_btn)
        action_row.addStretch(1)
        pl.addLayout(action_row)

        model_row = QHBoxLayout()
        model_row.setSpacing(4)
        self._model_label = label("", "Muted", wrap=True)
        model_row.addWidget(self._model_label, 1)
        self._go_settings = button("去设置", "Link")
        self._go_settings.clicked.connect(lambda: self.window.navigate("settings"))
        model_row.addWidget(self._go_settings, 0, Qt.AlignRight)
        pl.addLayout(model_row)

        self._error_label = label("", "ErrorText", wrap=True)
        self._error_label.hide()
        pl.addWidget(self._error_label)

        layout.addWidget(panel)
        layout.addStretch(1)
        return page

    # ---------- 独立做题页 ----------
    def _build_quiz_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Root")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 18, 28, 20)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(12)
        self._back_btn = button("← 返回")
        self._back_btn.setToolTip("返回出题设置")
        self._back_btn.clicked.connect(self.show_setup)
        head.addWidget(self._back_btn)
        head.addWidget(label("做题", "SectionTitle"))
        self._meta_label = label("", "Muted", wrap=True)
        head.addWidget(self._meta_label, 1)
        self._export_btn = button("导出 Markdown")
        self._export_btn.clicked.connect(self._export)
        self._export_btn.setEnabled(False)
        head.addWidget(self._export_btn)
        layout.addLayout(head)

        self._quiz = QuizView(self.store)
        self._quiz.mistakes_changed.connect(lambda: self.window.toast.show_message("错题本已更新"))
        layout.addWidget(self._quiz, 1)
        return page

    # ---------- 页面切换 ----------
    def show_setup(self) -> None:
        self._stack.setCurrentWidget(self._setup_page)

    def show_quiz(self) -> None:
        self._stack.setCurrentWidget(self._quiz_page)

    # ---------- 数据刷新 ----------
    def refresh(self) -> None:
        docs = self.store.list_documents()
        current_id = self._doc_combo.currentData()
        self._doc_combo.blockSignals(True)
        self._doc_combo.clear()
        for doc in docs:
            self._doc_combo.addItem(f"{doc.name}（{len(doc.chunks)} 个知识点）", doc.id)
        if current_id:
            idx = self._doc_combo.findData(current_id)
            if idx >= 0:
                self._doc_combo.setCurrentIndex(idx)
        if not docs:
            self._doc_combo.addItem("请先导入资料", None)
        self._doc_combo.blockSignals(False)

        config = self.store.active_config()
        if config is None:
            self._model_label.setText("尚未配置 AI 接口")
            self._go_settings.show()
        else:
            self._model_label.setText(f"当前模型：{config.provider.name} · {config.model}")
            self._go_settings.hide()
        if self._per_kp_check.isChecked():
            self._update_kp_hint()

    def _current_doc(self) -> Document | None:
        doc_id = self._doc_combo.currentData()
        if not doc_id:
            return None
        return self.store.get_document(doc_id)

    def _mode(self) -> str:
        for mode, _text, _tip in MODE_BUTTONS:
            btn = self._mode_buttons.get(mode)
            if btn is not None and btn.isChecked():
                return mode
        return MODE_GENERATE

    def set_mode(self, mode: str) -> None:
        btn = self._mode_buttons.get(mode)
        if btn is not None:
            btn.setChecked(True)

    # ---------- 每个知识点一道题 ----------
    def _kp_count(self) -> int:
        doc = self._current_doc()
        if doc is None:
            return 0
        return len(select_knowledge_chunks(doc, self._focus_edit.text().strip()))

    def _on_doc_or_focus_changed(self, *_args) -> None:
        if self._per_kp_check.isChecked():
            self._update_kp_hint()

    def _on_per_kp_toggled(self, checked: bool) -> None:
        if checked:
            self._manual_count = self._count_spin.value()
            self._minus_btn.setEnabled(False)
            self._plus_btn.setEnabled(False)
            self._count_spin.setEnabled(False)
            self._update_kp_hint()
        else:
            self._count_spin.setEnabled(True)
            self._minus_btn.setEnabled(True)
            self._plus_btn.setEnabled(True)
            self._count_spin.setRange(1, 20)
            self._count_spin.setValue(max(1, min(self._manual_count, 20)))
            self._kp_hint.hide()

    def _update_kp_hint(self) -> None:
        if not self._per_kp_check.isChecked():
            return
        count = self._kp_count()
        self._kp_hint.show()
        if count <= 0:
            self._count_spin.setRange(0, 1)
            self._count_spin.setValue(0)
            self._kp_hint.setText("当前资料没有可用知识点，请先导入资料或调整聚焦知识点。")
            return
        self._count_spin.setRange(1, max(20, count))
        self._count_spin.setValue(count)
        self._kp_hint.setText(
            f"已按资料知识点数量自动设为 {count} 道题（每个知识点 1 道），题目数量不可手动调整。"
        )

    # ---------- 生成 ----------
    def _set_generating(self, generating: bool) -> None:
        self._generating = generating
        self._generate_btn.setEnabled(not generating)
        self._generate_btn.setText("正在生成，请稍候…" if generating else "开始生成")

    def start_generate(self) -> None:
        if self._generating:
            return
        doc = self._current_doc()
        if doc is None:
            self._show_error("请先到「导入资料」导入一份知识点文档")
            return
        if self.store.active_config() is None:
            self._show_error("尚未配置 AI 接口，请先到「设置」选择服务商、模型并填写 API Key")
            self.window.toast.show_message("尚未配置 AI 接口")
            return
        per_kp = self._per_kp_check.isChecked()
        if per_kp:
            kp_count = self._kp_count()
            if kp_count <= 0:
                self._show_error("当前资料没有可用于出题的知识点，请调整聚焦知识点或重新导入资料")
                return
            count = kp_count
        else:
            count = self._count_spin.value()
        self._show_error("")
        params = dict(
            mode=self._mode(),
            focus=self._focus_edit.text().strip(),
            question_type=self._type_combo.currentText(),
            count=count,
            difficulty=self._difficulty_combo.currentText(),
            per_knowledge_point=per_kp,
        )
        self._set_generating(True)
        worker = TaskWorker(lambda: generate_questions(self.store, doc, **params), self)
        worker.succeeded.connect(self._on_generated)
        worker.failed.connect(self._on_failed)
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_generated(self, qset: QuestionSet) -> None:
        self._current_qset = qset
        self._export_btn.setEnabled(True)
        items = [
            QuizItem(
                question=question,
                doc_id=qset.doc_id,
                doc_name=qset.doc_name,
                source_set_id=qset.id,
            )
            for question in qset.questions
        ]
        self._quiz.load_items(items)
        cache_note = " · 缓存命中（未消耗 Token）" if qset.from_cache else ""
        self._meta_label.setText(
            f"{qset.doc_name} · {qset.mode_label} · {len(qset.questions)} 题 · {qset.model} · {qset.created_at}{cache_note}"
        )
        self.show_quiz()
        if qset.from_cache:
            self.window.toast.show_message(f"命中本地缓存，复用 {len(qset.questions)} 道题（未消耗 Token）")
        else:
            self.window.toast.show_message(f"已生成 {len(qset.questions)} 道题，并保存到题库")

    def _on_failed(self, message: str) -> None:
        self._show_error(message)
        self.window.toast.show_message("生成失败，请查看提示")

    def _on_worker_finished(self) -> None:
        self._set_generating(False)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    def _show_error(self, text: str) -> None:
        self._error_label.setText(text)
        self._error_label.setVisible(bool(text))

    # ---------- 导出 ----------
    def _export(self) -> None:
        if self._current_qset is None:
            return
        try:
            path = export_set(self._current_qset, self.store.exports_dir)
        except OSError as exc:
            self._show_error(f"导出失败：{exc}")
            return
        self.window.toast.show_message(f"已导出到：{path}")
        self._meta_label.setToolTip(str(path))
