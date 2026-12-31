"""主窗口：自绘标题栏 + 左侧导航 + 右侧页面栈，所有功能在窗口内切换，不另开窗口。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import (
    QButtonGroup,
    QHBoxLayout,
    QMainWindow,
    QPushButton,
    QSizeGrip,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ..core.paths import APP_TITLE, APP_VERSION
from ..core.store import Store
from .icon_art import app_icon
from .pages.bank_page import BankPage
from .pages.generate_page import GeneratePage
from .pages.home import HomePage
from .pages.import_page import ImportPage
from .pages.mistakes_page import MistakePage
from .pages.settings_page import SettingsPage
from .title_bar import TitleBar
from .widgets import Toast, label

NAV_ITEMS = (
    ("home", "首页"),
    ("import", "导入资料"),
    ("generate", "智能出题"),
    ("bank", "题库"),
    ("mistakes", "错题本"),
    ("settings", "设置"),
)


class MainWindow(QMainWindow):
    def __init__(self, store: Store | None = None) -> None:
        super().__init__()
        self.store = store or Store()
        self.setWindowTitle(APP_TITLE)
        # 运行时窗口/任务栏图标与 exe 文件图标统一为 L1arning 图标（灰黑底白色 L）
        self.setWindowIcon(app_icon())
        # 无边框窗口 + 自绘标题栏，视觉与产品灰白风格统一
        self.setWindowFlags(Qt.Window | Qt.FramelessWindowHint)
        self.resize(1200, 800)
        self.setMinimumSize(1000, 700)

        root = QWidget()
        root.setObjectName("WindowFrame")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        self._title_bar = TitleBar(self)
        outer.addWidget(self._title_bar)

        layout = QHBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        outer.addLayout(layout, 1)

        # ---------- 侧边栏 ----------
        sidebar = QWidget()
        sidebar.setObjectName("Sidebar")
        sidebar.setFixedWidth(212)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(16, 18, 16, 18)
        side_layout.setSpacing(4)
        side_layout.addWidget(label("期末复习助手", "Brand"))
        side_layout.addWidget(label("AI 知识点出题与找题", "BrandSub"))
        side_layout.addSpacing(20)

        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self._nav_buttons: dict[str, QPushButton] = {}
        self._page_index: dict[str, int] = {}
        for key, text in NAV_ITEMS:
            btn = QPushButton(text)
            btn.setObjectName("NavButton")
            btn.setCheckable(True)
            btn.setCursor(QCursor(Qt.PointingHandCursor))
            btn.clicked.connect(lambda _=False, k=key: self.navigate(k))
            self._nav_group.addButton(btn)
            self._nav_buttons[key] = btn
            side_layout.addWidget(btn)

        side_layout.addStretch(1)
        side_layout.addWidget(label(f"v{APP_VERSION} · 样板", "Version"))
        layout.addWidget(sidebar)

        # ---------- 内容区 ----------
        content = QWidget()
        content.setObjectName("Root")
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)
        self.stack = QStackedWidget()
        content_layout.addWidget(self.stack)
        layout.addWidget(content, 1)

        pages = {
            "home": HomePage(self),
            "import": ImportPage(self),
            "generate": GeneratePage(self),
            "bank": BankPage(self),
            "mistakes": MistakePage(self),
            "settings": SettingsPage(self),
        }
        for key, _text in NAV_ITEMS:
            self._page_index[key] = self.stack.addWidget(pages[key])
        self.pages = pages

        # 无边框窗口的右下角缩放手柄
        self._size_grip = QSizeGrip(self)
        self._size_grip.setObjectName("SizeGrip")
        self._size_grip.setFixedSize(16, 16)
        self._size_grip.raise_()

        self.toast = Toast(root)
        self.navigate("home")

    def navigate(self, key: str) -> None:
        if key not in self._page_index:
            return
        self.stack.setCurrentIndex(self._page_index[key])
        self._nav_buttons[key].setChecked(True)
        page = self.pages[key]
        page.refresh()

    def open_bank_set(self, set_id: str) -> None:
        self.pages["bank"]._current_set_id = set_id
        self.navigate("bank")

    def _position_size_grip(self) -> None:
        if not hasattr(self, "_size_grip"):
            return
        grip = self._size_grip
        grip.move(self.width() - grip.width() - 2, self.height() - grip.height() - 2)
        grip.setVisible(not self.isMaximized() and not self.isFullScreen())
        grip.raise_()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._position_size_grip()
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast.reposition()

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        if event.type() == event.Type.WindowStateChange and hasattr(self, "_title_bar"):
            self._title_bar.refresh_maximized(self.isMaximized())
            self._position_size_grip()
