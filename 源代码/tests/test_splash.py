"""启动载入动画测试。"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel

pytestmark = pytest.mark.usefixtures("qapp")


def test_splash_uses_opaque_window_with_round_mask(qapp):
    """回归：透明背景窗口在本机 DWM 下会被静默不合成（isVisible=True 但屏幕不渲染）。

    必须使用不透明窗口 + setMask 圆角遮罩。
    """
    from PySide6.QtCore import Qt

    from app.ui.splash import SplashScreen

    splash = SplashScreen(duration_ms=60)
    assert not splash.testAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
    assert not splash.mask().isEmpty()


def test_splash_shows_branding_and_finishes(qapp):
    from app.ui.splash import BRAND_TEXT, SplashScreen

    finished: list[bool] = []
    splash = SplashScreen(duration_ms=60)
    splash.finished.connect(lambda: finished.append(True))
    splash.show()
    qapp.processEvents()
    assert splash.isVisible()

    texts = [lbl.text() for lbl in splash.findChildren(QLabel)]
    assert BRAND_TEXT in texts
    assert any(t.startswith("loading") and t.startswith("loading.") for t in texts)

    deadline = 3000
    while not finished and deadline > 0:
        QTest.qWait(20)
        deadline -= 20
    assert finished, "载入动画应在设定时长后结束"
    assert not splash.isVisible()


def test_splash_can_be_skipped_by_click(qapp):
    from app.ui.splash import SplashScreen

    finished: list[bool] = []
    splash = SplashScreen(duration_ms=60_000)  # 长时长，验证手动跳过
    splash.finished.connect(lambda: finished.append(True))
    splash.show()
    qapp.processEvents()
    QTest.mouseClick(splash, Qt.MouseButton.LeftButton)
    assert finished
    assert not splash.isVisible()
