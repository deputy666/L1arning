"""导入资料页：整页拖拽导入 + 三列资料卡片网格；双击资料进入独立详情页（左上角返回）。"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFileDialog,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...core.documents import SUPPORTED_SUFFIXES, DocumentError, load_document
from ...core.models import Document
from ..widgets import Card, ScrollColumn, button, divider, label, page_header

if TYPE_CHECKING:
    from ..main_window import MainWindow

GRID_COLUMNS = 3


class DocCard(Card):
    """资料库卡片：双击进入知识点详情页。"""

    double_clicked = Signal(str)

    def __init__(self, doc: Document, parent: QWidget | None = None) -> None:
        super().__init__("DocCard", parent)
        self.doc_id = doc.id
        self.setMinimumHeight(102)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"{doc.source_path}\n双击查看知识点详情")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)
        name = doc.name if len(doc.name) <= 24 else doc.name[:22] + "…"
        layout.addWidget(label(name, "SectionTitle", wrap=False))
        layout.addWidget(
            label(f"{len(doc.chunks)} 个知识点 · {doc.char_count} 字", "Muted", wrap=False)
        )
        layout.addWidget(label(doc.added_at, "Muted", wrap=False))

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.double_clicked.emit(self.doc_id)
        super().mouseDoubleClickEvent(event)


class ImportPage(QWidget):
    def __init__(self, window: "MainWindow") -> None:
        super().__init__()
        self.window = window
        self.store = window.store
        self._detail_doc_id: str | None = None
        self._confirm_delete = False
        self.setAcceptDrops(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._stack = QStackedWidget()
        root.addWidget(self._stack)
        self._library_page = self._build_library_page()
        self._detail_page = self._build_detail_page()
        self._stack.addWidget(self._library_page)
        self._stack.addWidget(self._detail_page)
        self._reset_delete_confirm()

    # ---------- 资料库页 ----------
    def _build_library_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Root")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)
        layout.addWidget(
            page_header(
                "导入资料",
                "支持 TXT / Markdown / Word(docx) / PDF，自动按标题切分为知识点；双击资料可进入知识点详情。",
            )
        )

        # 拖入区：横向拉满整页，提示文字与按钮在框内水平/垂直居中
        self._drop_zone = Card("DropZone")
        self._drop_zone.setMinimumHeight(190)
        self._drop_zone.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        drop_layout = QVBoxLayout(self._drop_zone)
        drop_layout.setContentsMargins(24, 24, 24, 24)
        drop_layout.setSpacing(10)
        drop_layout.setAlignment(Qt.AlignCenter)
        drop_layout.addStretch(1)
        title = label("拖入知识点文档", "SectionTitle")
        title.setAlignment(Qt.AlignCenter)
        drop_layout.addWidget(title, 0, Qt.AlignHCenter)
        hint = label("也可以点击下方按钮选择文件，支持一次选择多个", "Muted")
        hint.setAlignment(Qt.AlignCenter)
        drop_layout.addWidget(hint, 0, Qt.AlignHCenter)
        pick_btn = button("选择文件", "Primary")
        pick_btn.clicked.connect(self._pick_files)
        drop_layout.addWidget(pick_btn, 0, Qt.AlignHCenter)
        drop_layout.addStretch(1)
        layout.addWidget(self._drop_zone)

        self._error_label = label("", "ErrorText", wrap=True)
        self._error_label.hide()
        layout.addWidget(self._error_label)

        self._list_title = label("资料库", "SectionTitle")
        layout.addWidget(self._list_title)

        self._library_empty = label("还没有导入资料，拖入或点击上方按钮选择文件。", "Muted")
        layout.addWidget(self._library_empty)

        self._grid_scroll = ScrollColumn()
        layout.addWidget(self._grid_scroll, 1)
        return page

    # ---------- 资料详情页 ----------
    def _build_detail_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("Root")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(28, 18, 28, 24)
        layout.setSpacing(12)

        head = QHBoxLayout()
        head.setSpacing(12)
        self._back_btn = button("← 返回")
        self._back_btn.setToolTip("返回资料库")
        self._back_btn.clicked.connect(self._exit_detail)
        head.addWidget(self._back_btn, 0, Qt.AlignTop)
        head_text = QVBoxLayout()
        head_text.setSpacing(3)
        self._detail_name = label("资料详情", "SectionTitle", wrap=True)
        self._detail_meta = label("", "Muted", wrap=True)
        head_text.addWidget(self._detail_name)
        head_text.addWidget(self._detail_meta)
        head.addLayout(head_text, 1)
        self._delete_btn = button("删除资料", "Danger")
        self._delete_btn.clicked.connect(self._on_delete_clicked)
        self._delete_btn.hide()
        head.addWidget(self._delete_btn, 0, Qt.AlignTop)
        layout.addLayout(head)
        layout.addWidget(divider())

        self._detail_scroll = ScrollColumn()
        layout.addWidget(self._detail_scroll, 1)
        return page

    # ---------- 拖拽 ----------
    def dragEnterEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls() and any(
            Path(url.toLocalFile()).suffix.lower() in SUPPORTED_SUFFIXES for url in event.mimeData().urls()
        ):
            event.acceptProposedAction()
            self._set_drop_active(True)

    def dragLeaveEvent(self, event) -> None:  # noqa: N802
        self._set_drop_active(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:  # noqa: N802
        self._set_drop_active(False)
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self._stack.setCurrentWidget(self._library_page)
            self.import_paths(paths)

    def _set_drop_active(self, active: bool) -> None:
        self._drop_zone.setProperty("active", active)
        self._drop_zone.style().unpolish(self._drop_zone)
        self._drop_zone.style().polish(self._drop_zone)

    # ---------- 导入 ----------
    def _pick_files(self) -> None:
        patterns = " ".join(f"*{s}" for s in SUPPORTED_SUFFIXES)
        paths, _ = QFileDialog.getOpenFileNames(
            self, "选择知识点文档", str(Path.home()), f"知识点文档 ({patterns});;所有文件 (*)"
        )
        if paths:
            self.import_paths(paths)

    def import_paths(self, paths: list[str]) -> list[Document]:
        imported: list[Document] = []
        errors: list[str] = []
        for raw in paths:
            path = Path(raw)
            if path.suffix.lower() not in SUPPORTED_SUFFIXES:
                errors.append(f"{path.name}：不支持的格式")
                continue
            try:
                doc = load_document(path)
            except DocumentError as exc:
                errors.append(f"{path.name}：{exc}")
                continue
            except Exception as exc:  # noqa: BLE001 - 导入失败不中断其他文件
                errors.append(f"{path.name}：{exc}")
                continue
            self.store.add_document(doc)
            imported.append(doc)

        if imported:
            self._error_label.hide()
            self.refresh()
            names = "、".join(d.name for d in imported[:2])
            more = f" 等 {len(imported)} 个文件" if len(imported) > 2 else ""
            self.window.toast.show_message(f"已导入 {names}{more}（双击资料查看知识点）")
        if errors:
            self._error_label.setText("；".join(errors))
            self._error_label.show()
            if not imported:
                self.window.toast.show_message(errors[0])
        return imported

    # ---------- 资料库网格 ----------
    def refresh(self) -> None:
        docs = self.store.list_documents()
        self._list_title.setText(f"资料库（{len(docs)}）")
        self._grid_scroll.clear()
        self._library_empty.setVisible(not docs)
        if docs:
            host = QWidget()
            host.setObjectName("Transparent")
            grid = QGridLayout(host)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setHorizontalSpacing(12)
            grid.setVerticalSpacing(12)
            grid.setAlignment(Qt.AlignTop)
            for col in range(GRID_COLUMNS):
                grid.setColumnStretch(col, 1)
            for index, doc in enumerate(docs):
                card = DocCard(doc)
                card.double_clicked.connect(self._on_doc_double_clicked)
                row, col = divmod(index, GRID_COLUMNS)
                grid.addWidget(card, row, col, Qt.AlignTop)
            self._grid = grid
            self._grid_scroll.add(host)
        else:
            self._grid = None

        if self._detail_doc_id:
            doc = self.store.get_document(self._detail_doc_id)
            if doc is None:
                self._exit_detail()
            elif self._stack.currentWidget() is self._detail_page:
                self._show_doc(doc)

    def _on_doc_double_clicked(self, doc_id: str) -> None:
        doc = self.store.get_document(doc_id)
        if doc is None:
            return
        self._reset_delete_confirm()
        self._detail_doc_id = doc_id
        self._show_doc(doc)
        self._stack.setCurrentWidget(self._detail_page)

    def _exit_detail(self) -> None:
        self._detail_doc_id = None
        self._reset_delete_confirm()
        self._detail_scroll.clear()
        self._delete_btn.hide()
        self._stack.setCurrentWidget(self._library_page)

    def _show_doc(self, doc: Document) -> None:
        self._detail_scroll.clear()
        self._detail_name.setText(doc.name)
        self._detail_meta.setText(
            f"{len(doc.chunks)} 个知识点 · {doc.char_count} 字 · 导入于 {doc.added_at} · {doc.source_path}"
        )
        self._delete_btn.show()
        for idx, chunk in enumerate(doc.chunks, start=1):
            card = Card("SoftCard")
            layout = QVBoxLayout(card)
            layout.setContentsMargins(14, 12, 14, 12)
            layout.setSpacing(6)
            title = chunk.title or f"片段 {idx}"
            layout.addWidget(label(f"{idx:02d}  {title}", "SectionTitle", wrap=True))
            layout.addWidget(label(chunk.content, "AnswerText", wrap=True, selectable=True))
            self._detail_scroll.add(card)
        self._detail_scroll.verticalScrollBar().setValue(0)

    # ---------- 删除 ----------
    def _reset_delete_confirm(self) -> None:
        self._confirm_delete = False
        if hasattr(self, "_delete_btn"):
            self._delete_btn.setText("删除资料")

    def _on_delete_clicked(self) -> None:
        doc_id = self._detail_doc_id
        if not doc_id:
            return
        if not self._confirm_delete:
            self._confirm_delete = True
            self._delete_btn.setText("再次点击确认删除")
            QTimer.singleShot(3500, self._reset_delete_confirm)
            return
        doc = self.store.get_document(doc_id)
        self.store.delete_document(doc_id)
        self._reset_delete_confirm()
        self._exit_detail()
        self.refresh()
        self.window.toast.show_message(f"已删除资料：{doc.name if doc else ''}")
