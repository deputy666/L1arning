"""自绘标题栏：应用标识、标题、最小化/最大化/关闭按钮，支持拖动与双击最大化。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QMainWindow, QPushButton, QWidget

from ..core.paths import APP_TITLE
from .icon_art import app_icon_pixmap
from .widgets import label


class TitleBar(QWidget):
    def __init__(self, window: QMainWindow) -> None:
        super().__init__(window)
        self._window = window
        self.setObjectName("TitleBar")
        self.setFixedHeight(42)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 8, 0)
        layout.setSpacing(8)

        icon = QLabel()
        icon.setObjectName("AppIcon")
        icon.setPixmap(app_icon_pixmap(22))
        icon.setFixedSize(22, 22)
        icon.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon)
        layout.addWidget(label(APP_TITLE, "TitleBarTitle"))
        layout.addStretch(1)

        self._min_btn = self._make_button("−", "最小化", window.showMinimized)
        self._max_btn = self._make_button("□", "最大化", self.toggle_maximized)
        self._close_btn = self._make_button("×", "关闭", window.close, close=True)
        layout.addWidget(self._min_btn)
        layout.addWidget(self._max_btn)
        layout.addWidget(self._close_btn)

    def _make_button(self, text: str, tip: str, slot, *, close: bool = False) -> QPushButton:
        btn = QPushButton(text)
        btn.setObjectName("WinCloseButton" if close else "WinButton")
        btn.setFixedSize(40, 30)
        btn.setToolTip(tip)
        btn.setCursor(QCursor(Qt.PointingHandCursor))
        btn.clicked.connect(slot)
        return btn

    def toggle_maximized(self) -> None:
        if self._window.isMaximized():
            self._window.showNormal()
        else:
            self._window.showMaximized()

    def refresh_maximized(self, maximized: bool) -> None:
        self._max_btn.setText("❐" if maximized else "□")
        self._max_btn.setToolTip("还原" if maximized else "最大化")

    # ---------- 拖动与双击 ----------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            handle = self._window.windowHandle()
            if handle is not None and not self._window.isMaximized():
                if handle.startSystemMove():
                    event.accept()
                    return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)
