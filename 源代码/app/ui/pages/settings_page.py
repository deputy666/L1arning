"""设置页：固定服务商名称与地址；模型可下拉/动态拉取/手动输入，地址自动匹配；填写 API Key。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QHBoxLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from ...core import secrets as secret_store
from ...core.ai_client import list_models, test_connection
from ...core.models import ApiConfig
from ...core.providers import PROVIDERS, get_provider, provider_for_model
from ...core.store import Store
from ..widgets import Card, FlatComboBox, TaskWorker, button, clear_layout, divider, label, page_header

if TYPE_CHECKING:
    from ..main_window import MainWindow


class SettingsPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.store: Store = window.store
        self._worker: TaskWorker | None = None
        self._initialized = False

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 24, 28, 24)
        root.setSpacing(16)
        root.addWidget(
            page_header(
                "设置",
                "服务商名称与 API 地址固定；模型可从内置清单选择、动态获取账号可用列表或手动输入，然后填写 API Key。",
            )
        )

        body = QHBoxLayout()
        body.setSpacing(16)
        root.addLayout(body, 1)

        # ---------- 左侧配置表单 ----------
        form_card = Card()
        form_card.setFixedWidth(480)
        fl = QVBoxLayout(form_card)
        fl.setContentsMargins(22, 20, 22, 20)
        fl.setSpacing(8)
        fl.addWidget(label("接口配置", "SectionTitle"))
        fl.addSpacing(6)

        fl.addWidget(label("服务商", "Muted"))
        self._provider_combo = FlatComboBox()
        for provider in PROVIDERS:
            self._provider_combo.addItem(provider.name, provider.id)
        self._provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        fl.addWidget(self._provider_combo)

        fl.addWidget(label("接口地址（固定）", "Muted"))
        self._endpoint_edit = QLineEdit()
        self._endpoint_edit.setReadOnly(True)
        self._endpoint_edit.setFocusPolicy(Qt.NoFocus)
        fl.addWidget(self._endpoint_edit)

        fl.addWidget(label("模型", "Muted"))
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        self._model_combo = FlatComboBox()
        self._model_combo.setEditable(True)
        self._model_combo.setInsertPolicy(QComboBox.NoInsert)
        self._model_combo.lineEdit().setPlaceholderText("选择、搜索或手动输入模型名")
        self._model_combo.setToolTip("点击右侧箭头展开模型列表，或直接输入模型名")
        completer = self._model_combo.completer()
        if completer is not None:
            completer.setCompletionMode(QCompleter.PopupCompletion)
            completer.setFilterMode(Qt.MatchContains)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
        self._model_combo.currentTextChanged.connect(self._sync_endpoint)
        model_row.addWidget(self._model_combo, 1)
        self._fetch_btn = button("获取模型列表")
        self._fetch_btn.setToolTip("用当前填写的 API Key 拉取该服务商账号可用的模型，并填充到下拉列表")
        self._fetch_btn.clicked.connect(self.fetch_models)
        model_row.addWidget(self._fetch_btn)
        fl.addLayout(model_row)
        fl.addWidget(
            label("内置清单只是常用示例；可点「获取模型列表」拉取账号实际可用模型，也可直接输入模型名。", "Muted", wrap=True)
        )

        fl.addWidget(label("API Key", "Muted"))
        key_row = QHBoxLayout()
        key_row.setSpacing(8)
        self._key_edit = QLineEdit()
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_edit.setPlaceholderText("粘贴你的 API Key")
        key_row.addWidget(self._key_edit, 1)
        self._show_key = QCheckBox("显示")
        self._show_key.toggled.connect(
            lambda checked: self._key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        )
        key_row.addWidget(self._show_key)
        fl.addLayout(key_row)

        self._hint_label = label("API Key 仅保存在本机数据目录。", "Muted", wrap=True)
        fl.addWidget(self._hint_label)
        fl.addSpacing(4)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        save_btn = button("保存配置", "Primary")
        save_btn.clicked.connect(self.save_config)
        self._save_btn = save_btn
        self._test_btn = button("测试连接")
        self._test_btn.clicked.connect(self.test_config)
        btn_row.addWidget(save_btn)
        btn_row.addWidget(self._test_btn)
        btn_row.addStretch(1)
        fl.addLayout(btn_row)

        self._status_label = label("", "Muted", wrap=True)
        self._status_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        fl.addWidget(self._status_label)
        fl.addStretch(1)

        body.addWidget(form_card, 0, Qt.AlignTop)

        # ---------- 右侧概览 ----------
        overview_card = Card()
        ol = QVBoxLayout(overview_card)
        ol.setContentsMargins(22, 20, 22, 20)
        ol.setSpacing(8)
        ol.addWidget(label("已配置的服务商", "SectionTitle"))
        self._overview_layout = QVBoxLayout()
        self._overview_layout.setSpacing(4)
        ol.addLayout(self._overview_layout)
        ol.addSpacing(8)
        ol.addWidget(divider())
        ol.addSpacing(8)
        ol.addWidget(label("本地数据目录", "SectionTitle"))
        path_row = QHBoxLayout()
        path_row.setSpacing(8)
        path_label = label(str(self.store.root), "Muted", wrap=True, selectable=True)
        path_row.addWidget(path_label, 1)
        open_btn = button("打开文件夹")
        open_btn.clicked.connect(
            lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.store.root)))
        )
        path_row.addWidget(open_btn, 0, Qt.AlignTop)
        ol.addLayout(path_row)
        ol.addStretch(1)

        body.addWidget(overview_card, 1)

        self._fill_provider_form()

    # ---------- 表单联动 ----------
    def _fill_provider_form(self) -> None:
        provider_id = self._provider_combo.currentData()
        if not provider_id:
            return
        provider = get_provider(provider_id)
        self._endpoint_edit.setText(provider.base_url)
        state = self.store.provider_state(provider_id)
        self._load_model_options(provider_id)
        self._key_edit.setText(state.get("api_key", ""))
        self._show_key.setChecked(False)
        note = (
            "仅保存在本机数据目录，并使用 Windows 用户级加密（DPAPI）存储，不会上传"
            if secret_store.protection_backend() == "dpapi"
            else "仅保存在本机数据目录（仅当前用户可读），不会上传"
        )
        hint = f"{provider.key_hint}；API Key {note}。" if provider.key_hint else f"API Key {note}。"
        self._hint_label.setText(hint)
        self._set_status("")
        self._sync_endpoint()

    def _load_model_options(self, provider_id: str, preferred: str = "") -> None:
        """用「已拉取的账号模型列表」或内置清单填充下拉；当前输入和已保存模型始终保留在选项中。"""
        provider = get_provider(provider_id)
        fetched = self.store.provider_models(provider_id)
        options = list(fetched) if fetched else list(provider.models)
        saved_model = self.store.provider_state(provider_id).get("model") or ""
        for candidate in (preferred, saved_model):
            if candidate and candidate not in options:
                options.insert(0, candidate)
        choice = ""
        for candidate in (preferred, saved_model):
            if candidate and candidate in options:
                choice = candidate
                break
        if not choice and options:
            choice = options[0]
        self._model_combo.blockSignals(True)
        self._model_combo.clear()
        self._model_combo.addItems(options)
        if choice:
            self._model_combo.setCurrentIndex(options.index(choice))
            self._model_combo.setEditText(choice)
        self._model_combo.blockSignals(False)
        if fetched:
            synced = self.store.provider_models_synced_at(provider_id)
            self._model_combo.setToolTip(
                f"已拉取 {len(fetched)} 个模型"
                + (f"（同步于 {synced}）" if synced else "")
                + "；点击右侧箭头展开，或直接输入模型名，点「获取模型列表」可重新同步"
            )
        else:
            self._model_combo.setToolTip("点击右侧箭头展开模型列表，或直接输入模型名")
        self._sync_endpoint()

    def _on_provider_changed(self) -> None:
        self._fill_provider_form()

    def _sync_endpoint(self, *_args) -> None:
        """模型变化时自动匹配接口地址；手动输入的模型仍归当前固定服务商。"""
        model = self._model_combo.currentText().strip()
        if not model:
            return
        provider_id = self._provider_combo.currentData()
        matched = provider_for_model(model)
        # 仅当模型确实属于当前服务商固定清单时沿用；自定义模型名一律用当前服务商地址
        if matched is not None and provider_id and get_provider(provider_id).id == matched.id:
            provider = matched
        elif provider_id:
            provider = get_provider(provider_id)
        else:
            return
        self._endpoint_edit.setText(provider.base_url)

    def _set_status(self, text: str, kind: str = "") -> None:
        self._status_label.setText(text)
        color = {"ok": "#15803D", "err": "#B42318"}.get(kind, "#6B7280")
        self._status_label.setStyleSheet(f"color: {color}; font-size: 12px;")

    def _collect_config(self) -> ApiConfig | None:
        provider_id = self._provider_combo.currentData()
        model = self._model_combo.currentText().strip()
        api_key = self._key_edit.text().strip()
        if not provider_id or not model:
            self._set_status("请选择服务商与模型", "err")
            return None
        if not api_key:
            self._set_status("请填写 API Key", "err")
            return None
        return ApiConfig(provider=get_provider(provider_id), model=model, api_key=api_key)

    # ---------- 动作 ----------
    def save_config(self) -> None:
        config = self._collect_config()
        if config is None:
            return
        try:
            self.store.save_provider_config(config.provider.id, config.model, config.api_key, make_active=True)
        except (secret_store.SecretError, OSError) as exc:
            self._set_status(f"保存失败：{exc}", "err")
            return
        self._set_status(f"已保存，当前使用：{config.provider.name} · {config.model}", "ok")
        self.refresh()
        self.window.toast.show_message("API 配置已保存")

    def _set_busy(self, busy: bool, *, testing: bool = False, fetching: bool = False) -> None:
        self._test_btn.setEnabled(not busy)
        self._fetch_btn.setEnabled(not busy)
        self._test_btn.setText("测试中…" if busy and testing else "测试连接")
        self._fetch_btn.setText("获取中…" if busy and fetching else "获取模型列表")

    def test_config(self) -> None:
        config = self._collect_config()
        if config is None or self._worker is not None:
            return
        self._set_busy(True, testing=True)
        self._set_status("正在测试连接…")
        worker = TaskWorker(lambda: test_connection(config), self)
        worker.succeeded.connect(lambda msg: self._set_status(str(msg), "ok"))
        worker.failed.connect(lambda msg: self._set_status(str(msg), "err"))
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def fetch_models(self) -> None:
        """用当前填写的 API Key 拉取该服务商账号可用的模型列表（后台线程）。"""
        if self._worker is not None:
            return
        provider_id = self._provider_combo.currentData()
        if not provider_id:
            return
        api_key = self._key_edit.text().strip()
        if not api_key:
            self._set_status("请先填写 API Key，再获取模型列表", "err")
            return
        provider = get_provider(provider_id)
        model = self._model_combo.currentText().strip() or (provider.models[0] if provider.models else "")
        config = ApiConfig(provider=provider, model=model, api_key=api_key)
        self._set_busy(True, fetching=True)
        self._set_status("正在获取模型列表…")
        worker = TaskWorker(lambda: list_models(config), self)
        worker.succeeded.connect(lambda models, pid=provider_id: self._on_models_fetched(pid, models))
        worker.failed.connect(lambda msg: self._set_status(f"获取模型列表失败：{msg}", "err"))
        worker.finished.connect(self._on_worker_finished)
        self._worker = worker
        worker.start()

    def _on_models_fetched(self, provider_id: str, models) -> None:
        if not isinstance(models, list) or not models:
            self._set_status("未获取到可用模型，已保留原有清单", "err")
            return
        try:
            self.store.save_provider_models(provider_id, models)
        except OSError:
            pass  # 保存失败不影响本次选择
        if self._provider_combo.currentData() == provider_id:
            current = self._model_combo.currentText().strip()
            self._load_model_options(provider_id, preferred=current)
            self._set_status(f"已获取 {len(models)} 个模型，可下拉选择、输入搜索或手动修改", "ok")
            self.window.toast.show_message(f"已获取 {len(models)} 个模型")

    def _on_worker_finished(self) -> None:
        self._set_busy(False)
        if self._worker is not None:
            self._worker.deleteLater()
            self._worker = None

    # ---------- 概览 ----------
    def refresh(self) -> None:
        if not self._initialized:
            active_id = self.store.load_config().get("active_provider") or ""
            if active_id:
                index = self._provider_combo.findData(active_id)
                if index >= 0:
                    self._provider_combo.blockSignals(True)
                    self._provider_combo.setCurrentIndex(index)
                    self._provider_combo.blockSignals(False)
                    self._fill_provider_form()
            self._initialized = True
        self._rebuild_overview()

    def _rebuild_overview(self) -> None:
        clear_layout(self._overview_layout)
        config = self.store.load_config()
        active_id = config.get("active_provider") or ""
        providers_state = config.get("providers", {})
        any_configured = False
        for provider in PROVIDERS:
            state = providers_state.get(provider.id, {})
            has_key = bool(state.get("api_key"))
            row = QHBoxLayout()
            row.setSpacing(8)
            row.addWidget(label(provider.name, "AnswerText"))
            row.addStretch(1)
            if has_key and provider.id == active_id:
                row.addWidget(label("当前使用", "BadgeActive"))
            if has_key:
                any_configured = True
                row.addWidget(label(state.get("model", "") or "已配置", "Muted"))
            else:
                row.addWidget(label("未配置", "Muted"))
            holder = QWidget()
            holder.setObjectName("Transparent")
            holder.setLayout(row)
            self._overview_layout.addWidget(holder)
        if not any_configured:
            self._overview_layout.addWidget(label("还没有配置任何服务商，先在左侧填写并保存。", "Muted", wrap=True))
