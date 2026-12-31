"""启动载入动画：L1arning 品牌页 + loading... 动态省略号。"""

from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPainterPath, QRegion
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget

from .icon_art import app_icon_pixmap

SPLASH_BG = QColor("#26292E")  # 与应用图标同色
SPLASH_TEXT = QColor("#FFFFFF")
SPLASH_MUTED = QColor("#9AA0A6")

DEFAULT_DURATION_MS = 1800
DOT_INTERVAL_MS = 380
BRAND_TEXT = "L1arning"


class SplashScreen(QWidget):
    """进入主窗口前的载入动画；倒计时结束或点击画面即可跳过。

    注意：不要使用 WA_TranslucentBackground 做圆角——在本机实测透明窗口
    会被 DWM 静默不合成（isVisible 为 True 但屏幕上不渲染，时好时坏）。
    这里使用不透明窗口 + setMask 圆角遮罩，实测 4/4 轮稳定上屏。
    """

    finished = Signal()

    def __init__(self, duration_ms: int = DEFAULT_DURATION_MS, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._duration = max(1, int(duration_ms))
        self._dots = 1
        self._finished = False

        self.setObjectName("Splash")
        self.setWindowFlags(Qt.WindowType.SplashScreen | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(480, 300)
        # 圆角遮罩：替代 WA_TranslucentBackground 的可靠方案
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), 26.0, 26.0)
        self.setMask(QRegion(path.toFillPolygon().toPolygon()))

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 36, 28, 28)
        layout.setSpacing(6)

        icon_label = QLabel()
        icon_label.setObjectName("SplashIcon")
        icon_label.setPixmap(app_icon_pixmap(92))
        icon_label.setFixedSize(92, 92)
        icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_label, 0, Qt.AlignHCenter)
        layout.addSpacing(14)

        self._brand_label = QLabel(BRAND_TEXT)
        self._brand_label.setObjectName("SplashBrand")
        # 全局 QSS 的 * { font-size: 13px } 会覆盖 setFont，字号/字重必须写进内联样式
        self._brand_label.setStyleSheet(
            f"color: {SPLASH_TEXT.name()}; background: transparent;"
            'font-size: 46px; font-weight: 900;'
            'font-family: "Segoe UI Black", "Arial Black", "Microsoft YaHei UI";'
        )
        base_font = QFont()
        base_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2.0)
        self._brand_label.setFont(base_font)
        self._brand_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._brand_label)

        layout.addStretch(1)

        self._status_label = QLabel("loading" + "." * self._dots)
        self._status_label.setObjectName("SplashStatus")
        self._status_label.setStyleSheet(
            f"color: {SPLASH_MUTED.name()}; background: transparent; font-size: 15px;"
        )
        self._status_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self._status_label)

        self._dot_timer = QTimer(self)
        self._dot_timer.setInterval(DOT_INTERVAL_MS)
        self._dot_timer.timeout.connect(self._advance_dots)

    # ---------- 生命周期 ----------
    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        screen = self.screen() or self.windowHandle().screen()
        if screen is not None:
            center = screen.geometry().center()
            self.move(center.x() - self.width() // 2, center.y() - self.height() // 2)
        self._dot_timer.start()
        QTimer.singleShot(self._duration, self._finish)

    def _advance_dots(self) -> None:
        self._dots = self._dots % 3 + 1
        self._status_label.setText("loading" + "." * self._dots)

    def _finish(self) -> None:
        if self._finished:
            return
        self._finished = True
        self._dot_timer.stop()
        self.close()
        self.finished.emit()

    # ---------- 交互 ----------
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._finish()
            event.accept()
            return
        super().mousePressEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Enter, Qt.Key.Key_Return, Qt.Key.Key_Escape):
            self._finish()
            event.accept()
            return
        super().keyPressEvent(event)

    # ---------- 绘制 ----------
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, 0, self.width(), self.height()), 26.0, 26.0)
        painter.fillPath(path, SPLASH_BG)
        painter.end()
