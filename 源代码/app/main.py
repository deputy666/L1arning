"""程序入口。"""

from __future__ import annotations

import sys

from PySide6.QtCore import QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from .core.paths import APP_TITLE
from .ui.icon_art import app_icon
from .ui.main_window import MainWindow
from .ui.splash import SplashScreen
from .ui.theme import QSS


def build_app(argv: list[str] | None = None) -> QApplication:
    app = QApplication(argv if argv is not None else sys.argv)
    app.setStyle("Fusion")
    app.setApplicationName(APP_TITLE)
    app.setStyleSheet(QSS)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    app.setWindowIcon(app_icon())
    return app


def main() -> int:
    smoke = "--smoke" in sys.argv
    if smoke:
        # 打包自检：确认 PDF 解析引擎能在产物中加载
        try:
            import pymupdf

            pymupdf.open().close()
        except Exception:  # noqa: BLE001
            return 3
    app = build_app([arg for arg in sys.argv if arg != "--smoke"])
    window = MainWindow()

    def enter_main_window() -> None:
        window.show()
        window.raise_()
        window.activateWindow()

    if smoke:  # 打包自检：跳过动画直接显示并自动退出
        window.show()
        QTimer.singleShot(800, app.quit)
        return app.exec()

    splash = SplashScreen()
    splash.finished.connect(enter_main_window)
    splash.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
